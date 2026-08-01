"""Tables de securite absentes de `09-stockage.md`.

**Ajouts explicites au schema specifie**, arbitres avec l'utilisateur avant
implementation et repercutes dans `09-stockage.md` — ils ne sont pas une
improvisation :

- `one_time_tokens` : `13-auth-multi-tenant.md#reinitialisation-de-mot-de-passe`
  exige un lien de reset « a usage unique » et
  `14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` un `state`
  OAuth « a usage unique », sans qu'aucune table ne permette de constater
  qu'un jeton a deja servi. Un JWT signe ne suffit pas : il reste rejouable
  jusqu'a son expiration.
- `rate_limit_counters` : `11-backend-api.md#principes` impose un rate
  limiting sur toute l'API et
  `13-auth-multi-tenant.md#securite-complementaire` un verrouillage apres
  echecs de connexion. Le backend tourne sur Serverless Containers
  multi-instances (`15-deploiement.md`), ou un compteur en memoire de process
  ne protege rien.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import CreatedAt, UUIDPrimaryKey


class OneTimeToken(UUIDPrimaryKey, CreatedAt, Base):
    """Jeton a usage unique : reset de mot de passe, `state` OAuth.

    Le jeton n'est jamais stocke en clair — seul son hash l'est, comme pour
    `auth_sessions.refresh_token_hash`. La consommation se materialise par
    `used_at`, ce qui rend le rejeu detectable et auditable.
    """

    __tablename__ = "one_time_tokens"

    # Nullable : un `state` OAuth peut etre emis avant que l'utilisateur ne
    # soit resolu dans certains flux, et un reset de mot de passe demande pour
    # un email inconnu ne doit pas trahir l'existence du compte.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    # Contexte structure (JSON), ex. la plateforme visee pour un `state` OAuth.
    # Jamais de secret en clair.
    token_metadata: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # La verification se fait toujours par hash : c'est le seul acces.
        Index("ix_one_time_tokens_token_hash", "token_hash", unique=True),
        # Purge periodique des jetons expires.
        Index("ix_one_time_tokens_expires_at", "expires_at"),
    )


class RateLimitCounter(Base):
    """Compteur a fenetre glissante, partage entre instances du backend.

    `key` identifie le sujet limite (`user:<id>`, `ip:<addr>`,
    `login:<email>`), `window_start` le debut de la fenetre courante. L'ecriture
    se fait en `INSERT ... ON CONFLICT DO UPDATE`, atomique cote PostgreSQL,
    donc correcte meme si plusieurs instances comptent en parallele.
    """

    __tablename__ = "rate_limit_counters"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    __table_args__ = (
        # Purge des fenetres expirees.
        Index("ix_rate_limit_counters_window_start", "window_start"),
    )
