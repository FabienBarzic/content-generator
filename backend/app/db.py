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

from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

# Sans convention explicite, PostgreSQL nomme lui-meme les contraintes et les
# index : les noms deviennent imprevisibles, et un `downgrade` Alembic qui doit
# supprimer une contrainte par son nom casse. La convention les rend
# deterministes, donc les migrations reversibles.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base declarative commune a tous les modeles du schema."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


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
    """Dependance FastAPI fournissant une session par requete.

    La transaction est **committee** si la requete aboutit, annulee sinon.
    Sans ce commit, `Session.close()` annulerait silencieusement toute
    l'ecriture : le code passerait les tests et ne persisterait rien en
    production.

    Attention : les ecritures qui doivent survivre a une reponse d'erreur —
    compteur de tentatives echouees, entrees `audit_log` de rejet — ne peuvent
    pas s'appuyer sur ce commit, puisqu'une exception declenche le rollback.
    Elles committent explicitement avant de lever (cf. `services/auth.py` et
    `services/credentials.py`).
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
