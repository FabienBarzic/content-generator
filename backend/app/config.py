"""Configuration applicative, lue exclusivement depuis l'environnement.

Aucune valeur de secret n'est stockee ici ni en base applicative : en
production les secrets viennent de Scaleway Secret Manager
(specs/components/14-configuration-secrets.md), en local du fichier `.env`
place a la racine du depot et exclu du versionnement.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# app/config.py -> app -> backend -> racine du depot
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Parametres d'execution du backend."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        # `.env` porte aussi les cles consommees par les jalons ulterieurs
        # (LLM, OAuth, recherche web) : les ignorer plutot que d'echouer.
        extra="ignore",
    )

    app_env: str = "local"
    database_url: str

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        """Force le driver psycopg3 attendu par SQLAlchemy.

        `.env.example` documente une URL PostgreSQL standard
        (`postgresql://...`), directement utilisable par `psql` ou un client
        tiers. SQLAlchemy, lui, resoudrait ce prefixe vers psycopg2 qui n'est
        pas une dependance du projet.
        """
        prefix = "postgresql://"
        if value.startswith(prefix):
            return f"postgresql+psycopg://{value[len(prefix) :]}"
        return value


@lru_cache
def get_settings() -> Settings:
    """Retourne les parametres, instancies une seule fois par process."""
    return Settings()
