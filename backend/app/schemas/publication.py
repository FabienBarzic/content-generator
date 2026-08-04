"""Schemas de publication (`11-backend-api.md#publication`).

`06-publication-api.md#sequencement-par-post-social-approuve`.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import PublicationStatus, SocialPlatform


class PublicationResponse(BaseModel):
    id: uuid.UUID
    social_post_id: uuid.UUID
    platform: SocialPlatform
    status: PublicationStatus
    external_post_id: str | None
    published_at: datetime | None
    error_message: str | None
