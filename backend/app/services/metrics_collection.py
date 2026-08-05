"""Collecte des metriques d'engagement (`07-mesure-performance.md`).

`collect_metrics` est le service pret a l'emploi que l'orchestration
(`10-orchestration-jobs.md`, pas encore implementee) invoquera aux points de
collecte planifies (J+1, J+7, cf. `#mecanique-de-collecte`) — aucun endpoint
HTTP ne l'appelle directement, meme raisonnement que
`app/services/publication.py` : un appel externe potentiellement long ne doit
jamais bloquer une requete HTTP.

Comme pour `SocialPublisherClient`, aucun adaptateur reel n'est branche :
aucune spec ne documente le format des API d'engagement LinkedIn/Twitter.

La resolution du credential OAuth, son rafraichissement et son expiration
sont delegues a `app/services/credentials.py` (`call_platform_with_refresh`)
— logique partagee avec `app/services/publication.py`, qui appelle les memes
plateformes au nom d'un utilisateur.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from sqlalchemy.orm import Session

from app.models import (
    Article,
    Metric,
    Publication,
    PublicationStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import credentials
from app.services.providers import OAuthClient
from app.services.secrets import SecretStore


@dataclass(frozen=True)
class EngagementSnapshot:
    """Statistiques brutes retournees par une plateforme a un instant donne.

    Chaque champ est nullable independamment : les plateformes n'exposent pas
    toutes les memes metriques (`#mecanique-de-collecte`, point 3).
    """

    impressions: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    clicks: int | None = None


class MetricsCollectionError(RuntimeError):
    """Echec de collecte, quelle qu'en soit la cause."""


class AuthenticationError(
    MetricsCollectionError, credentials.PlatformAuthenticationError
):
    """Credential rejete par la plateforme (401/403) ou refresh token mort.

    Meme role qu'`app/services/publication.py:AuthenticationError` — type
    reconnu par `credentials.call_platform_with_refresh` pour declencher un
    rafraichissement puis, en cas d'echec persistant, l'expiration du
    credential.
    """


class EngagementMetricsClient(Protocol):
    """Contrat commun aux plateformes sociales, mockable en test.

    Meme raisonnement que `SocialPublisherClient`
    (`app/services/publication.py`) : aucune spec ne documente le format des
    API d'engagement LinkedIn/Twitter, donc aucun adaptateur reel n'est
    branche en v1 — le brancher sur une hypothese non verifiee reproduirait
    l'erreur deja commise et corrigee au jalon 4.
    """

    def fetch_engagement(
        self, platform: SocialPlatform, *, external_post_id: str, access_token: str
    ) -> EngagementSnapshot:
        """Recupere les statistiques d'engagement disponibles pour un post.

        Le message d'une `MetricsCollectionError` levee ici ne doit jamais
        contenir `access_token` — meme contrat que
        `SocialPublisherClient.publish`.
        """
        ...


def compute_engagement_rate(snapshot: EngagementSnapshot) -> Decimal | None:
    """Taux d'engagement = interactions totales / impressions.

    Formule documentee ici plutot que dans les specs
    (`07-mesure-performance.md#mecanique-de-collecte`, point 4) pour rester
    ajustable sans migration de schema. `None` si `impressions` est absent ou
    nul : un taux calcule sur une base de zero n'a pas de sens et fausserait
    les moyennes du dashboard (`GET /metrics/summary`).
    """
    if not snapshot.impressions:
        return None
    interactions = sum(
        value or 0
        for value in (
            snapshot.likes,
            snapshot.comments,
            snapshot.shares,
            snapshot.clicks,
        )
    )
    return Decimal(interactions) / Decimal(snapshot.impressions)


def collect_metrics(
    session: Session,
    user: User,
    social_post: SocialPost,
    publication: Publication,
    *,
    client: EngagementMetricsClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> Metric:
    """Cree un enregistrement `metrics` a partir d'une collecte reussie.

    Revalide l'appartenance de `social_post`/`publication` a `user`, et que
    `publication.status = published` (defense en profondeur, meme
    raisonnement que `app/services/publication.py:attempt_publication`) :
    aucun routeur HTTP ne fait cette verification en amont, l'orchestration
    invoquera cette fonction directement.

    Ne cree **aucun** enregistrement en cas d'echec : contrairement a
    `publications`, `metrics` n'a ni statut ni message d'erreur pour
    representer une tentative ratee (`09-stockage.md`, table `metrics`).
    L'echec est donc laisse a la charge de l'appelant — retenter au prochain
    point de collecte planifie — et l'exception est propagee telle quelle
    (deja assainie de tout jeton par `credentials.call_platform_with_refresh`)
    plutot qu'avalee.
    """
    article = session.get(Article, social_post.article_id)
    if article is None or article.user_id != user.id:
        raise ValueError(
            "social_post n'appartient pas a l'utilisateur fourni — "
            "verification d'appartenance echouee avant tout appel externe."
        )
    if publication.social_post_id != social_post.id:
        raise ValueError("publication ne correspond pas au social_post fourni.")
    if publication.status != PublicationStatus.PUBLISHED:
        raise MetricsCollectionError(
            "Impossible de collecter des metriques pour une publication non publiee."
        )
    external_post_id = publication.external_post_id
    if external_post_id is None:
        raise MetricsCollectionError(
            "Publication publiee sans identifiant externe — etat incoherent."
        )

    def _call_client(access_token: str) -> EngagementSnapshot:
        return client.fetch_engagement(
            social_post.platform,
            external_post_id=external_post_id,
            access_token=access_token,
        )

    snapshot = credentials.call_platform_with_refresh(
        session,
        user,
        social_post.platform,
        secret_store=secret_store,
        oauth_client=oauth_client,
        call=_call_client,
    )

    metric = Metric(
        publication_id=publication.id,
        impressions=snapshot.impressions,
        likes=snapshot.likes,
        comments=snapshot.comments,
        shares=snapshot.shares,
        clicks=snapshot.clicks,
        engagement_rate=compute_engagement_rate(snapshot),
    )
    session.add(metric)
    session.flush()
    return metric
