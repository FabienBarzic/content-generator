"""Index unique : au plus une publication par post social.

`06-publication-api.md#gestion-des-erreurs-et-retry` : une tentative retentee
apres echec transitoire doit reutiliser le meme enregistrement `publications`,
jamais en creer un second — et `#principes` interdit qu'une tentative deja
`published` soit rejouee. Porte au niveau du schema plutot que verifie
uniquement en application, meme raisonnement que `uq_runs_one_active_per_user`
(migration `0004`) : un `SELECT` puis `INSERT` laisserait passer deux requetes
concurrentes de declenchement de publication.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_publications_social_post_id", "publications", ["social_post_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_publications_social_post_id", "publications", type_="unique")
