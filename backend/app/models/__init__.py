"""Modeles SQLAlchemy du schema multi-tenant.

Transcription de `specs/components/09-stockage.md`, organisee selon les
domaines de #vue-d-ensemble-des-domaines-de-tables, plus `security.py` pour les
deux tables ajoutees par arbitrage explicite.

Importer ce paquet suffit a enregistrer toutes les tables sur `Base.metadata` —
c'est ce dont Alembic a besoin pour l'autogeneration.

Note : aucune `relationship()` n'est declaree a ce stade. Le jalon 1 pose le
schema ; les traversees ORM seront ajoutees quand un composant en aura
reellement besoin, plutot que par anticipation.
"""

from __future__ import annotations

from app.models.enums import (
    CONTENT_STATUS,
    CORRECTION_TYPE,
    LLM_PROVIDER,
    PUBLICATION_STATUS,
    RUN_STATUS,
    SOCIAL_PLATFORM,
    SOURCE_CATEGORY,
    Component,
    ContentStatus,
    CorrectionType,
    LLMProvider,
    PublicationStatus,
    RunStatus,
    SocialPlatform,
    SourceCategory,
)
from app.models.generation import (
    TARGET_TYPE_ARTICLE,
    TARGET_TYPE_SOCIAL_POST,
    Article,
    ArticleSource,
    LLMCall,
    PromptVersion,
    SocialPost,
)
from app.models.identity import (
    THEME_SCOPE_V1,
    AuditLog,
    AuthSession,
    CredentialReference,
    User,
    UserLLMConfig,
)
from app.models.pipeline import EditorialTopic, MonitoringSignal, Run, Source
from app.models.review import (
    REVIEW_ACTIONS,
    Correction,
    Metric,
    Publication,
    Review,
)
from app.models.security import OneTimeToken, RateLimitCounter

__all__ = [
    "CONTENT_STATUS",
    "CORRECTION_TYPE",
    "LLM_PROVIDER",
    "PUBLICATION_STATUS",
    "REVIEW_ACTIONS",
    "RUN_STATUS",
    "SOCIAL_PLATFORM",
    "SOURCE_CATEGORY",
    "TARGET_TYPE_ARTICLE",
    "TARGET_TYPE_SOCIAL_POST",
    "THEME_SCOPE_V1",
    "Article",
    "ArticleSource",
    "AuditLog",
    "AuthSession",
    "Component",
    "ContentStatus",
    "Correction",
    "CorrectionType",
    "CredentialReference",
    "EditorialTopic",
    "LLMCall",
    "LLMProvider",
    "Metric",
    "MonitoringSignal",
    "OneTimeToken",
    "PromptVersion",
    "Publication",
    "PublicationStatus",
    "RateLimitCounter",
    "Review",
    "Run",
    "RunStatus",
    "SocialPlatform",
    "SocialPost",
    "Source",
    "SourceCategory",
    "User",
    "UserLLMConfig",
]
