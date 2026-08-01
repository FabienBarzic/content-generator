"""Connexion a PostgreSQL et session SQLAlchemy.

Le schema complet arrive au jalon 1 (specs/components/09-stockage.md) ; ce
module ne porte que la mecanique de connexion, partagee par l'API et par les
jobs d'orchestration.

Choix : session synchrone. Les endpoints FastAPI sont declares avec `def`
(et non `async def`), donc executes dans un threadpool — le boucle
d'evenements n'est jamais bloquee, et Alembic comme les tests restent
synchrones et simples.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative commune a tous les modeles du schema."""


def create_db_engine(database_url: str | None = None) -> Engine:
    """Cree un engine SQLAlchemy.

    `database_url` permet aux tests de cibler une base ephemere sans toucher
    aux parametres du process.
    """
    url = database_url or get_settings().database_url
    return create_engine(url, pool_pre_ping=True, future=True)


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """Dependance FastAPI fournissant une session par requete."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
