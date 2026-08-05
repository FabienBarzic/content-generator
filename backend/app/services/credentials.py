"""Cycle de vie des credentials (`14-configuration-secrets.md`).

Trois garanties portees par ce module :

1. **Aucune valeur de secret en base.** Les valeurs partent dans le
   `SecretStore` ; `credential_references` ne recoit qu'une reference.
2. **`state` OAuth a usage unique.** Genere avant la redirection, verifie et
   consomme au callback ; tout rejet produit une entree `audit_log`
   (#tokens-oauth-linkedin-twitter-x).
3. **Revocation effective cote fournisseur.** Passer le statut a `revoked` en
   base ne suffit pas : le jeton resterait actif chez la plateforme
   (#revocation-manuelle).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import generate_token, hash_token
from app.errors import ApiError
from app.models import (
    CredentialReference,
    LLMProvider,
    OneTimeToken,
    SocialPlatform,
    User,
    UserLLMConfig,
)
from app.services import audit, tokens
from app.services.providers import LLMKeyValidator, OAuthClient, OAuthTokens
from app.services.secrets import SecretNotFoundError, SecretStore, build_secret_name

PURPOSE_OAUTH_STATE = "oauth_state"

STATUS_VALID = "valid"
STATUS_EXPIRED = "expired"
STATUS_REVOKED = "revoked"

T = TypeVar("T")


def llm_purpose(provider: LLMProvider) -> str:
    """`llm_<provider>` — convention derivee de l'enum `llm_provider`.

    `14-configuration-secrets.md#types-de-credentials-couverts` impose de
    deriver `purpose` des enums existants plutot que d'introduire une
    nomenclature parallele qui deriverait silencieusement.
    """
    return f"llm_{provider.value}"


def oauth_purpose(platform: SocialPlatform) -> str:
    """`<platform>_oauth` — meme convention, cote plateformes sociales."""
    return f"{platform.value}_oauth"


def list_credentials(session: Session, user: User) -> list[CredentialReference]:
    """Liste les credentials d'un utilisateur — jamais leurs valeurs."""
    return list(
        session.scalars(
            select(CredentialReference)
            .where(CredentialReference.user_id == user.id)
            .order_by(CredentialReference.created_at)
        ).all()
    )


def _upsert_reference(
    session: Session, user: User, *, purpose: str, secret_ref: str
) -> CredentialReference:
    """Cree ou reactive la reference d'un `purpose` donne.

    Un utilisateur qui resaisit une cle apres l'avoir revoquee doit retrouver
    un credential utilisable, sans accumuler une ligne par tentative.
    """
    existing = session.scalar(
        select(CredentialReference).where(
            CredentialReference.user_id == user.id,
            CredentialReference.purpose == purpose,
        )
    )
    if existing is not None:
        existing.secret_manager_ref = secret_ref
        existing.status = STATUS_VALID
        session.flush()
        return existing

    reference = CredentialReference(
        user_id=user.id,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=STATUS_VALID,
    )
    session.add(reference)
    session.flush()
    return reference


def store_llm_key(
    session: Session,
    user: User,
    *,
    provider: LLMProvider,
    api_key: str,
    model_name: str,
    secret_store: SecretStore,
    validator: LLMKeyValidator,
) -> CredentialReference:
    """Valide puis enregistre une cle API LLM.

    La cle en clair ne transite que le temps de la validation et de l'ecriture
    dans le magasin de secrets : elle n'est ni persistee en base, ni journalisee
    — y compris en cas d'echec (`14-configuration-secrets.md#acces-en-runtime`).
    """
    if not validator.validate(provider, api_key):
        raise ApiError(
            status_code=400,
            error_code="invalid_credential",
            message="Cette cle API a ete refusee par le fournisseur.",
        )

    purpose = llm_purpose(provider)
    secret_ref = secret_store.write(build_secret_name(str(user.id), purpose), api_key)
    reference = _upsert_reference(session, user, purpose=purpose, secret_ref=secret_ref)

    existing_config = session.scalar(
        select(UserLLMConfig).where(
            UserLLMConfig.user_id == user.id,
            UserLLMConfig.provider == provider,
            UserLLMConfig.model_name == model_name,
        )
    )
    if existing_config is None:
        session.add(
            UserLLMConfig(
                user_id=user.id,
                provider=provider,
                model_name=model_name,
                credential_reference_id=reference.id,
                is_active=True,
            )
        )
    else:
        existing_config.credential_reference_id = reference.id
        existing_config.is_active = True

    audit.record_event(
        session,
        audit.EVENT_CREDENTIAL_CREATED,
        user_id=user.id,
        metadata={"purpose": purpose},
    )
    session.flush()
    return reference


def start_oauth(
    session: Session,
    user: User,
    *,
    platform: SocialPlatform,
    redirect_uri: str,
    oauth_client: OAuthClient,
) -> str:
    """Emet un `state` a usage unique et retourne l'URL d'autorisation."""
    settings = get_settings()
    state = generate_token()

    session.add(
        OneTimeToken(
            user_id=user.id,
            purpose=PURPOSE_OAUTH_STATE,
            token_hash=hash_token(state),
            token_metadata=json.dumps({"platform": platform.value}),
            expires_at=datetime.now(UTC)
            + timedelta(minutes=settings.oauth_state_ttl_minutes),
        )
    )
    session.flush()

    return oauth_client.authorization_url(
        platform, state=state, redirect_uri=redirect_uri
    )


def _reject_callback(
    session: Session, *, reason: str, user_id: uuid.UUID | None = None
) -> ApiError:
    audit.record_event(
        session,
        audit.EVENT_OAUTH_CALLBACK_REJECTED,
        user_id=user_id,
        metadata={"reason": reason},
    )
    # L'entree d'audit doit survivre a la reponse d'erreur : le rollback de
    # `get_session` l'effacerait sinon, et une tentative de CSRF ne laisserait
    # aucune trace — exactement ce que le point « absence de tracabilite des
    # evenements de securite » de la synthese securite cherche a eviter.
    session.commit()
    return ApiError(
        status_code=400,
        error_code="invalid_oauth_state",
        message="Callback OAuth invalide.",
    )


def complete_oauth(
    session: Session,
    *,
    platform: SocialPlatform,
    code: str,
    state: str,
    redirect_uri: str,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> CredentialReference:
    """Verifie le `state`, echange le code, enregistre les jetons.

    Le `state` est la seule protection contre une CSRF sur ce flow
    (`16-securite-transverse.md#synthese-des-risques-et-mitigations`) : il est
    verifie **avant** tout echange, et consomme immediatement pour qu'un rejeu
    du meme callback echoue.
    """
    now = datetime.now(UTC)
    # Consommation atomique : deux callbacks concurrents portant le meme
    # `state` ne peuvent pas reussir tous les deux (cf. `services/tokens.py`).
    one_time_token = tokens.consume(
        session, token=state, purpose=PURPOSE_OAUTH_STATE, now=now
    )
    if one_time_token is None or one_time_token.user_id is None:
        raise _reject_callback(session, reason="unknown_or_used_state")

    # Le `state` doit correspondre a la plateforme pour laquelle il a ete emis :
    # sinon un state obtenu sur LinkedIn autoriserait un callback Twitter.
    metadata = json.loads(one_time_token.token_metadata or "{}")
    if metadata.get("platform") != platform.value:
        raise _reject_callback(
            session, reason="platform_mismatch", user_id=one_time_token.user_id
        )

    user = session.get(User, one_time_token.user_id)
    if user is None:
        raise _reject_callback(session, reason="unknown_user")

    oauth_tokens = oauth_client.exchange_code(
        platform, code=code, redirect_uri=redirect_uri
    )

    purpose = oauth_purpose(platform)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps(
            {
                "access_token": oauth_tokens.access_token,
                "refresh_token": oauth_tokens.refresh_token,
            }
        ),
    )
    reference = _upsert_reference(session, user, purpose=purpose, secret_ref=secret_ref)
    audit.record_event(
        session,
        audit.EVENT_CREDENTIAL_CREATED,
        user_id=user.id,
        metadata={"purpose": purpose},
    )
    return reference


class OAuthSecretUnreadableError(RuntimeError):
    """Le secret OAuth existe mais n'a pas pu etre lu ou decode.

    Distinct de « pas de secret » : dans ce cas la revocation cote plateforme
    est impossible, et supprimer la reference laisserait un jeton actif chez le
    fournisseur sans plus aucune donnee locale pour le retrouver.
    """


def read_oauth_tokens(
    secret_store: SecretStore, reference: CredentialReference
) -> OAuthTokens:
    """Lit et decode les jetons OAuth d'une reference.

    Public : reutilisee par `app/services/publication.py` pour resoudre le
    credential au moment de l'appel plateforme
    (`06-publication-api.md#sequencement-par-post-social-approuve`), meme
    logique que celle deja necessaire a `revoke_credential` ci-dessous.
    """
    try:
        raw = secret_store.read(reference.secret_manager_ref)
    except SecretNotFoundError as exc:
        raise OAuthSecretUnreadableError(reference.secret_manager_ref) from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise OAuthSecretUnreadableError(reference.secret_manager_ref) from exc

    access_token = payload.get("access_token", "")
    if not access_token:
        # Un secret sans `access_token` est aussi inutilisable qu'un secret
        # absent — le traiter comme une chaine vide propagerait un jeton
        # invalide jusqu'a l'appel de plateforme (audit de securite, jalon 7).
        raise OAuthSecretUnreadableError(reference.secret_manager_ref)

    return OAuthTokens(
        access_token=access_token,
        refresh_token=payload.get("refresh_token"),
    )


class CredentialUnavailableError(RuntimeError):
    """Credential absent, non valide localement, ou illisible.

    Distincte de `PlatformAuthenticationError` : un audit de securite du
    jalon 7 a signale qu'une panne ou une incoherence du magasin de secrets
    (secret introuvable, JSON illisible) etait traitee comme un vrai rejet de
    la plateforme, ce qui marquait le credential `expired` — et ecrasait au
    passage un statut `revoked` choisi explicitement par l'utilisateur — pour
    une cause qui n'a rien a voir avec la plateforme.
    """


class PlatformAuthenticationError(RuntimeError):
    """Rejet d'authentification (401/403) par une plateforme externe, ou
    refresh token mort.

    Type partage entre toute integration qui appelle une plateforme sociale
    au nom d'un utilisateur : publication (`app/services/publication.py`) et
    mesure de performance (`app/services/metrics_collection.py`). Doit vivre
    ici plutot que dans l'un de ces modules pour que `call_platform_with_refresh`
    puisse le catcher sans dependre d'un module de plus haut niveau.
    """


def resolve_valid_oauth_credential(
    session: Session,
    user: User,
    platform: SocialPlatform,
    *,
    secret_store: SecretStore,
) -> tuple[CredentialReference, OAuthTokens]:
    """Resout un credential OAuth `valid` et ses jetons dechiffres.

    Verrouille la ligne (`FOR UPDATE`) jusqu'a la fin de la transaction
    appelante : depuis le jalon 8, deux integrations independantes
    (publication, mesure de performance) peuvent invoquer
    `call_platform_with_refresh` pour le meme couple utilisateur/plateforme —
    une collecte planifiee J+1 pendant qu'une publication est en cours, par
    exemple. Sans ce verrou, les deux liraient le meme `refresh_token`, le
    rafraichiraient chacune de son cote, et la seconde ecriture ecraserait la
    premiere ; chez un fournisseur qui fait tourner le refresh token a chaque
    usage, la premiere execution se retrouverait avec un jeton deja invalide
    et expirerait un credential qui venait pourtant d'etre rafraichi avec
    succes (audit de securite, jalon 8).

    Leve `CredentialUnavailableError` si aucun credential valide n'existe ou
    si le secret est illisible — jamais `PlatformAuthenticationError`, cette
    derniere etant reservee a un vrai rejet emis par la plateforme.
    """
    reference = session.scalar(
        select(CredentialReference)
        .where(
            CredentialReference.user_id == user.id,
            CredentialReference.purpose == oauth_purpose(platform),
        )
        .with_for_update()
    )
    if reference is None or reference.status != STATUS_VALID:
        raise CredentialUnavailableError(
            f"Aucun credential valide pour {platform.value}."
        )

    try:
        tokens = read_oauth_tokens(secret_store, reference)
    except OAuthSecretUnreadableError as exc:
        raise CredentialUnavailableError(
            f"Credential {platform.value} illisible."
        ) from exc

    return reference, tokens


def _expire_credential(
    session: Session,
    user: User,
    reference: CredentialReference,
    platform: SocialPlatform,
) -> None:
    """Marque le credential `expired`, journalise l'evenement, et committe.

    N'ecrase jamais un statut deja non `valid` : un `revoked` reflete un choix
    explicite de l'utilisateur, qu'un echec d'appel plateforme ne doit pas
    reecrire silencieusement (audit de securite, jalon 7).

    Commit explicite plutot qu'un simple `flush` (meme raisonnement que
    `services/auth.py` et le reste de ce module, cf. `app/db.py:get_session`) :
    `call_platform_with_refresh` est aussi invoquee par
    `app/services/metrics_collection.py`, qui **propage l'exception** plutot
    que de retourner un objet en erreur (`metrics` n'a pas de colonne de
    statut a mettre a jour). Sans ce commit, un rollback declenche par
    l'appelant sur cette exception effacerait a la fois le passage a
    `expired` et son entree `audit_log` (audit de securite, jalon 8).
    """
    if reference.status != STATUS_VALID:
        return
    reference.status = STATUS_EXPIRED
    audit.record_event(
        session,
        audit.EVENT_CREDENTIAL_EXPIRED,
        user_id=user.id,
        metadata={"purpose": oauth_purpose(platform)},
    )
    session.commit()


def _redact_secret(message: str, secret: str) -> str:
    """Neutralise une valeur secrete qui aurait fuite dans un message
    d'erreur externe, avant qu'il ne soit journalise ou renvoye a l'appelant.
    """
    return message.replace(secret, "[jeton masque]") if secret else message


def call_platform_with_refresh(
    session: Session,
    user: User,
    platform: SocialPlatform,
    *,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
    call: Callable[[str], T],
) -> T:
    """Resout un credential OAuth valide et execute `call(access_token)`.

    Point de passage unique pour toute integration qui appelle une plateforme
    sociale au nom d'un utilisateur — publication et mesure de performance.
    Centralise la logique de rafraichissement/expiration qu'un audit de
    securite (jalon 7) a signalee comme sensible : un 401/403 doit d'abord
    declencher une tentative de rafraichissement, `expired` n'etant reserve
    qu'au cas ou ce rafraichissement echoue lui-meme ou qu'aucun refresh
    token n'est disponible
    (`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` §4.2.5-6).
    Dupliquer cette logique dans chaque appelant risquerait de la faire
    diverger avec le temps — un risque que l'audit a explicitement relie a la
    securite du cycle de vie des credentials.

    `call` doit lever `PlatformAuthenticationError` pour signaler un rejet
    d'authentification, et peut lever toute autre exception pour un echec
    d'une autre nature — celle-ci est propagee telle quelle (message assaini
    de tout jeton, cf. `_redact_secret`), sans retry ni effet sur le
    credential.

    `oauth_client.refresh` doit lever `PlatformAuthenticationError` pour
    signaler que le refresh token lui-meme est rejete par la plateforme —
    toute autre exception (reseau, timeout, 5xx) est traitee comme transitoire
    et propagee telle quelle, **sans** expirer le credential : un audit de
    securite (jalon 8) a signale qu'un `except Exception` non discriminant a
    cet endroit expirait un credential valide sur un simple alea reseau.

    Leve `CredentialUnavailableError` si aucun credential valide n'est
    resolvable. Leve `PlatformAuthenticationError` si l'authentification
    echoue meme apres rafraichissement — le credential est alors deja marque
    `expired` et journalise avant que l'exception ne remonte.
    """
    reference, initial_tokens = resolve_valid_oauth_credential(
        session, user, platform, secret_store=secret_store
    )

    try:
        return call(initial_tokens.access_token)
    except PlatformAuthenticationError:
        pass
    except Exception as exc:
        raise type(exc)(_redact_secret(str(exc), initial_tokens.access_token)) from exc

    if initial_tokens.refresh_token is None:
        _expire_credential(session, user, reference, platform)
        raise PlatformAuthenticationError("Aucun refresh token disponible.")

    try:
        refreshed = oauth_client.refresh(platform, initial_tokens)
    except PlatformAuthenticationError as exc:
        _expire_credential(session, user, reference, platform)
        raise PlatformAuthenticationError(
            "Refresh token rejete par la plateforme."
        ) from exc

    # La reference retournee par `write` peut differer du nom passe en entree
    # (ex. identifiant de version chez un magasin de secrets versionne) — ne
    # pas la reutiliser desynchroniserait `secret_manager_ref` du secret
    # reellement courant (audit de securite, jalon 8).
    reference.secret_manager_ref = secret_store.write(
        reference.secret_manager_ref,
        json.dumps(
            {
                "access_token": refreshed.access_token,
                # Certains fournisseurs ne renvoient pas de nouveau refresh
                # token a chaque rafraichissement : ecrire `None` dans ce cas
                # detruirait un jeton encore valide (audit de securite,
                # jalon 8).
                "refresh_token": refreshed.refresh_token
                or initial_tokens.refresh_token,
            }
        ),
    )

    try:
        return call(refreshed.access_token)
    except PlatformAuthenticationError:
        _expire_credential(session, user, reference, platform)
        raise
    except Exception as exc:
        raise type(exc)(_redact_secret(str(exc), refreshed.access_token)) from exc


def revoke_credential(
    session: Session,
    user: User,
    credential_id: uuid.UUID,
    *,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> None:
    """Revoque un credential, cote plateforme puis cote systeme."""
    reference = session.scalar(
        select(CredentialReference).where(
            CredentialReference.id == credential_id,
            CredentialReference.user_id == user.id,
        )
    )
    if reference is None:
        # 404 et non 403 : ne pas confirmer l'existence d'une ressource
        # appartenant a un autre tenant
        # (`11-backend-api.md#application-de-la-dependance-d-authentification`).
        raise ApiError(
            status_code=404,
            error_code="not_found",
            message="Credential introuvable.",
        )

    if reference.purpose.endswith("_oauth"):
        platform = SocialPlatform(reference.purpose.removesuffix("_oauth"))
        try:
            tokens = read_oauth_tokens(secret_store, reference)
            # Sans cet appel, le jeton reste utilisable cote plateforme.
            oauth_client.revoke(platform, tokens)
        # Volontairement large : secret illisible, indisponibilite du magasin,
        # erreur reseau du fournisseur — tous mènent au meme risque.
        except Exception as exc:
            # Echec **audite et remonte**, jamais avale : marquer le credential
            # revoque sans avoir prevenu la plateforme produirait exactement la
            # « revocation apparente cote application » que
            # #revocation-manuelle designe comme insuffisante. La reference est
            # conservee pour qu'une nouvelle tentative reste possible.
            audit.record_event(
                session,
                audit.EVENT_CREDENTIAL_REVOCATION_FAILED,
                user_id=user.id,
                metadata={
                    "purpose": reference.purpose,
                    "error": type(exc).__name__,
                },
            )
            session.commit()
            raise ApiError(
                status_code=502,
                error_code="revocation_failed",
                message=(
                    "La revocation aupres de la plateforme a echoue. "
                    "Le credential reste actif, reessayez."
                ),
            ) from exc

    secret_store.delete(reference.secret_manager_ref)
    reference.status = STATUS_REVOKED

    for config in session.scalars(
        select(UserLLMConfig).where(
            UserLLMConfig.credential_reference_id == reference.id
        )
    ).all():
        config.is_active = False

    audit.record_event(
        session,
        audit.EVENT_CREDENTIAL_REVOKED,
        user_id=user.id,
        metadata={"purpose": reference.purpose},
    )
    session.flush()


def resolve_secret(
    session: Session,
    user: User,
    *,
    purpose: str,
    secret_store: SecretStore,
) -> str:
    """Resout un credential valide en valeur utilisable, au moment de l'appel.

    La valeur retournee ne doit etre ni mise en cache au-dela du run en cours,
    ni persistee (`14-configuration-secrets.md#acces-en-runtime`).
    """
    reference = session.scalar(
        select(CredentialReference).where(
            CredentialReference.user_id == user.id,
            CredentialReference.purpose == purpose,
        )
    )
    if reference is None or reference.status != STATUS_VALID:
        # Echec explicite plutot que silencieux (#revocation-manuelle).
        raise ApiError(
            status_code=409,
            error_code="credential_unavailable",
            message=f"Aucun credential valide pour {purpose}.",
        )
    return secret_store.read(reference.secret_manager_ref)
