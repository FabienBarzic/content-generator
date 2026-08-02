"""Endpoints de profil (`11-backend-api.md#onboarding-profil-utilisateur`).

Toutes les routes resolvent l'utilisateur via `get_current_user` : aucune ne
prend d'identifiant en parametre, il n'y a donc pas de ressource d'un autre
tenant a atteindre ici.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.errors import ApiError
from app.models import CredentialReference, UserLLMConfig
from app.schemas.profile import (
    DefaultProviderUpdate,
    ProfileResponse,
    ThemeUpdate,
)
from app.services import auth

router = APIRouter(prefix="/me", tags=["profil"])

SessionDep = Annotated[Session, Depends(get_session)]


def _profile(session: Session, user: CurrentUser) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        email=user.email,
        theme_label=user.theme_label,
        theme_scope=user.theme_scope,
        default_llm_provider=user.default_llm_provider,
        onboarding_complete=auth.is_onboarding_complete(session, user),
    )


@router.get("")
def read_profile(session: SessionDep, current_user: CurrentUser) -> ProfileResponse:
    return _profile(session, current_user)


@router.patch("/theme")
def update_theme(
    payload: ThemeUpdate, session: SessionDep, current_user: CurrentUser
) -> ProfileResponse:
    current_user.theme_label = payload.theme_label.strip()
    session.flush()
    return _profile(session, current_user)


@router.patch("/default-llm-provider")
def update_default_provider(
    payload: DefaultProviderUpdate, session: SessionDep, current_user: CurrentUser
) -> ProfileResponse:
    """Change le fournisseur par defaut, s'il est reellement utilisable."""
    configured = session.scalar(
        select(UserLLMConfig.id)
        .join(
            CredentialReference,
            CredentialReference.id == UserLLMConfig.credential_reference_id,
        )
        .where(
            UserLLMConfig.user_id == current_user.id,
            UserLLMConfig.provider == payload.provider,
            UserLLMConfig.is_active.is_(True),
            CredentialReference.status == "valid",
        )
        .limit(1)
    )
    if configured is None:
        # 409 et non 400 : la requete est bien formee, c'est l'etat du compte
        # qui interdit l'action — cf. `11-backend-api.md`, section
        # #gestion-des-erreurs-et-conflits-d-etat.
        raise ApiError(
            status_code=409,
            error_code="provider_not_configured",
            message=(
                "Ce fournisseur n'a pas de configuration active avec un "
                "credential valide."
            ),
        )

    current_user.default_llm_provider = payload.provider
    session.flush()
    return _profile(session, current_user)
