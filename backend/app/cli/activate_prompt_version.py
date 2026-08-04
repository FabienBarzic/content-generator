"""Commande interne d'activation d'une version de prompt.

`03-generation-article.md#creation-d-une-nouvelle-version` : la nouvelle
version est inseree `is_active = false` par une migration Alembic (rollout
prudent) ; cette commande l'active ensuite, dans une transaction qui
desactive l'ancienne version du meme composant. Pas un endpoint HTTP public —
`prompt_versions` est geree par l'equipe produit, sans role `admin` expose en
v1.

Usage :
    uv run python -m app.cli.activate_prompt_version <component> <version_label>

Exemple :
    uv run python -m app.cli.activate_prompt_version article_generation v2
"""

from __future__ import annotations

import argparse
import sys

from app.db import SessionLocal
from app.services.prompts import PromptVersionNotFoundError, activate_prompt_version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", help="ex. article_generation, social_repurposing")
    parser.add_argument("version_label", help="ex. v2")
    args = parser.parse_args(argv)

    session = SessionLocal()
    try:
        activate_prompt_version(
            session, component=args.component, version_label=args.version_label
        )
        session.commit()
    except PromptVersionNotFoundError as exc:
        session.rollback()
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()

    print(f"Version '{args.version_label}' activee pour '{args.component}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
