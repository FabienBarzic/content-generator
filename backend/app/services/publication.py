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

La resolution du credential OAuth, son rafraichissement et son expiration sont
delegues a `app/services/credentials.py` (`call_platform_with_refresh`) —
logique partagee avec `app/services/metrics_collection.py`, qui appelle les
memes plateformes au nom d'un utilisateur (jalon 8).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    Article,
    ContentStatus,
    Publication,
    PublicationStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import credentials
from app.services.providers import OAuthClient
from app.services.secrets import SecretStore

# Borne de securite sur un message d'erreur persiste puis renvoye au client
# par `GET /social-posts/{id}/publication` — jamais de chaine non bornee
# d'origine tierce en base (audit de securite, jalon 7).
_ERROR_MESSAGE_MAX_LENGTH = 500


class PublishError(RuntimeError):
    """Echec de publication, quelle qu'en soit la cause."""


class AuthenticationError(PublishError, credentials.PlatformAuthenticationError):
    """Credential rejete par la plateforme (401/403) ou refresh token mort.

    Herite aussi de `credentials.PlatformAuthenticationError` : c'est ce type
    que `credentials.call_platform_with_refresh` reconnait pour declencher un
    rafraichissement puis, en cas d'echec persistant, l'expiration du
    credential (`06-publication-api.md#gestion-des-erreurs-et-retry`).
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
        client par `GET /social-posts/{id}/publication`.
        `credentials.call_platform_with_refresh` neutralise defensivement
        `access_token` s'il apparait malgre tout dans le message, mais un
        futur adaptateur reel ne doit pas s'y fier.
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


def _fail(session: Session, publication: Publication, message: str) -> Publication:
    publication.status = PublicationStatus.FAILED
    publication.error_message = message[:_ERROR_MESSAGE_MAX_LENGTH]
    session.flush()
    return publication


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

    def _call_publisher(access_token: str) -> str:
        return publisher.publish(
            social_post.platform,
            content=social_post.content,
            access_token=access_token,
        )

    try:
        external_id = credentials.call_platform_with_refresh(
            session,
            user,
            social_post.platform,
            secret_store=secret_store,
            oauth_client=oauth_client,
            call=_call_publisher,
        )
    except credentials.CredentialUnavailableError as exc:
        return _fail(session, publication, str(exc))
    except credentials.PlatformAuthenticationError:
        # Catche aussi bien `AuthenticationError` (levee par `_call_publisher`)
        # que le rejet direct de `call_platform_with_refresh` (aucun refresh
        # token disponible, ou rafraichissement lui-meme rejete) : dans les
        # deux cas, le credential est deja marque `expired` et journalise.
        return _fail(
            session,
            publication,
            "Session expiree aupres de la plateforme, reconnexion requise.",
        )
    except PublishError as exc:
        # Deja assaini par `call_platform_with_refresh` avant remontee.
        return _fail(session, publication, str(exc))
    except Exception as exc:
        # Echec transitoire non lie a l'authentification (ex. panne reseau
        # pendant un rafraichissement de jeton) : `attempt_publication` ne
        # doit jamais laisser une exception echapper sans conclure sur l'etat
        # de `publication` — `credentials.call_platform_with_refresh` ne
        # normalise plus ce cas en `PlatformAuthenticationError` (audit de
        # securite jalon 8, pour ne plus confondre panne reseau et vrai rejet
        # d'authentification), donc ce filet devient necessaire ici. Deja
        # assaini de tout jeton par `call_platform_with_refresh`.
        return _fail(session, publication, str(exc))

    publication.status = PublicationStatus.PUBLISHED
    publication.external_post_id = external_id
    publication.published_at = datetime.now(UTC)
    session.flush()
    return publication
