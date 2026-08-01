"""Enums centralises du schema.

Transcription directe de `specs/components/09-stockage.md#enums-centralises`.
Ces types sont definis **une seule fois ici** et reutilises a l'identique par
tous les composants — jamais redeclares localement, meme en apparence
equivalents (`17-pratiques-ingenierie.md#dry`).

Piege SQLAlchemy desamorce ici : `sa.Enum(MonEnum)` persiste par defaut le
**nom** du membre Python (`PENDING`), pas sa valeur (`pending`). Le helper
`pg_enum` force `values_callable` pour que la base contienne exactement les
valeurs listees dans la spec.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


class RunStatus(StrEnum):
    """Statut d'un run — `runs`, `10-orchestration-jobs.md`."""

    PENDING = "pending"
    RUNNING = "running"
    WAITING_REVIEW = "waiting_review"
    COMPLETED = "completed"
    FAILED = "failed"


class ContentStatus(StrEnum):
    """Statut d'un contenu — `articles`, `social_posts`, `05-revue-humaine.md`."""

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class PublicationStatus(StrEnum):
    """Statut d'une publication — `publications`, `06-publication-api.md`."""

    PENDING = "pending"
    PUBLISHED = "published"
    FAILED = "failed"


class LLMProvider(StrEnum):
    """Fournisseur LLM — extensible, cf. `09-stockage.md#enums-centralises`.

    En v1 seul `anthropic` est reellement branche derriere l'interface
    d'abstraction (`03-generation-article.md#gestion-multi-fournisseur`) ; les
    autres valeurs existent dans le type pour que l'ajout d'un fournisseur ne
    demande pas de migration d'enum.
    """

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    DEEPSEEK = "deepseek"
    MISTRAL = "mistral"


class SocialPlatform(StrEnum):
    """Plateforme sociale — `social_posts`, `publications`, `metrics`."""

    LINKEDIN = "linkedin"
    TWITTER = "twitter"


class SourceCategory(StrEnum):
    """Categorie de source de veille — `sources`, cf. `01-veille.md`."""

    ACTUALITE_CHAUDE = "actualite_chaude"
    SIGNAL_TERRAIN = "signal_terrain"
    BASE_INTERNE = "base_interne"


class CorrectionType(StrEnum):
    """Type de correction humaine — `corrections`, `08-post-mortem.md`.

    Valeurs en francais : ce sont des valeurs metier, pas des identifiants
    techniques (convention de langue de `meta.md`).
    """

    TON = "ton"
    FAIT_ERRONE = "fait_errone"
    STRUCTURE = "structure"
    ACCROCHE = "accroche"
    SOURCING = "sourcing"
    AUTRE = "autre"


def pg_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """Construit un type ENUM PostgreSQL qui persiste les valeurs, pas les noms."""
    return SAEnum(
        enum_cls,
        name=name,
        values_callable=lambda cls: [member.value for member in cls],
        native_enum=True,
    )


# Instances partagees : un seul type PostgreSQL par enum, quel que soit le
# nombre de tables qui l'utilisent.
RUN_STATUS = pg_enum(RunStatus, "run_status")
CONTENT_STATUS = pg_enum(ContentStatus, "content_status")
PUBLICATION_STATUS = pg_enum(PublicationStatus, "publication_status")
LLM_PROVIDER = pg_enum(LLMProvider, "llm_provider")
SOCIAL_PLATFORM = pg_enum(SocialPlatform, "social_platform")
SOURCE_CATEGORY = pg_enum(SourceCategory, "source_category")
CORRECTION_TYPE = pg_enum(CorrectionType, "correction_type")


class Component(StrEnum):
    """Valeurs techniques de `component` / `current_step`.

    Table de correspondance fichier composant -> valeur technique de
    `09-stockage.md#enums-centralises`. Stockees en TEXT et non en ENUM
    PostgreSQL (la spec definit ces colonnes en TEXT), mais centralisees ici
    pour que le mapping ait une source de verite unique cote code.
    """

    MONITORING = "monitoring"
    EDITORIAL_CALENDAR = "editorial_calendar"
    ARTICLE_GENERATION = "article_generation"
    SOCIAL_REPURPOSING = "social_repurposing"
    HUMAN_REVIEW = "human_review"
    PUBLICATION = "publication"
    PERFORMANCE_MEASUREMENT = "performance_measurement"
    POST_MORTEM = "post_mortem"
    ORCHESTRATION = "orchestration"
