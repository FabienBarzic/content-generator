"""Schemas de mesure de performance et de cout LLM.

`07-mesure-performance.md`, `11-backend-api.md#mesure-de-performance-et-couts`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models import LLMProvider, SocialPlatform


class MetricResponse(BaseModel):
    id: uuid.UUID
    publication_id: uuid.UUID
    collected_at: datetime
    impressions: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    clicks: int | None
    engagement_rate: Decimal | None


class PlatformEngagementAggregate(BaseModel):
    """Agregat d'engagement pour une plateforme, sur la periode demandee."""

    platform: SocialPlatform
    collections_count: int
    impressions: int
    likes: int
    comments: int
    shares: int
    clicks: int
    average_engagement_rate: Decimal | None


class MetricsSummaryResponse(BaseModel):
    period_start: datetime | None
    period_end: datetime | None
    impressions: int
    likes: int
    comments: int
    shares: int
    clicks: int
    average_engagement_rate: Decimal | None
    by_platform: list[PlatformEngagementAggregate]


class ComponentUsageAggregate(BaseModel):
    component: str
    call_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_estimate: Decimal | None


class ProviderUsageAggregate(BaseModel):
    provider: LLMProvider
    call_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_estimate: Decimal | None


class LLMUsageSummaryResponse(BaseModel):
    period_start: datetime | None
    period_end: datetime | None
    currency: str
    call_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_estimate: Decimal | None
    by_component: list[ComponentUsageAggregate]
    by_provider: list[ProviderUsageAggregate]
