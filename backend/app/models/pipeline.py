"""Domaines 2 a 4 — Veille, calendrier editorial, orchestration.

`sources`, `monitoring_signals` (`01-veille.md`), `editorial_topics`
(`02-calendrier-editorial.md`), `runs` (`10-orchestration-jobs.md`).

Point d'isolation multi-tenant : `sources` est un catalogue **partage entre
utilisateurs** et ne porte donc volontairement pas de `user_id`
(`01-veille.md#perimetre-v1`). Seuls les resultats collectes
(`monitoring_signals`) sont propres a un utilisateur et a un run.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import RUN_STATUS, SOURCE_CATEGORY, RunStatus, SourceCategory
from app.models.mixins import CreatedAt, UUIDPrimaryKey


class Source(UUIDPrimaryKey, Base):
    """Catalogue de sources de veille, partage entre tous les utilisateurs."""

    __tablename__ = "sources"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    url_or_feed: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[SourceCategory] = mapped_column(SOURCE_CATEGORY, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )


class Run(UUIDPrimaryKey, Base):
    """Une execution hebdomadaire complete du pipeline, pour un utilisateur."""

    __tablename__ = "runs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    status: Mapped[RunStatus] = mapped_column(
        RUN_STATUS, nullable=False, server_default=RunStatus.PENDING.value
    )
    # Valeurs de `Component` (`09-stockage.md#enums-centralises`), en TEXT
    # conformement a la spec.
    current_step: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_runs_user_id_status", "user_id", "status"),
        # « Un seul run actif par utilisateur »
        # (`10-orchestration-jobs.md#principes`) porte au niveau du schema.
        #
        # La verification applicative seule etait un check-then-act : plusieurs
        # requetes concurrentes lisaient l'absence de run actif et en creaient
        # chacune un. Un index rend l'invariant vrai quelle que soit la voie
        # d'ecriture — endpoint de declenchement manuel, job d'orchestration,
        # ou script de maintenance.
        Index(
            "uq_runs_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running', 'waiting_review')"),
        ),
    )


class MonitoringSignal(Base):
    """Signal collecte lors d'un run, contextualise a la thematique du tenant.

    Contenu externe non fiable : il ne doit jamais etre transmis au LLM comme
    une instruction (`01-veille.md#securite-contenu-externe-non-fiable`).
    """

    __tablename__ = "monitoring_signals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("runs.id"), nullable=False
    )
    # Nullable si le resultat provient d'une recherche web libre, non rattachee
    # a une source cataloguee.
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sources.id"), nullable=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # Resume court, jamais de citation longue (contrainte copyright).
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_monitoring_signals_user_id_run_id", "user_id", "run_id"),
    )


class EditorialTopic(UUIDPrimaryKey, CreatedAt, Base):
    """Angle editorial candidat, pondere pour la selection hebdomadaire."""

    __tablename__ = "editorial_topics"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    angle_label: Mapped[str] = mapped_column(Text, nullable=False)
    # `a_traiter` | `planifie` | `traite` — statut propre a ce composant, en
    # TEXT conformement a `09-stockage.md`, table `editorial_topics`.
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="a_traiter"
    )
    weight: Mapped[Decimal] = mapped_column(
        Numeric, nullable=False, server_default="1.0"
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index(
            "ix_editorial_topics_user_id_status_weight",
            "user_id",
            "status",
            "weight",
        ),
    )
