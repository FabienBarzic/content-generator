"""Rate limiting applique a l'ensemble de l'API.

`11-backend-api.md#principes` etend la limitation a **tous** les endpoints, pas
seulement `/auth/*` — le verrouillage de connexion de
`13-auth-multi-tenant.md#securite-complementaire` ne protege que le login,
alors que les autres routes restent exploitables (remplissage de
`one_time_tokens`, appels de validation de cle vers un fournisseur,
bombardement d'emails de reinitialisation).

Implemente en **dependance** et non en middleware Starlette : une dependance
recoit la session de la requete via `Depends`, alors qu'un middleware devrait
ouvrir la sienne, hors du cycle transactionnel de la requete.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import decode_access_token
from app.db import get_session
from app.dependencies import ACCESS_TOKEN_COOKIE
from app.errors import ApiError
from app.services import rate_limit

# Routes exemptees. `/health` est sonde par la supervision a intervalle
# regulier : la compter reviendrait a declencher la limite sur du trafic
# legitime, et elle ne lit aucune donnee applicative.
EXEMPT_PATHS = frozenset({"/health", "/openapi.json", "/docs", "/redoc"})


def _identify(request: Request) -> str:
    """Cle de comptage : l'utilisateur si connu, sinon l'adresse source.

    Le jeton est decode **sans lever** : cette dependance s'applique aussi aux
    routes non authentifiees, ou l'absence de jeton est normale.
    """
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if token:
        payload = decode_access_token(token)
        subject = payload.get("sub") if payload else None
        if isinstance(subject, str):
            try:
                return f"user:{uuid.UUID(subject)}"
            except ValueError:
                pass

    # Derriere le load balancer Scaleway, `request.client.host` sera l'adresse
    # du proxy tant que `ProxyHeadersMiddleware` n'est pas configure au jalon de
    # deploiement : la limitation par IP y sera donc trop agregee.
    client = request.client.host if request.client else "unknown"
    return f"ip:{client}"


def enforce_rate_limit(
    request: Request, session: Annotated[Session, Depends(get_session)]
) -> None:
    """Compte la requete et refuse au-dela du seuil."""
    if request.url.path in EXEMPT_PATHS:
        return

    settings = get_settings()
    count = rate_limit.increment(
        session,
        _identify(request),
        window_seconds=settings.rate_limit_window_seconds,
    )

    # Commit **inconditionnel**, y compris quand la limite n'est pas atteinte.
    # Une requete qui echoue ensuite (401, 404, 409...) declencherait sinon le
    # rollback de `get_session`, effacant son propre comptage : seules les
    # requetes reussies seraient comptees, et un attaquant martelant des routes
    # protegees sans jeton ne serait jamais limite.
    #
    # Sans danger a ce point du cycle : cette dependance est declaree au niveau
    # de l'application, donc executee avant tout code applicatif — il n'y a
    # aucune autre ecriture en attente a committer avec elle.
    session.commit()

    if count > settings.rate_limit_max_requests:
        raise ApiError(
            status_code=429,
            error_code="rate_limited",
            message="Trop de requetes. Reessayez dans un instant.",
        )
