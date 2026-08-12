"""Schemas des articles et posts sociaux (`11-backend-api.md`).

`03-generation-article.md#contrat-de-sortie` et
`04-declinaison-sociale.md#contrat-de-sortie`.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.models import LLMProvider, SocialPlatform

# Bornes defensives, non specifiees par la spec : un compte authentifie ne
# doit pas pouvoir ecrire un volume arbitraire dans une colonne `Text`
# (audit de securite, jalon 7). `BODY_MAX_LENGTH` couvre le corps le plus
# volumineux (article) ; `CONTENT_MAX_LENGTH` un post social, plus court par
# nature — aucune des deux ne verifie les limites propres a une plateforme
# (LinkedIn/Twitter), qui restent hors perimetre v1.
BODY_MAX_LENGTH = 50_000
CONTENT_MAX_LENGTH = 5_000


class ContentStatusOut(StrEnum):
    """Reprend `content_status` (`09-stockage.md#enums-centralises`).

    Duplique ici plutot que reexporte : `ContentStatus` (SQLAlchemy) et ce
    schema partagent les memes valeurs par construction, mais un schema de
    reponse ne doit jamais exposer un type ORM directement
    (`11-backend-api.md#principes`).
    """

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class ArticleSourceOut(BaseModel):
    """Signal de veille effectivement cite par l'article — jamais le
    contenu externe brut (`monitoring_signals.summary`), uniquement de quoi
    l'identifier et y renvoyer (`url`, `title`) : le contenu complet reste
    du texte non fiable, deja neutralise a l'ingestion
    (`app/services/monitoring.py`), mais toujours strictement delimite
    quand il traverse jusqu'a un prompt — un affichage direct au frontend
    l'expose maintenant tel quel a l'ecran de revue, jamais reinjecte dans
    un appel LLM ulterieur.
    """

    id: uuid.UUID
    url: str
    title: str


class ArticleResponse(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    topic_id: uuid.UUID
    prompt_version_id: uuid.UUID
    llm_provider_used: LLMProvider
    title: str
    body_markdown: str
    status: ContentStatusOut
    created_at: datetime
    # `12-frontend-web.md#revue-humaine-parcours` (point 3) et
    # `#ecrans-principaux` ("Détail article") exigent tous deux l'affichage
    # des sources citées — absent du contrat initial du jalon 3, ajoute au
    # jalon 10 pour que le frontend puisse les consommer sans nouvel
    # endpoint (`17-pratiques-ingenierie.md#dry` : le schema OpenAPI reste
    # le contrat unique).
    sources: list[ArticleSourceOut] = []


class ArticleListResponse(BaseModel):
    """Page de resultats. Pagination simple, suffisante au volume v1."""

    items: list[ArticleResponse]
    total: int
    limit: int
    offset: int


class ArticleUpdate(BaseModel):
    """Edition manuelle directe, independante du flux de revue.

    `11-backend-api.md#revue-humaine-gate-detail-du-comportement-dans` decrit
    `PATCH /articles/{id}` comme un endpoint distinct de
    `POST /articles/{id}/review` — ce dernier porte sa propre voie d'edition
    via `edited_content` sur l'action `edited`
    (`05-revue-humaine.md#revue-de-l-article-obligatoire-en-premier`).
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    body_markdown: str | None = Field(
        default=None, min_length=1, max_length=BODY_MAX_LENGTH
    )


class SocialPostResponse(BaseModel):
    id: uuid.UUID
    article_id: uuid.UUID
    platform: SocialPlatform
    prompt_version_id: uuid.UUID
    content: str
    status: ContentStatusOut
    created_at: datetime


class SocialPostUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(
        default=None, min_length=1, max_length=CONTENT_MAX_LENGTH
    )
