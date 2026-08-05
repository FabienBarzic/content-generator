"""Endpoints declares mais pas encore implementes.

Ces routes existent pour que le **schema OpenAPI soit complet et stable des ce
jalon**. Le frontend genere ses types TypeScript depuis ce schema
(`17-pratiques-ingenierie.md#dry`) : declarer les routes maintenant evite que
chaque jalon suivant ne casse le contrat cote frontend.

Elles repondent 501, avec le format d'erreur homogene habituel. Chacune porte
le composant qui l'implementera, pour qu'un 501 rencontre en developpement
indique immediatement ou aller.

**A retirer au fur et a mesure** : laisser un 501 apres l'implementation de son
composant serait pire que ne rien declarer. Les routes `/articles/*` et
`/social-posts/*` (generation-article, declinaison-sociale, revue-humaine,
publication-api) sont parties au jalon 7 : `app/routers/articles.py` et
`app/routers/social_posts.py`.

Note de conception : l'authentification est declaree **au niveau du routeur**
et non par un parametre `current_user` dans chaque signature. Une version
precedente s'appuyait sur un parametre par ailleurs inutilise — qu'une simple
passe de lint sur les arguments morts aurait supprime, retirant
silencieusement l'authentification de treize routes sans qu'aucun test
n'echoue.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.dependencies import get_current_user
from app.errors import ApiError

router = APIRouter(tags=["a venir"], dependencies=[Depends(get_current_user)])


def _not_implemented(component: str) -> ApiError:
    return ApiError(
        status_code=501,
        error_code="not_implemented",
        message=f"Disponible avec le composant {component}.",
    )


@router.get("/social-posts/{social_post_id}/metrics")
def read_social_post_metrics(social_post_id: uuid.UUID) -> None:
    raise _not_implemented("mesure-performance")


@router.get("/metrics/summary")
def read_metrics_summary() -> None:
    raise _not_implemented("mesure-performance")


@router.get("/llm-usage/summary")
def read_llm_usage_summary() -> None:
    raise _not_implemented("mesure-performance")
