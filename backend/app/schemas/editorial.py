"""Schemas du calendrier editorial (`11-backend-api.md#calendrier-editorial`)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class TopicStatus(StrEnum):
    """Statuts de `editorial_topics` (`09-stockage.md`, table `editorial_topics`).

    Valeurs en francais : ce sont des valeurs metier, conformement a la
    convention de langue de `meta.md`. Elles sont reprises telles quelles de la
    spec, sans enum divergent
    (`09-stockage.md#points-de-vigilance-pour-les-composants-consommateurs`).
    """

    A_TRAITER = "a_traiter"
    PLANIFIE = "planifie"
    TRAITE = "traite"


class TopicCreate(BaseModel):
    angle_label: str = Field(min_length=1, max_length=500)
    weight: Decimal = Field(default=Decimal("1.0"), ge=0)


class TopicUpdate(BaseModel):
    """Champs modifiables. Tous optionnels : mise a jour partielle."""

    angle_label: str | None = Field(default=None, min_length=1, max_length=500)
    weight: Decimal | None = Field(default=None, ge=0)
    status: TopicStatus | None = None


class TopicResponse(BaseModel):
    id: uuid.UUID
    angle_label: str
    status: TopicStatus
    weight: Decimal
    last_used_at: datetime | None
    created_at: datetime
