"""Schemas de la revue humaine.

`11-backend-api.md#revue-humaine-gate-detail-du-comportement-dans`,
`05-revue-humaine.md`, `08-post-mortem.md#mecanique`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import CorrectionType
from app.schemas.generation import BODY_MAX_LENGTH


class ReviewAction(StrEnum):
    """Reprend `REVIEW_ACTIONS` (`app/models/generation.py`)."""

    APPROVED = "approved"
    REJECTED = "rejected"
    EDITED = "edited"


class ReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ReviewAction
    # Requis uniquement pour `action = edited` — valide dynamiquement
    # ci-dessous, une contrainte statique sur le champ ne pourrait pas
    # dependre de la valeur d'un autre champ.
    # Borne sur la plus grande des deux cibles possibles (article) : ce schema
    # est partage par la revue d'article et de post social
    # (`app/routers/articles.py`, `app/routers/social_posts.py`).
    edited_content: str | None = Field(
        default=None, min_length=1, max_length=BODY_MAX_LENGTH
    )
    comment: str | None = Field(default=None, max_length=2000)
    # Saisie optionnelle, tout ou rien
    # (`08-post-mortem.md#statut-v1-saisie-optionnelle`).
    correction_type: CorrectionType | None = None
    summary: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _check_conditional_fields(self) -> ReviewCreate:
        if self.action == ReviewAction.EDITED and not self.edited_content:
            raise ValueError("edited_content est requis pour l'action 'edited'.")
        if (self.correction_type is None) != (self.summary is None):
            raise ValueError(
                "correction_type et summary doivent etre fournis ensemble."
            )
        return self


class ReviewResponse(BaseModel):
    id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    action: ReviewAction
    edited_content: str | None
    comment: str | None
    reviewed_at: datetime
