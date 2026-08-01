"""Domaine 5 — Generation.

`prompt_versions`, `articles`, `article_sources`, `social_posts`, `llm_calls`
(`03-generation-article.md`, `04-declinaison-sociale.md`).

Deux points d'attention structurants :

- **`social_posts` ne porte pas de `user_id`.** Son isolation multi-tenant
  passe par `article_id` -> `articles.user_id`. C'est le chemin le plus fragile
  du schema pour `17-pratiques-ingenierie.md#tests-d-isolation-multi-tenant`.
- **`llm_calls.target_id` est une FK polymorphe** (vers `articles` ou
  `social_posts` selon `target_type`) : aucune contrainte SQL ne peut la
  garantir, la coherence est donc a la charge de l'application.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import (
    CONTENT_STATUS,
    LLM_PROVIDER,
    SOCIAL_PLATFORM,
    ContentStatus,
    LLMProvider,
    SocialPlatform,
)
from app.models.mixins import CreatedAt, UUIDPrimaryKey

# Valeurs admises pour les colonnes `target_type` polymorphes.
TARGET_TYPE_ARTICLE = "article"
TARGET_TYPE_SOCIAL_POST = "social_post"


class PromptVersion(UUIDPrimaryKey, CreatedAt, Base):
    """Version de prompt, partagee entre tous les utilisateurs en v1.

    La source de verite reste le fichier versionne dans le depot
    (`03-generation-article.md#source-de-verite-fichiers-versionnes-dans-le`) ;
    cette table en est une copie synchronisee au deploiement.
    """

    __tablename__ = "prompt_versions"

    # `article_generation` ou `social_repurposing`, cf. `Component`.
    component: Mapped[str] = mapped_column(Text, nullable=False)
    version_label: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    changelog: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    __table_args__ = (
        # Garantit au niveau du schema qu'une seule version est active par
        # composant. `03-generation-article.md#un-seul-prompt-actif-a-la-fois`
        # pose la regle ; l'index unique partiel la rend impossible a violer,
        # meme par une transaction concurrente ou un script de maintenance.
        Index(
            "uq_prompt_versions_active_per_component",
            "component",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )


class Article(UUIDPrimaryKey, CreatedAt, Base):
    __tablename__ = "articles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("runs.id"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("editorial_topics.id"), nullable=False
    )
    prompt_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("prompt_versions.id"), nullable=False
    )
    # Fournisseur reellement utilise : peut differer du defaut de l'utilisateur.
    llm_provider_used: Mapped[LLMProvider] = mapped_column(LLM_PROVIDER, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ContentStatus] = mapped_column(
        CONTENT_STATUS, nullable=False, server_default=ContentStatus.DRAFT.value
    )

    __table_args__ = (Index("ix_articles_user_id_status", "user_id", "status"),)


class ArticleSource(Base):
    """Signaux de veille effectivement cites par un article."""

    __tablename__ = "article_sources"

    article_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("articles.id"), primary_key=True
    )
    monitoring_signal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("monitoring_signals.id"), primary_key=True
    )


class SocialPost(UUIDPrimaryKey, CreatedAt, Base):
    """Declinaison sociale d'un article. Isolation via `articles.user_id`."""

    __tablename__ = "social_posts"

    article_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("articles.id"), nullable=False
    )
    platform: Mapped[SocialPlatform] = mapped_column(SOCIAL_PLATFORM, nullable=False)
    prompt_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("prompt_versions.id"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ContentStatus] = mapped_column(
        CONTENT_STATUS, nullable=False, server_default=ContentStatus.DRAFT.value
    )

    __table_args__ = (
        Index("ix_social_posts_article_id_status", "article_id", "status"),
    )


class LLMCall(Base):
    """Un enregistrement par appel LLM effectif, y compris en echec.

    Granularite volontairement non agregee : c'est elle qui permet le calcul
    d'un cout par contenu, par semaine ou par utilisateur
    (`09-stockage.md#points-de-vigilance-pour-les-composants-consommateurs`).
    """

    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    # Nullable pour couvrir les appels hors run (ex. test manuel).
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("runs.id"), nullable=True
    )
    component: Mapped[str] = mapped_column(Text, nullable=False)
    target_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    # FK polymorphe : pas de contrainte SQL possible.
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    provider: Mapped[LLMProvider] = mapped_column(LLM_PROVIDER, nullable=False)
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("prompt_versions.id"), nullable=True
    )
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    # Denormalise pour faciliter les agregations.
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    # Estimation calculee cote application depuis une grille tarifaire en
    # configuration, jamais recuperee d'une API de facturation.
    cost_estimate: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    currency: Mapped[str] = mapped_column(Text, nullable=False, server_default="USD")
    called_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="success")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "target_type IS NULL OR target_type IN "
            f"('{TARGET_TYPE_ARTICLE}', '{TARGET_TYPE_SOCIAL_POST}')",
            name="target_type_values",
        ),
        Index("ix_llm_calls_user_id_called_at", "user_id", "called_at"),
        Index("ix_llm_calls_run_id", "run_id"),
    )
