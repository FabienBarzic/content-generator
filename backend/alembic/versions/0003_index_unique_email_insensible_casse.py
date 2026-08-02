"""Index unique sur lower(email).

Constat I4 de l'audit de securite du jalon 2 : `users.email` etait unique de
maniere sensible a la casse, si bien que `Alice@example.com` et
`alice@example.com` pouvaient coexister comme deux comptes distincts pour la
meme boite — avec, en prime, un verrouillage brute-force (qui normalise) en
desaccord avec la recherche utilisateur (qui ne normalisait pas).

La normalisation est appliquee cote schemas Pydantic ; cet index la garantit
au niveau du schema, y compris pour une ecriture qui contournerait l'API.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Normalise l'existant avant de poser la contrainte : sans cela, une base
    # portant deja deux variantes de casse rejetterait la migration.
    op.execute("UPDATE users SET email = lower(email) WHERE email <> lower(email)")
    op.execute("CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email))")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_users_email_lower")
