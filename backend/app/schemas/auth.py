"""Schemas d'entree/sortie des endpoints `/auth/*`.

`11-backend-api.md#principes` impose des schemas Pydantic **distincts des
modeles SQLAlchemy** : aucun modele ORM n'est expose directement en reponse,
ce qui evite qu'un champ sensible ajoute plus tard au modele (comme
`password_hash`) ne fuite par inadvertance dans une reponse d'API.
"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator

# Longueur minimale volontairement modeste : la robustesse vient d'Argon2id et
# du verrouillage progressif, pas d'une politique de complexite qui pousse les
# utilisateurs vers des mots de passe memorisables mais previsibles.
MIN_PASSWORD_LENGTH = 12


class _NormalizedEmail(BaseModel):
    """Normalise l'email en minuscules.

    Sans cela, `Alice@example.com` et `alice@example.com` creent deux comptes
    distincts pour la meme boite : la contrainte d'unicite est contournable, et
    le verrouillage brute-force (qui normalise, lui) diverge de la recherche
    utilisateur. La normalisation applicative est doublee d'un index unique
    fonctionnel sur `lower(email)` cote schema.
    """

    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lowercase(cls, value: str) -> str:
        return value.lower()


class RegisterRequest(_NormalizedEmail):
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class LoginRequest(_NormalizedEmail):
    password: str


class PasswordResetRequest(_NormalizedEmail):
    pass


class PasswordResetConfirm(BaseModel):
    token: str
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)


class AccountDeletionRequest(BaseModel):
    """Ré-authentification exigée pour une action irréversible."""

    password: str


class UserResponse(BaseModel):
    """Representation publique d'un compte. Ne porte aucun secret."""

    id: uuid.UUID
    email: EmailStr
    theme_label: str
    onboarding_complete: bool


class MessageResponse(BaseModel):
    message: str
