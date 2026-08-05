"""Agregats de mesure de performance et de cout LLM
(`11-backend-api.md#mesure-de-performance-et-couts`).

Lecture seule, aucune ressource par identifiant ici (voir
`app/routers/social_posts.py` pour `GET /social-posts/{id}/metrics`) : chaque
agregat s'isole entierement par sa clause `WHERE` — `Article.user_id` pour les
metriques d'engagement (`metrics` ne porte pas de `user_id` propre, isolation
la plus longue du schema, cf. `app/models/review.py`), `LLMCall.user_id`
directement pour l'usage LLM.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.models import Article, LLMCall, Metric, Publication, SocialPlatform, SocialPost
from app.schemas.metrics import (
    ComponentUsageAggregate,
    LLMUsageSummaryResponse,
    MetricsSummaryResponse,
    PlatformEngagementAggregate,
    ProviderUsageAggregate,
)
from app.services.llm_pricing import CURRENCY

router = APIRouter(tags=["mesure de performance"])

SessionDep = Annotated[Session, Depends(get_session)]


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalise une borne de periode en UTC avant comparaison.

    `since`/`until` sont compares a des colonnes `TIMESTAMPTZ`
    (`Metric.collected_at`, `LLMCall.called_at`) : une valeur naive (sans
    fuseau dans la requete HTTP) serait comparee ambigument par PostgreSQL,
    selon le `TimeZone` de la session — audit de securite jalon 8. Une valeur
    deja consciente de son fuseau est convertie, jamais reinterpretee.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@router.get("/metrics/summary")
def read_metrics_summary(
    session: SessionDep,
    current_user: CurrentUser,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
    platform: Annotated[SocialPlatform | None, Query()] = None,
) -> MetricsSummaryResponse:
    since = _as_utc(since)
    until = _as_utc(until)

    conditions = [Article.user_id == current_user.id]
    if since is not None:
        conditions.append(Metric.collected_at >= since)
    if until is not None:
        conditions.append(Metric.collected_at <= until)
    if platform is not None:
        conditions.append(Publication.platform == platform)

    (
        _total_count,
        total_impressions,
        total_likes,
        total_comments,
        total_shares,
        total_clicks,
        average_rate,
    ) = session.execute(
        select(
            func.count(Metric.id),
            func.coalesce(func.sum(Metric.impressions), 0),
            func.coalesce(func.sum(Metric.likes), 0),
            func.coalesce(func.sum(Metric.comments), 0),
            func.coalesce(func.sum(Metric.shares), 0),
            func.coalesce(func.sum(Metric.clicks), 0),
            func.avg(Metric.engagement_rate),
        )
        .select_from(Metric)
        .join(Publication, Publication.id == Metric.publication_id)
        .join(SocialPost, SocialPost.id == Publication.social_post_id)
        .join(Article, Article.id == SocialPost.article_id)
        .where(*conditions)
    ).one()

    by_platform_rows = session.execute(
        select(
            Publication.platform,
            func.count(Metric.id),
            func.coalesce(func.sum(Metric.impressions), 0),
            func.coalesce(func.sum(Metric.likes), 0),
            func.coalesce(func.sum(Metric.comments), 0),
            func.coalesce(func.sum(Metric.shares), 0),
            func.coalesce(func.sum(Metric.clicks), 0),
            func.avg(Metric.engagement_rate),
        )
        .select_from(Metric)
        .join(Publication, Publication.id == Metric.publication_id)
        .join(SocialPost, SocialPost.id == Publication.social_post_id)
        .join(Article, Article.id == SocialPost.article_id)
        .where(*conditions)
        .group_by(Publication.platform)
    ).all()

    return MetricsSummaryResponse(
        period_start=since,
        period_end=until,
        impressions=total_impressions,
        likes=total_likes,
        comments=total_comments,
        shares=total_shares,
        clicks=total_clicks,
        average_engagement_rate=average_rate,
        by_platform=[
            PlatformEngagementAggregate(
                platform=row[0],
                collections_count=row[1],
                impressions=row[2],
                likes=row[3],
                comments=row[4],
                shares=row[5],
                clicks=row[6],
                average_engagement_rate=row[7],
            )
            for row in by_platform_rows
        ],
    )


@router.get("/llm-usage/summary")
def read_llm_usage_summary(
    session: SessionDep,
    current_user: CurrentUser,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
) -> LLMUsageSummaryResponse:
    since = _as_utc(since)
    until = _as_utc(until)

    conditions = [LLMCall.user_id == current_user.id]
    if since is not None:
        conditions.append(LLMCall.called_at >= since)
    if until is not None:
        conditions.append(LLMCall.called_at <= until)

    total_count, total_input, total_output, total_all, total_cost = session.execute(
        select(
            func.count(LLMCall.id),
            func.coalesce(func.sum(LLMCall.input_tokens), 0),
            func.coalesce(func.sum(LLMCall.output_tokens), 0),
            func.coalesce(func.sum(LLMCall.total_tokens), 0),
            func.sum(LLMCall.cost_estimate),
        ).where(*conditions)
    ).one()

    by_component_rows = session.execute(
        select(
            LLMCall.component,
            func.count(LLMCall.id),
            func.coalesce(func.sum(LLMCall.input_tokens), 0),
            func.coalesce(func.sum(LLMCall.output_tokens), 0),
            func.coalesce(func.sum(LLMCall.total_tokens), 0),
            func.sum(LLMCall.cost_estimate),
        )
        .where(*conditions)
        .group_by(LLMCall.component)
    ).all()

    by_provider_rows = session.execute(
        select(
            LLMCall.provider,
            func.count(LLMCall.id),
            func.coalesce(func.sum(LLMCall.input_tokens), 0),
            func.coalesce(func.sum(LLMCall.output_tokens), 0),
            func.coalesce(func.sum(LLMCall.total_tokens), 0),
            func.sum(LLMCall.cost_estimate),
        )
        .where(*conditions)
        .group_by(LLMCall.provider)
    ).all()

    return LLMUsageSummaryResponse(
        period_start=since,
        period_end=until,
        currency=CURRENCY,
        call_count=total_count,
        input_tokens=total_input,
        output_tokens=total_output,
        total_tokens=total_all,
        cost_estimate=total_cost,
        by_component=[
            ComponentUsageAggregate(
                component=row[0],
                call_count=row[1],
                input_tokens=row[2],
                output_tokens=row[3],
                total_tokens=row[4],
                cost_estimate=row[5],
            )
            for row in by_component_rows
        ],
        by_provider=[
            ProviderUsageAggregate(
                provider=row[0],
                call_count=row[1],
                input_tokens=row[2],
                output_tokens=row[3],
                total_tokens=row[4],
                cost_estimate=row[5],
            )
            for row in by_provider_rows
        ],
    )
