"""Job de collecte de metriques, cycle separe
(`10-orchestration-jobs.md#job-de-collecte-de-metriques-cycle-separe`).

Contrairement au job de generation (`app/services/orchestration.py`), celui-ci
n'est **pas** parametre par utilisateur : il agit sur toutes les
`publications` deja `published`, quel que soit leur proprietaire, aux points
de collecte planifies (J+1, J+7). `07-mesure-performance.md#mecanique-de-collecte`
ne le decrit pas comme « un job par utilisateur » — a la difference du run de
generation, aucune isolation n'est requise entre utilisateurs pour une simple
lecture de statistiques d'engagement, et traiter toutes les publications dues
en une seule execution evite d'avoir a enumerer les utilisateurs ailleurs
dans le code applicatif (l'enumeration/le calendrier du cron restent du
ressort de `15-deploiement.md`).

Le point de collecte est determine par **combien de releves existent deja**
pour une publication, pas par une date exacte a atteindre au jour pres :
0 releve -> du a J+1 ; 1 releve -> du a J+7 ; 2 releves ou plus -> termine.
Approximation volontairement simple ; `#mecanique-de-collecte` ne demande pas
davantage de precision pour la v1.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Article, Metric, Publication, PublicationStatus, SocialPost, User
from app.services.metrics_collection import EngagementMetricsClient, collect_metrics
from app.services.providers import OAuthClient
from app.services.secrets import SecretStore

logger = logging.getLogger(__name__)


def _is_due(
    publication: Publication, *, existing_metrics_count: int, now: datetime
) -> bool:
    settings = get_settings()
    if publication.published_at is None:
        return False
    elapsed_days = (now - publication.published_at).days
    if existing_metrics_count == 0:
        return elapsed_days >= settings.metrics_collection_day_1
    if existing_metrics_count == 1:
        return elapsed_days >= settings.metrics_collection_day_2
    return False


def _find_due_publications(session: Session, *, now: datetime) -> list[Publication]:
    rows = session.execute(
        select(Publication, func.count(Metric.id))
        .outerjoin(Metric, Metric.publication_id == Publication.id)
        .where(Publication.status == PublicationStatus.PUBLISHED)
        .group_by(Publication.id)
    ).all()
    return [
        publication
        for publication, metrics_count in rows
        if _is_due(publication, existing_metrics_count=metrics_count, now=now)
    ]


def run_metrics_collection_job(
    session: Session,
    *,
    client: EngagementMetricsClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
    now: datetime | None = None,
) -> list[Metric]:
    """Collecte les metriques dues sur l'ensemble des publications publiees.

    Chaque publication est traitee dans sa propre transaction : l'echec d'une
    collecte (credential expire, panne de plateforme) ne doit pas empecher la
    collecte des autres, meme raisonnement que
    `app/services/orchestration.py:_publish_post_with_retries` pour la
    publication.
    """
    now = now or datetime.now(UTC)
    collected: list[Metric] = []

    for publication in _find_due_publications(session, now=now):
        try:
            social_post = session.get(SocialPost, publication.social_post_id)
            if social_post is None:
                continue
            article = session.get(Article, social_post.article_id)
            if article is None:
                continue
            user = session.get(User, article.user_id)
            if user is None:
                continue

            metric = collect_metrics(
                session,
                user,
                social_post,
                publication,
                client=client,
                secret_store=secret_store,
                oauth_client=oauth_client,
            )
            session.commit()
            collected.append(metric)
        except Exception as exc:
            session.rollback()
            logger.warning(
                "Collecte de metriques en echec pour publication %s (%s)",
                publication.id,
                type(exc).__name__,
            )
            continue

    return collected
