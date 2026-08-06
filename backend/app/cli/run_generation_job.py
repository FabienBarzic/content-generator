"""Job d'orchestration du run hebdomadaire, etapes 1 a 4
(`10-orchestration-jobs.md`).

C'est **le job** que Scaleway Serverless Jobs execute pour le declenchement
manuel et le cron hebdomadaire — parametre par `user_id` uniquement
(`#principes` : « un job = un run = un utilisateur »). Ne touche jamais un
run `waiting_review` (`app/services/orchestration.py:run_weekly_job`) : la
reprise apres revue passe par `app/cli/resume_run.py`, jamais par ce script.

L'enumeration des utilisateurs a traiter chaque semaine et le calendrier du
cron relevent de `15-deploiement.md` (configuration Scaleway), pas de ce
script : une execution == un utilisateur == un appel de cette commande.

Usage :
    uv run python -m app.cli.run_generation_job <user_id>
"""

from __future__ import annotations

import argparse
import sys
import uuid
from functools import partial

from app.config import get_settings
from app.db import SessionLocal
from app.models import RunStatus, User
from app.services import orchestration
from app.services.llm_provider import resolve_llm_provider
from app.services.search_tavily import TavilyWebSearchClient
from app.services.secrets import get_secret_store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=uuid.UUID)
    args = parser.parse_args(argv)

    session = SessionLocal()
    try:
        user = session.get(User, args.user_id)
        if user is None:
            print(f"Erreur : utilisateur {args.user_id} introuvable.", file=sys.stderr)
            return 1

        settings = get_settings()
        secret_store = get_secret_store()
        run = orchestration.run_weekly_job(
            session,
            user,
            search_client=TavilyWebSearchClient(api_key=settings.web_search_api_key),
            resolve_provider=partial(resolve_llm_provider, secret_store=secret_store),
        )
    finally:
        session.close()

    print(f"Run {run.id} : statut = {run.status.value}, etape = {run.current_step}")
    if run.status is RunStatus.FAILED:
        print(f"Erreur : {run.error_message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
