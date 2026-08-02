"""Endpoint de suppression de compte (RGPD).

`13-auth-multi-tenant.md#deconnexion-revocation` exige qu'un mecanisme de
suppression existe des la v1, meme simple.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import (
    ACCESS_TOKEN_COOKIE,
    REFRESH_TOKEN_COOKIE,
    CurrentUser,
)
from app.schemas.auth import AccountDeletionRequest
from app.services import account
from app.services.providers import OAuthClient, get_oauth_client
from app.services.secrets import SecretStore, get_secret_store

router = APIRouter(prefix="/me", tags=["account"])


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    payload: AccountDeletionRequest,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    current_user: CurrentUser,
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
    oauth_client: Annotated[OAuthClient, Depends(get_oauth_client)],
) -> None:
    """Supprime le compte courant et purge ses donnees.

    Exige le mot de passe courant : l'action est irreversible et revoque les
    acces aux comptes sociaux, elle ne doit pas dependre du seul cookie de
    session.
    """
    account.delete_account(
        session,
        current_user,
        password=payload.password,
        secret_store=secret_store,
        oauth_client=oauth_client,
    )
    response.delete_cookie(ACCESS_TOKEN_COOKIE)
    response.delete_cookie(REFRESH_TOKEN_COOKIE)
