"""Index unique partiel : un seul run actif par utilisateur.

Constat I-1 de l'audit du jalon 3 : la garde « un seul run actif » et le quota
de declenchements manuels etaient tous deux des `SELECT` suivis d'un `INSERT`,
sans verrou. En rafale, plusieurs requetes lisaient le meme etat, passaient les
deux gardes, et creaient chacune un run — autant de pipelines LLM factures. Le
quota etant l'unique mitigation applicative du risque « abus de cout via
declenchement manuel » de la synthese securite, le contourner revenait a ne pas
l'avoir.

L'index ferme aussi, par construction, la course sur le quota : un utilisateur
ne pouvant avoir qu'un run en vol, ses declenchements sont necessairement
sequentiels, et le comptage sur la fenetre glissante ne peut plus etre lu par
deux requetes simultanees.

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_STATUSES = "('pending', 'running', 'waiting_review')"


def upgrade() -> None:
    # Un jeu de donnees existant pourrait deja porter plusieurs runs actifs
    # pour un meme utilisateur : ne garder que le plus recent, les autres etant
    # de toute facon inexploitables (l'orchestration n'en traite qu'un).
    closed = "Run concurrent invalide, clos a la migration 0004"
    op.execute(
        f"""
        UPDATE runs SET status = 'failed', error_message = '{closed}'
        WHERE status IN {ACTIVE_STATUSES}
          AND id NOT IN (
            SELECT DISTINCT ON (user_id) id
            FROM runs
            WHERE status IN {ACTIVE_STATUSES}
            ORDER BY user_id, started_at DESC NULLS LAST, id
          )
        """
    )
    op.execute(
        f"CREATE UNIQUE INDEX uq_runs_one_active_per_user "
        f"ON runs (user_id) WHERE status IN {ACTIVE_STATUSES}"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_runs_one_active_per_user")
