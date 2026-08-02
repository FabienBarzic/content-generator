"""Dependances FastAPI transverses.

Ce module porte `get_current_user`, **point d'application unique** de
l'isolation multi-tenant (`13-auth-multi-tenant.md#isolation-multi-tenant`).
Toute la garantie d'isolation du systeme repose sur le fait que le `user_id`
n'est jamais lu ailleurs que dans le claim `sub` d'un JWT verifie — ni dans le
corps de la requete, ni dans la query string, ni dans un header non signe.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db import get_session
from app.errors import ApiError
from app.models import User

# Noms des cookies de session. Le frontend ne les lit jamais (ils sont
# `httpOnly`) : ils ne transitent qu'entre le navigateur et le backend.
ACCESS_TOKEN_COOKIE = "access_token"
REFRESH_TOKEN_COOKIE = "refresh_token"


def _unauthorized() -> ApiError:
    """Erreur d'authentification uniforme.

    Volontairement identique quel que soit le motif (cookie absent, jeton
    expire, signature invalide, utilisateur supprime) : distinguer les cas
    renseignerait un attaquant sur l'etat du systeme.
    """
    return ApiError(
        status_code=401,
        error_code="unauthorized",
        message="Authentification requise.",
    )


def get_current_user(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> User:
    """Resout l'utilisateur courant depuis le seul access token verifie.

    Aucun parametre de la requete autre que le cookie signe n'est consulte.
    """
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if not token:
        raise _unauthorized()

    payload = decode_access_token(token)
    if payload is None:
        raise _unauthorized()

    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise _unauthorized()

    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        raise _unauthorized() from None

    user = session.get(User, user_id)
    if user is None:
        # Le compte a ete supprime alors qu'un access token encore valide
        # circulait : traite comme non authentifie, pas comme une erreur.
        raise _unauthorized()

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
