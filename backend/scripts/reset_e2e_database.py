"""Recree la base PostgreSQL dediee aux tests E2E Playwright.

Meme demarche que `tests/conftest.py:test_database_url` (base ephemere,
migrations Alembic completes), mais hors du harnais pytest : Playwright pilote
un vrai process `uvicorn`, pas le `TestClient` in-process de pytest, donc rien
de ce fixture pytest n'est reutilisable tel quel. Chaine dans la meme commande
shell que `uvicorn` (`frontend/playwright.config.ts`, section `webServer`),
avant chaque execution de la suite E2E.

`DATABASE_URL` doit deja cibler la base `*_e2e` au moment de l'appel (fixe par
le `env` du `webServer` Playwright) — jamais la base de developpement.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import get_settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]

# Un identifiant SQL ne peut pas etre parametre (`?`/`:name`) — seul un motif
# ferme avant interpolation dans le DDL protege contre une chaine qui sort de
# l'identifiant (ex. un guillemet double dans `DATABASE_URL`), qu'un simple
# `.endswith("_e2e")` laisserait passer.
_SAFE_DATABASE_NAME = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*_e2e$")


def main() -> int:
    settings = get_settings()
    if not settings.allows_test_doubles:
        print(
            f"Refuse de reinitialiser une base en environnement "
            f"'{settings.app_env}' : ce script est reserve au developpement "
            "et aux tests.",
            file=sys.stderr,
        )
        return 1

    url = make_url(settings.database_url)
    if not url.database or not _SAFE_DATABASE_NAME.match(url.database):
        print(
            "DATABASE_URL doit cibler une base dont le nom ne contient que "
            "lettres/chiffres/underscores et se termine par '_e2e' "
            f"(actuellement '{url.database}') — garde-fou contre une "
            "reinitialisation accidentelle de la base de developpement.",
            file=sys.stderr,
        )
        return 1

    admin_engine = create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin_engine.connect() as connection:
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)')
        )
        connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin_engine.dispose()

    alembic_config = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_config.set_main_option(
        "sqlalchemy.url", url.render_as_string(hide_password=False)
    )
    command.upgrade(alembic_config, "head")

    print(f"Base '{url.database}' reinitialisee et migree.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
