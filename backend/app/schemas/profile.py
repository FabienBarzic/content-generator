"""Schemas du profil utilisateur (`11-backend-api.md#onboarding-profil-utilisateur`)."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field

from app.models import LLMProvider


class ProfileResponse(BaseModel):
    """Profil courant.

    `theme_scope` est expose en lecture seule : il est fixe a `tech_numerique`
    en v1 et n'est modifiable par aucun endpoint
    (`index.md#objectif-du-systeme`).
    """

    id: uuid.UUID
    email: EmailStr
    theme_label: str
    theme_scope: str
    default_llm_provider: LLMProvider
    onboarding_complete: bool


class ThemeUpdate(BaseModel):
    """Definition de la thematique, etape 1 de l'onboarding.

    Seul `theme_label` est modifiable : `theme_scope` reste impose par la
    restriction v1 et n'est volontairement pas accepte ici.
    """

    theme_label: str = Field(min_length=1, max_length=500)


class DefaultProviderUpdate(BaseModel):
    """Choix du fournisseur LLM par defaut.

    Doit referencer un `user_llm_configs` **existant et actif** : sans cela un
    run partirait sur un fournisseur sans credential, et echouerait une semaine
    plus tard (`03-generation-article.md#gestion-multi-fournisseur`).
    """

    provider: LLMProvider
