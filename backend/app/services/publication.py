"""Publication d'un post social (`06-publication-api.md`).

`create_pending_publication` est le seul point que l'endpoint HTTP
(`app/routers/social_posts.py`) doit appeler : elle valide l'etat et cree
l'enregistrement `publications` en `pending`, **sans jamais appeler l'API de
la plateforme** — `11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat`
l'interdit explicitement depuis un endpoint, pour ne pas bloquer une requete
HTTP sur un appel externe potentiellement long. L'appel reel
(`attempt_publication`, etapes 4 a 6 de #sequencement-par-post-social-approuve)
est a la charge de l'orchestration (`10-orchestration-jobs.md`, pas encore
implementee) — construite ici comme un service pret a l'emploi, au meme titre
que `app/services/article_generation.py` pour la generation.

**`attempt_publication` revalide elle-meme l'appartenance de `social_post` et
`publication` a `user`** (audit de securite, jalon 7) : sans routeur HTTP pour
la garantir en amont, un futur appelant (l'orchestration) qui associerait un
mauvais triplet publierait le contenu d'un tenant sur le compte d'un autre.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    Article,
    ContentStatus,
    CredentialReference,
    Publication,
    PublicationStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import audit, credentials
from app.services.providers import OAuthClient, OAuthTokens
from app.services.secrets import SecretStore

# Borne de securite sur un message d'erreur persiste puis renvoye au client
# par `GET /social-posts/{id}/publication` — jamais de chaine non bornee
# d'origine tierce en base (audit de securite, jalon 7).
_ERROR_MESSAGE_MAX_LENGTH = 500


class PublishError(RuntimeError):
    """Echec de publication, quelle qu'en soit la cause."""


class AuthenticationError(PublishError):
    """Credential rejete par la plateforme (401/403) ou refresh token mort.

    Distincte des autres echecs : jamais retentee automatiquement sans
    rafraichissement prealable (`06-publication-api.md#gestion-des-erreurs-et-retry`),
    le statut du credential est mis a jour en consequence.
    """


class CredentialUnavailableError(PublishError):
    """Credential absent, non valide localement, ou illisible.

    Distincte d'`AuthenticationError` : un audit de securite du jalon 7 a
    signale qu'une panne ou une incoherence du magasin de secrets (secret
    introuvable, JSON illisible) etait jusqu'ici traitee exactement comme un
    vrai rejet de la plateforme, ce qui marquait le credential `expired` — et
    ecrasait au passage un statut `revoked` choisi explicitement par
    l'utilisateur — pour une cause qui n'a rien a voir avec la plateforme.
    """


class SocialPublisherClient(Protocol):
    """Contrat commun aux plateformes sociales, mockable en test.

    Aucun adaptateur reel n'est branche en v1 : contrairement a Tavily
    (`01-veille.md`) ou Anthropic (`03-generation-article.md`), aucune spec ne
    documente le format d'appel des API de publication LinkedIn/Twitter —
    les brancher sur la base d'une hypothese non verifiee reproduirait
    l'erreur deja commise et corrigee au jalon 4 (fournisseur de recherche
    cite de memoire). Signale explicitement plutot que suppose.
    """

    def publish(
        self, platform: SocialPlatform, *, content: str, access_token: str
    ) -> str:
        """Publie le contenu, retourne l'identifiant externe du post cree.

        Le message d'une `PublishError` levee ici ne doit **jamais** contenir
        `access_token` ni aucune autre valeur secrete : une fois tronque, il
        est persiste tel quel dans `publications.error_message` et renvoye au
        client par `GET /social-posts/{id}/publication`. `attempt_publication`
        neutralise defensivement `access_token` s'il apparait malgre tout dans
        le message, mais un futur adaptateur reel ne doit pas s'y fier.
        """
        ...


def create_pending_publication(
    session: Session, social_post: SocialPost
) -> Publication:
    """Etapes 1 a 3 de #sequencement-par-post-social-approuve.

    Isolation revalidee par l'appelant (le routeur) avant d'invoquer cette
    fonction ; ici, l'etat `approved` et la protection contre la double
    publication (#principes : « une tentative deja `published` ne doit
    jamais etre rejouee automatiquement »). La garde s'appuie sur l'index
    unique `uq_publications_social_post_id` (migration `0007`) plutot que sur
    un `SELECT` prealable : deux requetes concurrentes de declenchement
    liraient toutes deux l'absence de publication et creeraient chacune la
    leur — meme raisonnement que `uq_runs_one_active_per_user`
    (`app/routers/runs.py`).
    """
    if social_post.status != ContentStatus.APPROVED:
        raise ApiError(
            status_code=409,
            error_code="social_post_not_approved",
            message="Ce post n'est pas approuve.",
        )

    new_publication = Publication(
        social_post_id=social_post.id,
        platform=social_post.platform,
        status=PublicationStatus.PENDING,
    )
    session.add(new_publication)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ApiError(
            status_code=409,
            error_code="publication_already_exists",
            message="Une publication existe deja pour ce post.",
        ) from exc
    return new_publication


def _sanitize_error_message(message: str, *, access_token: str) -> str:
    """Neutralise un jeton qui aurait fuite dans un message d'erreur, borne la
    longueur avant persistance/retour au client.
    """
    redacted = (
        message.replace(access_token, "[jeton masque]") if access_token else message
    )
    return redacted[:_ERROR_MESSAGE_MAX_LENGTH]


def _fail(session: Session, publication: Publication, message: str) -> Publication:
    publication.status = PublicationStatus.FAILED
    publication.error_message = message[:_ERROR_MESSAGE_MAX_LENGTH]
    session.flush()
    return publication


def _resolve_credential(
    session: Session, user: User, platform: SocialPlatform, *, secret_store: SecretStore
) -> tuple[CredentialReference, OAuthTokens]:
    reference = session.scalar(
        select(CredentialReference).where(
            CredentialReference.user_id == user.id,
            CredentialReference.purpose == credentials.oauth_purpose(platform),
        )
    )
    if reference is None or reference.status != credentials.STATUS_VALID:
        raise CredentialUnavailableError(
            f"Aucun credential valide pour {platform.value}."
        )

    try:
        tokens = credentials.read_oauth_tokens(secret_store, reference)
    except credentials.OAuthSecretUnreadableError as exc:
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
    """Marque le credential `expired` et journalise l'evenement.

    N'ecrase jamais un statut deja non `valid` : un `revoked` reflete un choix
    explicite de l'utilisateur, qu'un echec de publication ne doit pas
    reecrire silencieusement (audit de securite, jalon 7).
    """
    if reference.status != credentials.STATUS_VALID:
        return
    reference.status = credentials.STATUS_EXPIRED
    audit.record_event(
        session,
        audit.EVENT_CREDENTIAL_EXPIRED,
        user_id=user.id,
        metadata={"purpose": credentials.oauth_purpose(platform)},
    )


def _retry_after_refresh(
    social_post: SocialPost,
    reference: CredentialReference,
    tokens: OAuthTokens,
    *,
    publisher: SocialPublisherClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> str:
    """Rafraichit le jeton puis retente une seule fois la publication.

    `14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` §4.2.5 impose
    de rafraichir un access token expire avant de considerer le credential
    perdu ; `expired` (`#tokens-oauth-linkedin-twitter-x` §4.2.6, et
    `06-publication-api.md#gestion-des-erreurs-et-retry` §7) est reserve au cas
    ou le refresh token lui-meme est mort. Leve `AuthenticationError` dans ce
    dernier cas, `PublishError` (deja assaini) si la nouvelle tentative echoue
    pour une raison non liee a l'authentification.
    """
    if tokens.refresh_token is None:
        raise AuthenticationError("Aucun refresh token disponible.")

    try:
        refreshed = oauth_client.refresh(social_post.platform, tokens)
    except Exception as exc:
        raise AuthenticationError("Refresh token rejete par la plateforme.") from exc

    secret_store.write(
        reference.secret_manager_ref,
        json.dumps(
            {
                "access_token": refreshed.access_token,
                "refresh_token": refreshed.refresh_token,
            }
        ),
    )

    try:
        return publisher.publish(
            social_post.platform,
            content=social_post.content,
            access_token=refreshed.access_token,
        )
    except AuthenticationError:
        raise
    except PublishError as exc:
        raise PublishError(
            _sanitize_error_message(str(exc), access_token=refreshed.access_token)
        ) from exc


def attempt_publication(
    session: Session,
    user: User,
    social_post: SocialPost,
    publication: Publication,
    *,
    publisher: SocialPublisherClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> Publication:
    """Etapes 4 a 6 de #sequencement-par-post-social-approuve.

    Revalide `social_post.status` en base au moment de l'execution reelle —
    defense en profondeur (#defense-en-profondeur) : un delai peut s'etre
    ecoule entre la creation de `publication` (validee `approved` a ce
    moment-la) et cette execution, potentiellement asynchrone. Revalide aussi
    l'appartenance de `social_post` et `publication` a `user` (voir docstring
    de module) : contrairement a `create_pending_publication`, aucun routeur
    HTTP ne l'aura fait avant cet appel.
    """
    article = session.get(Article, social_post.article_id)
    if article is None or article.user_id != user.id:
        raise ValueError(
            "social_post n'appartient pas a l'utilisateur fourni — "
            "verification d'appartenance echouee avant tout appel externe."
        )
    if publication.social_post_id != social_post.id:
        raise ValueError("publication ne correspond pas au social_post fourni.")

    if social_post.status != ContentStatus.APPROVED:
        return _fail(session, publication, "Le post n'est plus approuve.")

    try:
        reference, tokens = _resolve_credential(
            session, user, social_post.platform, secret_store=secret_store
        )
    except CredentialUnavailableError as exc:
        return _fail(session, publication, str(exc))

    try:
        external_id = publisher.publish(
            social_post.platform,
            content=social_post.content,
            access_token=tokens.access_token,
        )
    except AuthenticationError:
        try:
            external_id = _retry_after_refresh(
                social_post,
                reference,
                tokens,
                publisher=publisher,
                secret_store=secret_store,
                oauth_client=oauth_client,
            )
        except AuthenticationError:
            _expire_credential(session, user, reference, social_post.platform)
            return _fail(
                session,
                publication,
                "Session expiree aupres de la plateforme, reconnexion requise.",
            )
        except PublishError as exc:
            return _fail(session, publication, str(exc))
    except PublishError as exc:
        return _fail(
            session,
            publication,
            _sanitize_error_message(str(exc), access_token=tokens.access_token),
        )

    publication.status = PublicationStatus.PUBLISHED
    publication.external_post_id = external_id
    publication.published_at = datetime.now(UTC)
    session.flush()
    return publication
