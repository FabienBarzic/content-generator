"""Seed de la version v2 du prompt article_generation, inactive.

`03-generation-article.md#creation-d-une-nouvelle-version` : une nouvelle
version est inseree `is_active = false` — rollout prudent, activee ensuite par
la commande CLI dediee (`app.cli.activate_prompt_version`), jamais
automatiquement au deploiement.

Retour utilisateur : l'article genere avec `v1` etait juge trop court et sans
structure identifiable (`prompts/article_generation/v2.md`, changelog).

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# alembic/versions/0008_....py -> alembic/versions -> alembic -> backend
BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_ROOT = BACKEND_ROOT / "prompts"

COMPONENT = "article_generation"
VERSION_LABEL = "v2"
CHANGELOG = (
    "Ajout d'une longueur minimale approximative (600 mots) et d'un plan "
    "impose (introduction, developpement en sous-parties, conclusion), "
    "suite a un retour utilisateur signalant un article trop court et sans "
    "structure identifiable avec v1."
)


def upgrade() -> None:
    connection = op.get_bind()
    content = (PROMPTS_ROOT / COMPONENT / f"{VERSION_LABEL}.md").read_text(
        encoding="utf-8"
    )
    connection.execute(
        sa.text(
            "INSERT INTO prompt_versions "
            "(id, component, version_label, content, changelog, is_active) "
            "VALUES (:id, :component, :version_label, :content, :changelog, false)"
        ),
        {
            "id": uuid.uuid4(),
            "component": COMPONENT,
            "version_label": VERSION_LABEL,
            "content": content,
            "changelog": CHANGELOG,
        },
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "DELETE FROM prompt_versions "
            "WHERE component = :component AND version_label = :version_label"
        ),
        {"component": COMPONENT, "version_label": VERSION_LABEL},
    )
