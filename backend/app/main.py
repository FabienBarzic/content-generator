"""Point d'entree de l'API FastAPI.

Le schema OpenAPI genere ici est le **contrat de reference** consomme par le
frontend pour generer ses types TypeScript
(specs/components/17-pratiques-ingenierie.md#dry) : aucun type ne doit etre
retape manuellement cote frontend.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI

from app.errors import ERROR_RESPONSES, register_error_handlers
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
    metrics,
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
    # `responses=ERROR_RESPONSES` documente sur chaque routeur, plutot qu'une
    # seule fois au niveau de l'app : FastAPI ne propose pas de parametre
    # d'erreurs par defaut sur `FastAPI()` lui-meme, seulement sur un routeur
    # (`app/errors.py`, docstring de `ERROR_RESPONSES`).
    for router in (
        health.router,
        auth.router,
        credentials.router,
        account.router,
        me.router,
        editorial_topics.router,
        runs.router,
        articles.router,
        social_posts.router,
        corrections.router,
        metrics.router,
    ):
        app.include_router(router, responses=ERROR_RESPONSES)

    return app


app = create_app()
