"""Logique metier de l'authentification.

Mecanismes specifies par `13-auth-multi-tenant.md` : hachage Argon2id, sessions
materialisees par un refresh token hache, rotation a chaque renouvellement,
verrouillage progressif, reinitialisation par jeton a usage unique.

Deux principes traversent tout le module :

- **Ne jamais reveler l'existence d'un compte.** Un email inconnu et un mot de
  passe errone produisent la meme reponse ; une demande de reinitialisation
  repond identiquement que le compte existe ou non.
- **Ne jamais persister ni journaliser une valeur secrete.** Seuls des hash
  sont ecrits en base, et `audit_log` ne recoit aucun jeton.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import (
    create_access_token,
    generate_token,
    hash_password,
    hash_token,
    needs_rehash,
    verify_password,
)
from app.errors import ApiError
from app.models import AuthSession, OneTimeToken, User, UserLLMConfig
from app.services import audit, rate_limit, tokens
from app.services.email import EmailSender

PURPOSE_PASSWORD_RESET = "password_reset"

# Hash Argon2id d'une valeur arbitraire, verifie quand l'email est inconnu pour
# egaliser le temps de reponse. Calcule une fois au chargement du module.
_TIMING_EQUALIZER_HASH = hash_password("timing-equalizer-never-a-real-password")

# Fournisseur par defaut a la creation du compte : `index.md` fixe Anthropic
# comme fournisseur par defaut en v1. La colonne est NOT NULL, il faut donc une
# valeur des l'inscription — le choix reel se fait a l'onboarding.
DEFAULT_LLM_PROVIDER = "anthropic"


@dataclass(frozen=True)
class SessionTokens:
    """Jetons emis a la connexion ou au renouvellement.

    Ces valeurs en clair ne vivent que le temps de la reponse HTTP : seule leur
    empreinte est conservee en base.
    """

    access_token: str
    refresh_token: str


def _invalid_credentials() -> ApiError:
    """Reponse unique pour tout echec d'authentification."""
    return ApiError(
        status_code=401,
        error_code="invalid_credentials",
        message="Identifiants invalides.",
    )


def _lockout_key(email: str) -> str:
    return f"login:{email.lower()}"


def register(session: Session, *, email: str, password: str) -> User:
    """Cree un compte.

    `theme_label` reste vide : la thematique est choisie a l'etape 1 de
    l'onboarding (`12-frontend-web.md#onboarding-parcours`), donc apres la
    creation du compte. Un compte sans thematique est simplement un compte dont
    l'onboarding n'est pas termine — cf. `is_onboarding_complete`.
    """
    existing = session.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise ApiError(
            status_code=409,
            error_code="email_already_registered",
            message="Un compte existe deja pour cet email.",
        )

    user = User(
        email=email,
        password_hash=hash_password(password),
        theme_label="",
        default_llm_provider=DEFAULT_LLM_PROVIDER,
    )
    session.add(user)
    session.flush()
    return user


def is_onboarding_complete(session: Session, user: User) -> bool:
    """Un compte est utilisable pour lancer un run si son onboarding est fini.

    Derive plutot que stocke : la condition de
    `13-auth-multi-tenant.md#inscription-onboarding` (thematique definie **et**
    au moins un `user_llm_configs` actif avec credential valide) se lit
    directement dans les donnees, sans colonne supplementaire a maintenir en
    coherence.
    """
    if not user.theme_label:
        return False

    from app.models import CredentialReference  # import local : evite un cycle

    configured = session.scalar(
        select(UserLLMConfig.id)
        .join(
            CredentialReference,
            CredentialReference.id == UserLLMConfig.credential_reference_id,
        )
        .where(
            UserLLMConfig.user_id == user.id,
            UserLLMConfig.is_active.is_(True),
            CredentialReference.status == "valid",
        )
        .limit(1)
    )
    return configured is not None


def _issue_session(
    session: Session,
    user: User,
    *,
    user_agent: str | None,
    ip_address: str | None,
) -> SessionTokens:
    """Cree une session et emet le couple de jetons associe."""
    settings = get_settings()
    refresh_token = generate_token()

    session.add(
        AuthSession(
            user_id=user.id,
            refresh_token_hash=hash_token(refresh_token),
            user_agent=user_agent,
            ip_address=ip_address,
            expires_at=datetime.now(UTC)
            + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    session.flush()

    return SessionTokens(
        access_token=create_access_token(str(user.id)),
        refresh_token=refresh_token,
    )


def login(
    session: Session,
    *,
    email: str,
    password: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> SessionTokens:
    """Authentifie un utilisateur et ouvre une session."""
    settings = get_settings()
    key = _lockout_key(email)
    window = settings.login_lockout_minutes * 60

    # Le compteur est incremente **avant** toute decision, et c'est la valeur
    # qu'il retourne qui tranche. Lire puis decider puis incrementer laisserait
    # une fenetre de concurrence : plusieurs requetes paralleles liraient le
    # meme compteur et passeraient toutes le test. `increment` s'appuie sur un
    # `INSERT ... ON CONFLICT DO UPDATE ... RETURNING`, atomique cote
    # PostgreSQL.
    attempts = rate_limit.increment(session, key, window_seconds=window)
    if attempts > settings.login_max_attempts:
        audit.record_event(
            session,
            audit.EVENT_LOGIN_LOCKED,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        # Le compteur et l'audit doivent survivre a la reponse d'erreur : sans
        # ce commit, le rollback de `get_session` les effacerait et le
        # verrouillage ne compterait jamais au-dela de un.
        session.commit()
        raise ApiError(
            status_code=429,
            error_code="too_many_attempts",
            message="Trop de tentatives. Reessayez dans quelques minutes.",
        )

    def reject(user_id: uuid.UUID | None) -> ApiError:
        audit.record_event(
            session,
            audit.EVENT_LOGIN_FAILURE,
            user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        # Doit survivre a la reponse 401, cf. le commentaire du verrouillage.
        session.commit()
        return _invalid_credentials()

    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        # Un hash factice est verifie pour que « email inconnu » coute le meme
        # temps que « mot de passe faux ». Sans cela, Argon2id (~50-100 ms)
        # rend les deux cas distinguables au chronometre : un oracle
        # d'enumeration que le verrouillage ne ferme pas, puisqu'il suffit
        # d'une tentative par email sonde.
        verify_password(password, _TIMING_EQUALIZER_HASH)
        raise reject(None)

    if not verify_password(password, user.password_hash):
        raise reject(user.id)

    # Le hash est remis a niveau si les parametres d'Argon2 ont evolue depuis
    # sa creation : la connexion est le seul moment ou le mot de passe en clair
    # est disponible pour le recalculer.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    rate_limit.reset(session, key)
    audit.record_event(
        session,
        audit.EVENT_LOGIN_SUCCESS,
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return _issue_session(session, user, user_agent=user_agent, ip_address=ip_address)


def refresh(
    session: Session,
    *,
    refresh_token: str | None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> SessionTokens:
    """Renouvelle une session, avec rotation du refresh token.

    L'ancienne session est revoquee et une nouvelle creee : un refresh token
    vole ne reste utilisable que jusqu'au prochain renouvellement legitime.
    """
    if not refresh_token:
        raise _invalid_credentials()

    now = datetime.now(UTC)
    auth_session = session.scalar(
        select(AuthSession).where(
            AuthSession.refresh_token_hash == hash_token(refresh_token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
    )
    if auth_session is None:
        raise _invalid_credentials()

    user = session.get(User, auth_session.user_id)
    if user is None:
        raise _invalid_credentials()

    auth_session.revoked_at = now
    session.flush()

    return _issue_session(session, user, user_agent=user_agent, ip_address=ip_address)


def logout(session: Session, user: User, *, refresh_token: str | None) -> None:
    """Revoque la session courante."""
    now = datetime.now(UTC)
    query = select(AuthSession).where(
        AuthSession.user_id == user.id,
        AuthSession.revoked_at.is_(None),
    )
    if refresh_token:
        query = query.where(AuthSession.refresh_token_hash == hash_token(refresh_token))

    for auth_session in session.scalars(query).all():
        auth_session.revoked_at = now

    audit.record_event(session, audit.EVENT_LOGOUT, user_id=user.id)
    session.flush()


def revoke_all_sessions(session: Session, user_id: uuid.UUID) -> None:
    """Revoque toutes les sessions actives d'un utilisateur."""
    session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def request_password_reset(
    session: Session,
    *,
    email: str,
    email_sender: EmailSender,
    ip_address: str | None = None,
) -> None:
    """Emet un lien de reinitialisation, si le compte existe.

    Ne signale jamais a l'appelant si le compte existe : l'endpoint repond
    identiquement dans les deux cas.
    """
    settings = get_settings()
    user = session.scalar(select(User).where(User.email == email))

    audit.record_event(
        session,
        audit.EVENT_PASSWORD_RESET_REQUESTED,
        user_id=user.id if user else None,
        ip_address=ip_address,
    )

    if user is None:
        return

    token = generate_token()
    session.add(
        OneTimeToken(
            user_id=user.id,
            purpose=PURPOSE_PASSWORD_RESET,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC)
            + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
    )
    session.flush()

    # Le lien complet sera construit avec l'URL du frontend lorsque celui-ci
    # existera (jalon 12) ; le jeton suffit a ce stade.
    email_sender.send(
        user.email,
        "Reinitialisation de votre mot de passe",
        "Utilisez ce code pour choisir un nouveau mot de passe. "
        f"Il expire dans {settings.password_reset_ttl_minutes} minutes.\n\n"
        f"{token}",
    )


def confirm_password_reset(session: Session, *, token: str, new_password: str) -> None:
    """Applique un nouveau mot de passe et invalide le jeton et les sessions."""
    now = datetime.now(UTC)
    # Verification et consommation en une seule operation atomique (cf.
    # `services/tokens.py`) : c'est ce qui rend le lien reellement a usage
    # unique face a deux requetes concurrentes.
    one_time_token = tokens.consume(
        session, token=token, purpose=PURPOSE_PASSWORD_RESET, now=now
    )
    if one_time_token is None or one_time_token.user_id is None:
        raise ApiError(
            status_code=400,
            error_code="invalid_token",
            message="Ce lien est invalide ou a expire.",
        )

    user = session.get(User, one_time_token.user_id)
    if user is None:
        raise ApiError(
            status_code=400,
            error_code="invalid_token",
            message="Ce lien est invalide ou a expire.",
        )

    user.password_hash = hash_password(new_password)
    # Les autres demandes de reinitialisation encore en vol sont invalidees :
    # les laisser valides jusqu'a leur expiration (1 h) alors que toutes les
    # sessions sont revoquees serait incoherent.
    session.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == PURPOSE_PASSWORD_RESET,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    # Toutes les sessions sont invalidees par precaution : si la demande vient
    # d'une compromission, l'attaquant perd ses sessions en cours
    # (`13-auth-multi-tenant.md#reinitialisation-de-mot-de-passe`).
    revoke_all_sessions(session, user.id)
    audit.record_event(session, audit.EVENT_PASSWORD_RESET_COMPLETED, user_id=user.id)
    session.flush()
