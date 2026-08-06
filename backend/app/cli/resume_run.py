"""Reprise manuelle de l'etape 6 (publication) pour un run precis
(`10-orchestration-jobs.md#reprise-apres-revue-humaine`).

Point de secours operateur : `POST /articles/{id}/review` et
`POST /social-posts/{id}/review` declenchent normalement cette reprise
automatiquement des que `orchestration.is_run_fully_reviewed` devient vrai
(`app/services/dispatcher.py:SynchronousJobDispatcher.resume`), mais
n'ecrasent pas l'echec de la revue si cette reprise echoue elle-meme (panne
de plateforme, dispatcher indisponible) — le run reste alors bloque en
`waiting_review` sans qu'aucun mecanisme automatique ne le retente (limite
documentee du jalon 9, cf. `specs/coherence-log.md`). Cette commande permet
de relancer cette reprise a la main une fois la cause corrigee.

Usage :
    uv run python -m app.cli.resume_run <user_id> <run_id>
"""

from __future__ import annotations

import argparse
import sys
import uuid

from app.db import SessionLocal
from app.models import Run, RunStatus, User
from app.services import orchestration
from app.services.providers import get_oauth_client
from app.services.publication_doubles import get_social_publisher_client
from app.services.secrets import get_secret_store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=uuid.UUID)
    parser.add_argument("run_id", type=uuid.UUID)
    args = parser.parse_args(argv)

    session = SessionLocal()
    try:
        user = session.get(User, args.user_id)
        run = session.get(Run, args.run_id)
        if user is None or run is None:
            print("Erreur : utilisateur ou run introuvable.", file=sys.stderr)
            return 1

        result = orchestration.resume_after_review(
            session,
            user,
            run,
            publisher=get_social_publisher_client(),
            secret_store=get_secret_store(),
            oauth_client=get_oauth_client(),
        )
    finally:
        session.close()

    print(f"Run {result.id} : statut = {result.status.value}")
    if result.status is not RunStatus.COMPLETED:
        print(
            f"Le run n'est pas termine (statut actuel : {result.status.value}).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
