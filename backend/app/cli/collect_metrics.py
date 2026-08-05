"""Job de collecte de metriques
(`10-orchestration-jobs.md#job-de-collecte-de-metriques-cycle-separe`).

Cycle cron distinct du run hebdomadaire de generation — voir
`app/services/metrics_job.py` pour le detail. Ne prend aucun parametre : agit
sur toutes les publications dues, tous utilisateurs confondus.

Usage :
    uv run python -m app.cli.collect_metrics
"""

from __future__ import annotations

from app.db import SessionLocal
from app.services.metrics_doubles import get_engagement_metrics_client
from app.services.metrics_job import run_metrics_collection_job
from app.services.providers import get_oauth_client
from app.services.secrets import get_secret_store


def main(argv: list[str] | None = None) -> int:
    session = SessionLocal()
    try:
        collected = run_metrics_collection_job(
            session,
            client=get_engagement_metrics_client(),
            secret_store=get_secret_store(),
            oauth_client=get_oauth_client(),
        )
    finally:
        session.close()

    print(f"{len(collected)} releve(s) de metriques collecte(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
