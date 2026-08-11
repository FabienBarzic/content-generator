"""Endpoints `/credentials/*`.

Definis par `11-backend-api.md`, section
#credentials-delegue-la-logique-a-14-configuration. Toutes ces routes sont
protegees sauf le callback OAuth : le `user_id` vient de `get_current_user`,
jamais d'un parametre de la requete.
"""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.dependencies import CurrentUser
from app.models import CredentialReference, SocialPlatform
from app.schemas.credentials import (
    CredentialResponse,
    LLMCredentialRequest,
    OAuthStartResponse,
)
from app.services import credentials
from app.services.providers import (
    LLMKeyValidator,
    OAuthClient,
    get_llm_key_validator,
    get_oauth_client,
)
from app.services.secrets import SecretStore, get_secret_store

router = APIRouter(prefix="/credentials", tags=["credentials"])

SessionDep = Annotated[Session, Depends(get_session)]
SecretStoreDep = Annotated[SecretStore, Depends(get_secret_store)]
OAuthClientDep = Annotated[OAuthClient, Depends(get_oauth_client)]
ValidatorDep = Annotated[LLMKeyValidator, Depends(get_llm_key_validator)]


def _to_response(reference: CredentialReference) -> CredentialResponse:
    return CredentialResponse(
        id=reference.id,
        purpose=reference.purpose,
        status=reference.status,
        created_at=reference.created_at,
    )


def _oauth_redirect_uri(request: Request, platform: SocialPlatform) -> str:
    return str(request.url_for("oauth_callback", platform=platform.value))


@router.get("")
def list_credentials(
    session: SessionDep, current_user: CurrentUser
) -> list[CredentialResponse]:
    return [
        _to_response(reference)
        for reference in credentials.list_credentials(session, current_user)
    ]


@router.post("/llm", status_code=status.HTTP_201_CREATED)
def create_llm_credential(
    payload: LLMCredentialRequest,
    session: SessionDep,
    current_user: CurrentUser,
    secret_store: SecretStoreDep,
    validator: ValidatorDep,
) -> CredentialResponse:
    reference = credentials.store_llm_key(
        session,
        current_user,
        provider=payload.provider,
        api_key=payload.api_key,
        model_name=payload.model_name,
        secret_store=secret_store,
        validator=validator,
    )
    return _to_response(reference)


@router.post("/oauth/{platform}/start")
def start_oauth(
    platform: SocialPlatform,
    request: Request,
    session: SessionDep,
    current_user: CurrentUser,
    oauth_client: OAuthClientDep,
) -> OAuthStartResponse:
    url = credentials.start_oauth(
        session,
        current_user,
        platform=platform,
        redirect_uri=_oauth_redirect_uri(request, platform),
        oauth_client=oauth_client,
    )
    return OAuthStartResponse(authorization_url=url)


@router.get("/oauth/{platform}/callback", name="oauth_callback")
def oauth_callback(
    platform: SocialPlatform,
    code: str,
    state: str,
    request: Request,
    session: SessionDep,
    secret_store: SecretStoreDep,
    oauth_client: OAuthClientDep,
) -> RedirectResponse:
    """Callback OAuth.

    Volontairement **non protegee par `get_current_user`** : la plateforme
    redirige le navigateur sans garantie que le cookie de session accompagne la
    requete. C'est le `state` a usage unique qui authentifie ce callback et
    resout l'utilisateur — d'ou son caractere non negociable.

    Redirige vers l'ecran Parametres du frontend plutot que de renvoyer le
    `CredentialResponse` en JSON : ce endpoint n'est jamais appele par un
    `fetch` du frontend, seulement par une redirection de navigateur depuis la
    plateforme sociale (jalon 10 — aucun frontend n'existait pour recevoir ce
    JSON avant ce jalon, cf. `specs/coherence-log.md`). Un echec (`ApiError`)
    continue de traverser normalement vers le format d'erreur homogene
    (`app/errors.py`) : seul le chemin de succes change de forme.
    """
    credentials.complete_oauth(
        session,
        platform=platform,
        code=code,
        state=state,
        redirect_uri=_oauth_redirect_uri(request, platform),
        secret_store=secret_store,
        oauth_client=oauth_client,
    )
    query = urlencode({"oauth_connected": platform.value})
    settings = get_settings()
    return RedirectResponse(
        url=f"{settings.frontend_base_url}/settings?{query}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_credential(
    credential_id: uuid.UUID,
    session: SessionDep,
    current_user: CurrentUser,
    secret_store: SecretStoreDep,
    oauth_client: OAuthClientDep,
) -> None:
    credentials.revoke_credential(
        session,
        current_user,
        credential_id,
        secret_store=secret_store,
        oauth_client=oauth_client,
    )
