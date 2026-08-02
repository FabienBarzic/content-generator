"""Domaine 1 — Identite & configuration.

`users`, `auth_sessions`, `user_llm_configs`, `credential_references`,
`audit_log` (`09-stockage.md#vue-d-ensemble-des-domaines-de-tables`).

Rappel structurant : `credential_references` ne stocke **jamais** la valeur
d'un secret, uniquement une reference vers Scaleway Secret Manager
(`14-configuration-secrets.md#principes`).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.enums import LLM_PROVIDER, LLMProvider
from app.models.mixins import CreatedAt, UUIDPrimaryKey

# Seule valeur autorisee en v1 (`09-stockage.md`, table `users`). En TEXT plutot
# qu'en ENUM PostgreSQL : l'elargissement a d'autres perimetres thematiques est
# une evolution prevue (`index.md#objectif-du-systeme`), et une contrainte CHECK
# se releve sans migration de type.
THEME_SCOPE_V1 = "tech_numerique"


class User(UUIDPrimaryKey, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    theme_label: Mapped[str] = mapped_column(Text, nullable=False)
    theme_scope: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=THEME_SCOPE_V1
    )
    default_llm_provider: Mapped[LLMProvider] = mapped_column(
        LLM_PROVIDER, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            f"theme_scope = '{THEME_SCOPE_V1}'",
            name="theme_scope_v1",
        ),
        # Unicite insensible a la casse : sans cet index, `Alice@example.com` et
        # `alice@example.com` seraient deux comptes distincts pour la meme
        # boite (constat I4 de l'audit du jalon 2). La normalisation est aussi
        # faite cote schemas Pydantic ; l'index la garantit meme pour une
        # ecriture qui contournerait l'API.
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )


class AuthSession(UUIDPrimaryKey, CreatedAt, Base):
    """Session materialisee par un refresh token, jamais stocke en clair."""

    __tablename__ = "auth_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    refresh_token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CredentialReference(UUIDPrimaryKey, CreatedAt, Base):
    """Reference vers un secret — jamais sa valeur.

    `purpose` suit la convention derivable des enums existants :
    `llm_<provider>` ou `<platform>_oauth`
    (`14-configuration-secrets.md#types-de-credentials-couverts`).
    """

    __tablename__ = "credential_references"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    secret_manager_ref: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="valid")


class UserLLMConfig(UUIDPrimaryKey, Base):
    __tablename__ = "user_llm_configs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=False
    )
    provider: Mapped[LLMProvider] = mapped_column(LLM_PROVIDER, nullable=False)
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    credential_reference_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("credential_references.id"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )

    __table_args__ = (UniqueConstraint("user_id", "provider", "model_name"),)


class AuditLog(UUIDPrimaryKey, CreatedAt, Base):
    """Journal des actions sensibles, a but securite.

    Distinct de `corrections` (qualite du contenu genere) et de `reviews`
    (decisions metier) — cf. `09-stockage.md`, table `audit_log`.
    """

    __tablename__ = "audit_log"

    # Nullable pour les evenements pre-authentification (ex. tentative de
    # connexion avec un email inconnu).
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    # `metadata` est reserve par SQLAlchemy (c'est l'objet MetaData de Base) :
    # l'attribut Python est renomme, la colonne garde le nom de la spec.
    event_metadata: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)

    __table_args__ = (
        Index("ix_audit_log_user_id_created_at", "user_id", "created_at"),
        Index("ix_audit_log_event_type_created_at", "event_type", "created_at"),
    )
