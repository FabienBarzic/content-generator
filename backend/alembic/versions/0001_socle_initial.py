"""Socle initial : aucune table.

Cette migration est volontairement vide. Elle valide de bout en bout la chaine
`alembic upgrade head` / `alembic downgrade base` (et son execution en CI sur
une base ephemere) avant que le schema reel n'existe.

Le schema complet de `specs/components/09-stockage.md` arrive au jalon 1, dans
une migration dediee qui aura celle-ci pour parent.

Revision ID: 0001
Revises:
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
