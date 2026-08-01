"""Fragments de colonnes partages par la plupart des tables.

DRY applique au schema : `id` UUID et `created_at` apparaissent sur la
quasi-totalite des tables de `09-stockage.md`. Les tables a cle composite
(`article_sources`, `rate_limit_counters`) n'utilisent pas `UUIDPrimaryKey`.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column


class UUIDPrimaryKey:
    """Cle primaire UUID generee cote application."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class CreatedAt:
    """Horodatage de creation, valorise par la base."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
