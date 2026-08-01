"""Harnais de tests.

`specs/components/17-pratiques-ingenierie.md#donnees-de-test` impose une base
de donnees **ephemere par execution**, avec les migrations Alembic incluses
dans la verification : la base de test est donc creee, migree, puis detruite a
chaque `pytest`, plutot que reutilisee entre executions. Une migration qui ne
s'applique pas fait echouer la suite, pas seulement le deploiement.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_session
from app.main import create_app

BACKEND_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def test_database_url() -> Iterator[URL]:
    """Cree une base de test vierge, y applique les migrations, la detruit."""
    base_url = make_url(get_settings().database_url)
    test_db_name = f"{base_url.database}_test"
    test_url = base_url.set(database=test_db_name)

    admin_engine = create_engine(
        base_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with admin_engine.connect() as connection:
        # FORCE deconnecte les sessions residuelles d'une execution precedente
        # interrompue, sinon le DROP resterait bloque.
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{test_db_name}" WITH (FORCE)')
        )
        connection.execute(text(f'CREATE DATABASE "{test_db_name}"'))

    alembic_config = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_config.set_main_option(
        "sqlalchemy.url",
        test_url.render_as_string(hide_password=False),
    )
    command.upgrade(alembic_config, "head")

    yield test_url

    with admin_engine.connect() as connection:
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{test_db_name}" WITH (FORCE)')
        )
    admin_engine.dispose()


@pytest.fixture(scope="session")
def test_engine(test_database_url: URL) -> Iterator[Engine]:
    engine = create_engine(test_database_url, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(test_engine: Engine) -> Iterator[Session]:
    """Session isolee : chaque test s'execute dans une transaction annulee.

    Les tests ne se polluent donc pas entre eux, sans avoir a rejouer les
    migrations a chaque fois.
    """
    connection = test_engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, expire_on_commit=False)()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    """Client HTTP dont l'API partage la session transactionnelle du test."""
    app = create_app()

    def override_get_session() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_session] = override_get_session

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
