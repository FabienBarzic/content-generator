"""Schemas des runs (`11-backend-api.md#runs-orchestration`)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import RunStatus


class RunResponse(BaseModel):
    """Etat d'un run.

    Rappel de `05-revue-humaine.md#semantique-de-runs-status-completed` :
    `completed` signifie que le pipeline s'est deroule sans erreur technique,
    **pas** que le contenu a ete approuve ni publie. Le statut du contenu se lit
    dans `articles.status` / `social_posts.status` / `publications.status`.
    """

    id: uuid.UUID
    status: RunStatus
    current_step: str | None
    started_at: datetime | None
    finished_at: datetime | None
    error_message: str | None


class RunListResponse(BaseModel):
    """Page de resultats. Pagination simple, suffisante au volume v1."""

    items: list[RunResponse]
    total: int
    limit: int
    offset: int
