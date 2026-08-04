"""Seed des versions v1 de prompt (article_generation, social_repurposing).

`03-generation-article.md#creation-de-la-premiere-version-v1` : la premiere
version de chaque composant est inseree par une migration de seed executee au
premier deploiement, `is_active = true`.

`03-generation-article.md#source-de-verite-fichiers-versionnes-dans-le` :
le fichier versionne dans le depot (`prompts/{component}/v1.md`) est la
source de verite ; la ligne `prompt_versions` en est une **copie
synchronisee au moment du deploiement**, pas la source elle-meme. Cette
migration lit donc le fichier depuis le disque plutot que d'en dupliquer le
contenu en dur ici — deux endroits qui pourraient diverger silencieusement,
ce que `17-pratiques-ingenierie.md#dry` proscrit.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# alembic/versions/0006_....py -> alembic/versions -> alembic -> backend
BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_ROOT = BACKEND_ROOT / "prompts"

# Composant -> repertoire de prompt. Valeurs techniques de
# `09-stockage.md#enums-centralises` (table de correspondance fichier/valeur).
COMPONENTS = ["article_generation", "social_repurposing"]

VERSION_LABEL = "v1"
# Pas de changement a justifier pour une premiere version : le changelog
# explicite (#creation-d-une-nouvelle-version) s'applique a partir de v2.
CHANGELOG_V1 = "Version initiale."


def upgrade() -> None:
    connection = op.get_bind()
    for component in COMPONENTS:
        content = (PROMPTS_ROOT / component / f"{VERSION_LABEL}.md").read_text(
            encoding="utf-8"
        )
        connection.execute(
            sa.text(
                "INSERT INTO prompt_versions "
                "(id, component, version_label, content, changelog, is_active) "
                "VALUES (:id, :component, :version_label, :content, :changelog, true)"
            ),
            {
                "id": uuid.uuid4(),
                "component": component,
                "version_label": VERSION_LABEL,
                "content": content,
                "changelog": CHANGELOG_V1,
            },
        )


def downgrade() -> None:
    # Parametre plutot qu'interpole, meme si `COMPONENTS`/`VERSION_LABEL` sont
    # des constantes de module non exploitables ici — hygiene signalee par
    # l'audit de securite du jalon 5, coherente avec `upgrade()` ci-dessus.
    connection = op.get_bind()
    for component in COMPONENTS:
        connection.execute(
            sa.text(
                "DELETE FROM prompt_versions "
                "WHERE component = :component AND version_label = :version_label"
            ),
            {"component": component, "version_label": VERSION_LABEL},
        )
