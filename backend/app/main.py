"""Point d'entree de l'API FastAPI.

Le schema OpenAPI genere ici est le **contrat de reference** consomme par le
frontend pour generer ses types TypeScript
(specs/components/17-pratiques-ingenierie.md#dry) : aucun type ne doit etre
retape manuellement cote frontend.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI

from app.errors import register_error_handlers
from app.middleware import enforce_rate_limit
from app.routers import (
    account,
    articles,
    auth,
    corrections,
    credentials,
    editorial_topics,
    health,
    me,
    placeholders,
    runs,
    social_posts,
)


def create_app() -> FastAPI:
    """Construit l'application.

    Fabrique plutot qu'instance globale, pour que les tests puissent monter
    une application isolee avec leurs propres dependances.
    """
    app = FastAPI(
        title="Generateur de contenu marketing IA",
        version="0.1.0",
        # Le rate limiting est declare au niveau de l'application, pas route par
        # route : `11-backend-api.md#principes` l'exige sur l'ensemble des
        # endpoints, et une declaration par route finirait tot ou tard par en
        # oublier une.
        dependencies=[Depends(enforce_rate_limit)],
    )

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(credentials.router)
    app.include_router(account.router)
    app.include_router(me.router)
    app.include_router(editorial_topics.router)
    app.include_router(runs.router)
    app.include_router(articles.router)
    app.include_router(social_posts.router)
    app.include_router(corrections.router)
    app.include_router(placeholders.router)

    return app


app = create_app()
