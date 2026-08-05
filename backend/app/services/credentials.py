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
from datetime import UTC, datetime, timedelta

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
