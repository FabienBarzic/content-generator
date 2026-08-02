"""Primitives cryptographiques de l'authentification.

Regle qui gouverne tout ce module : **aucune valeur secrete n'est persistee en
clair**. Les mots de passe sont haches (Argon2id), les refresh tokens et les
jetons a usage unique ne sont stockes que sous forme de hash — la valeur en
clair n'existe que le temps de son aller-retour avec le client
(`13-auth-multi-tenant.md#connexion`,
`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings

# Argon2id : recommande par `13-auth-multi-tenant.md#inscription-onboarding`.
# Parametres par defaut de la bibliotheque, qui suivent les recommandations
# courantes de l'OWASP — a revoir si le profil de charge change.
_password_hasher = PasswordHasher()

# Nombre d'octets d'entropie des jetons opaques (refresh, reset, state).
_TOKEN_BYTES = 32


def hash_password(password: str) -> str:
    """Hache un mot de passe avec Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verifie un mot de passe. Ne leve jamais : retourne un booleen.

    Les exceptions d'Argon2 sont converties en `False` pour que l'appelant ne
    puisse pas distinguer, par le type d'erreur, un hash malforme d'un mot de
    passe errone.
    """
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Indique si le hash a ete produit avec des parametres obsoletes."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def generate_token() -> str:
    """Genere un jeton opaque imprevisible (refresh, reset, `state` OAuth)."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def hash_token(token: str) -> str:
    """Hache un jeton opaque avant stockage.

    SHA-256 et non Argon2 : contrairement a un mot de passe, ce jeton porte
    deja 256 bits d'entropie, donc il n'est pas attaquable par dictionnaire —
    un hachage lent n'apporterait rien et couterait une verification lente a
    chaque requete de rafraichissement.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def tokens_match(token: str, token_hash: str) -> bool:
    """Compare un jeton a son hash, en temps constant."""
    return secrets.compare_digest(hash_token(token), token_hash)


def create_access_token(user_id: str) -> str:
    """Emet un access token JWT de courte duree.

    Le `sub` de ce jeton est la **seule** source du `user_id` cote backend :
    `13-auth-multi-tenant.md#isolation-multi-tenant` interdit de le lire depuis
    un parametre fourni par le client.
    """
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode et verifie un access token. Retourne `None` si invalide.

    Verifie explicitement le type de jeton : sans ce controle, un jeton emis
    pour un autre usage et signe avec la meme cle serait accepte comme un
    access token.
    """
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        return None

    if payload.get("type") != "access":
        return None
    return payload
