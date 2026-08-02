"""Point d'entree de l'API FastAPI.

Le schema OpenAPI genere ici est le **contrat de reference** consomme par le
frontend pour generer ses types TypeScript
(specs/components/17-pratiques-ingenierie.md#dry) : aucun type ne doit etre
retape manuellement cote frontend.
"""

from __future__ import annotations

from fastapi import FastAPI

from app.errors import register_error_handlers
from app.routers import account, auth, credentials, health


def create_app() -> FastAPI:
    """Construit l'application.

    Fabrique plutot qu'instance globale, pour que les tests puissent monter
    une application isolee avec leurs propres dependances.
    """
    app = FastAPI(
        title="Generateur de contenu marketing IA",
        version="0.1.0",
    )

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(credentials.router)
    app.include_router(account.router)

    return app


app = create_app()
