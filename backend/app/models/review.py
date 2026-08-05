"""Domaines 6 et 7 — Revue & publication, mesure & amelioration continue.

`reviews` (`05-revue-humaine.md`), `publications` (`06-publication-api.md`),
`metrics` (`07-mesure-performance.md`), `corrections` (`08-post-mortem.md`).

Isolation multi-tenant : seule `reviews` porte un `user_id`. `publications`,
`metrics` et `corrections` s'isolent par jointure — respectivement via
`social_posts` -> `articles`, via `publications` -> `social_posts` ->
`articles`, et via `reviews`. Ces chemins sont les plus longs du schema, donc
ceux que les tests d'isolation doivent couvrir en priorite.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import (
    CORRECTION_TYPE,
    PUBLICATION_STATUS,
    SOCIAL_PLATFORM,
    CorrectionType,
    PublicationStatus,
    SocialPlatform,
)
from app.models.generation import TARGET_TYPE_ARTICLE, TARGET_TYPE_SOCIAL_POST
from app.models.mixins import CreatedAt, UUIDPrimaryKey

# Actions possibles lors d'une revue (`09-stockage.md`, table `reviews`).
REVIEW_ACTIONS = ("approved", "rejected", "edited")


class Review(Base):
    """Trace une action de revue humaine sur un article ou un post social.

    `target_id` est une FK polymorphe : aucune contrainte SQL ne peut la
    garantir, la coherence avec `target_type` releve de l'application.
    """

    __tablename__ = "reviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    # Contenu apres edition humaine, si `action = edited`.
    edited_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            f"target_type IN ('{TARGET_TYPE_ARTICLE}', '{TARGET_TYPE_SOCIAL_POST}')",
            name="target_type_values",
        ),
        CheckConstraint(
            "action IN (" + ", ".join(f"'{a}'" for a in REVIEW_ACTIONS) + ")",
            name="action_values",
        ),
    )


class Publication(UUIDPrimaryKey, Base):
    """Publication d'un post social sur une plateforme.

    Au plus un enregistrement par `social_post_id` — porte au niveau du
    schema (`UniqueConstraint` ci-dessous), pas seulement verifie en
    application, pour la meme raison que `uq_runs_one_active_per_user`
    (`app/models/pipeline.py`) : un `SELECT` puis `INSERT` laisserait passer
    deux requetes concurrentes. Cette contrainte porte aussi la regle de
    retry de `06-publication-api.md#gestion-des-erreurs-et-retry` — une
    tentative retentee **reutilise** cet unique enregistrement (mise a jour
    en place), elle n'en cree jamais un second.
    """

    __tablename__ = "publications"

    social_post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("social_posts.id"), nullable=False, unique=True
    )
    platform: Mapped[SocialPlatform] = mapped_column(SOCIAL_PLATFORM, nullable=False)
    status: Mapped[PublicationStatus] = mapped_column(
        PUBLICATION_STATUS,
        nullable=False,
        server_default=PublicationStatus.PENDING.value,
    )
    # Identifiant du post cote LinkedIn/Twitter une fois publie.
    external_post_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class Metric(UUIDPrimaryKey, Base):
    """Releve d'engagement d'un post social publie.

    Perimetre v1 : uniquement les posts sociaux publies via API. Les metriques
    de l'article lui-meme sont hors scope, faute de mecanisme de diffusion
    (`07-mesure-performance.md#perimetre-v1`).

    Plusieurs releves par publication, distingues par `collected_at` — la
    collecte est differee et repetee (J+1, J+7), pas figee.
    """

    __tablename__ = "metrics"

    publication_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("publications.id"), nullable=False
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    impressions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shares: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clicks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Calcule a la collecte ; la formule est documentee dans le code du
    # composant de mesure pour rester ajustable sans migration.
    engagement_rate: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)

    __table_args__ = (
        Index(
            "ix_metrics_publication_id_collected_at", "publication_id", "collected_at"
        ),
    )


class Correction(UUIDPrimaryKey, CreatedAt, Base):
    """Journal de post-mortem, rattache a la revue qui l'a produite.

    Saisie optionnelle en v1 : ne pas bloquer l'utilisateur avec un formulaire
    obligatoire a chaque correction (`08-post-mortem.md#statut-v1-saisie-optionnelle`).
    """

    __tablename__ = "corrections"

    review_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reviews.id"), nullable=False
    )
    correction_type: Mapped[CorrectionType] = mapped_column(
        CORRECTION_TYPE, nullable=False
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
