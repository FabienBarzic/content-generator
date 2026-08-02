"""Endpoints `/auth/*` (`11-backend-api.md#auth-mecanisme-defini-dans-13-auth-multi`).

Les jetons de session transitent exclusivement par des cookies `httpOnly`,
`Secure`, `SameSite=Strict` : ils ne sont jamais renvoyes dans le corps d'une
reponse, donc jamais accessibles au JavaScript du frontend
(`13-auth-multi-tenant.md#connexion`, `12-frontend-web.md#principes`).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.dependencies import (
    ACCESS_TOKEN_COOKIE,
    REFRESH_TOKEN_COOKIE,
    CurrentUser,
)
from app.schemas.auth import (
    LoginRequest,
    MessageResponse,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterRequest,
    UserResponse,
)
from app.services import auth
from app.services.email import EmailSender, get_email_sender

router = APIRouter(prefix="/auth", tags=["auth"])

SessionDep = Annotated[Session, Depends(get_session)]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]


def _set_session_cookies(response: Response, tokens: auth.SessionTokens) -> None:
    settings = get_settings()
    secure = settings.cookies_require_https

    response.set_cookie(
        ACCESS_TOKEN_COOKIE,
        tokens.access_token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.access_token_ttl_minutes * 60,
    )
    response.set_cookie(
        REFRESH_TOKEN_COOKIE,
        tokens.refresh_token,
        httponly=True,
        secure=secure,
        samesite="strict",
        max_age=settings.refresh_token_ttl_days * 24 * 3600,
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_TOKEN_COOKIE)
    response.delete_cookie(REFRESH_TOKEN_COOKIE)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, session: SessionDep) -> UserResponse:
    user = auth.register(session, email=payload.email, password=payload.password)
    return UserResponse(
        id=user.id,
        email=user.email,
        theme_label=user.theme_label,
        onboarding_complete=auth.is_onboarding_complete(session, user),
    )


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
) -> MessageResponse:
    tokens = auth.login(
        session,
        email=payload.email,
        password=payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_session_cookies(response, tokens)
    return MessageResponse(message="Connecte.")


@router.post("/refresh")
def refresh(
    request: Request, response: Response, session: SessionDep
) -> MessageResponse:
    tokens = auth.refresh(
        session,
        refresh_token=request.cookies.get(REFRESH_TOKEN_COOKIE),
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_session_cookies(response, tokens)
    return MessageResponse(message="Session renouvelee.")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    session: SessionDep,
    current_user: CurrentUser,
) -> None:
    auth.logout(
        session,
        current_user,
        refresh_token=request.cookies.get(REFRESH_TOKEN_COOKIE),
    )
    _clear_session_cookies(response)


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    session: SessionDep,
    email_sender: EmailSenderDep,
) -> MessageResponse:
    """Repond toujours 202, que le compte existe ou non."""
    auth.request_password_reset(
        session,
        email=payload.email,
        email_sender=email_sender,
        ip_address=request.client.host if request.client else None,
    )
    return MessageResponse(
        message="Si un compte existe pour cet email, un lien a ete envoye."
    )


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_password_reset(
    payload: PasswordResetConfirm, response: Response, session: SessionDep
) -> None:
    auth.confirm_password_reset(
        session, token=payload.token, new_password=payload.password
    )
    _clear_session_cookies(response)
