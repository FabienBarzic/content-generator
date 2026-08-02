"""Schemas des endpoints `/credentials/*`.

Aucun de ces schemas n'expose la valeur d'un secret :
`14-configuration-secrets.md`, section #interfaces-avec-les-autres-composants,
precise que le frontend n'affiche jamais que le statut d'un credential.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import LLMProvider


class LLMCredentialRequest(BaseModel):
    provider: LLMProvider
    api_key: str
    model_name: str


class CredentialResponse(BaseModel):
    """Vue publique d'un credential : purpose et statut, jamais la valeur."""

    id: uuid.UUID
    purpose: str
    status: str
    created_at: datetime


class OAuthStartResponse(BaseModel):
    authorization_url: str
