"""Harnais de tests.

`specs/components/17-pratiques-ingenierie.md#donnees-de-test` impose une base
de donnees **ephemere par execution**, avec les migrations Alembic incluses
dans la verification : la base de test est donc creee, migree, puis detruite a
chaque `pytest`, plutot que reutilisee entre executions. Une migration qui ne
s'applique pas fait echouer la suite, pas seulement le deploiement.
"""

from __future__ import annotations

import os

# Fixe l'environnement **avant** le premier import de `app.config`, dont les
# parametres sont mis en cache des leur premiere lecture.
#
# Raison d'etre : la suite tournait en `local` sur les postes de developpement
# et en `ci` sur le runner, deux configurations differentes — l'attribut
# `Secure` des cookies de session n'etait actif que dans la seconde. Un defaut
# qui passait en local echouait donc en CI. Epingler la valeur supprime la
# divergence a la racine, plutot que de compter sur la vigilance.
os.environ["APP_ENV"] = "ci"

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.engine import URL, make_url  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app import db as app_db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import Base  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.dispatcher import get_job_dispatcher  # noqa: E402
from app.services.dispatcher_doubles import RecordingJobDispatcher  # noqa: E402
from app.services.email import RecordingEmailSender, get_email_sender  # noqa: E402
from app.services.providers import StubOAuthClient, get_oauth_client  # noqa: E402
from app.services.secrets import LocalSecretStore, get_secret_store  # noqa: E402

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


@pytest.fixture(scope="session", autouse=True)
def bind_application_to_test_database(test_engine: Engine) -> None:
    """Pointe la fabrique de sessions de l'application vers la base de test.

    **Point de conception essentiel** : l'application utilise ainsi son vrai
    `get_session`, avec son vrai commit et son vrai rollback. Une version
    precedente de ce harnais injectait a la place la session transactionnelle
    du test — les assertions lisaient alors des donnees jamais committees, et
    la suite est restee verte alors qu'aucune ecriture ne survivait a une
    requete en production (defaut C1 de l'audit de securite du jalon 2).

    La regle qui en decoule : ne jamais substituer la couche transactionnelle
    dans un test d'API. Substituer les dependances **externes** (email,
    secrets, OAuth), oui ; la transaction, non — c'est le comportement meme
    qu'on cherche a verifier.
    """
    app_db.SessionLocal.configure(bind=test_engine)


# Tables de reference, alimentees par une migration de seed et partagees entre
# tous les utilisateurs : les tronquer effacerait le catalogue de sources des
# le premier test (`01-veille.md#perimetre-v1`). Ce ne sont pas des donnees de
# tenant, elles n'ont pas a etre nettoyees entre les tests.
SEEDED_TABLES = frozenset({"sources"})


@pytest.fixture(autouse=True)
def clean_database(test_engine: Engine) -> None:
    """Vide les tables de donnees avant chaque test.

    L'application committant reellement, l'isolation ne peut plus reposer sur
    un rollback : elle repose sur un nettoyage. Effectue **avant** le test et
    non apres, pour ne pas entrer en conflit avec une transaction encore
    ouverte en fin de test.
    """
    table_names = ", ".join(
        f'"{table.name}"'
        for table in Base.metadata.sorted_tables
        if table.name not in SEEDED_TABLES
    )
    with test_engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db_session(test_engine: Engine) -> Iterator[Session]:
    """Session de test, distincte de celles ouvertes par l'application.

    Elle voit ce que l'application a committe (PostgreSQL est en READ
    COMMITTED), ce qui permet d'asserter sur l'etat reellement persiste.
    """
    session = sessionmaker(bind=test_engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def email_sender() -> RecordingEmailSender:
    """Expediteur d'emails de test : enregistre au lieu d'envoyer.

    Aucun test ne doit declencher d'envoi reel
    (`17-pratiques-ingenierie.md#strategie-de-tests`).
    """
    return RecordingEmailSender()


@pytest.fixture
def sent_emails(email_sender: RecordingEmailSender) -> list[tuple[str, str, str]]:
    """Raccourci vers les emails captures : `(destinataire, sujet, corps)`."""
    return email_sender.sent


@pytest.fixture
def secret_store() -> LocalSecretStore:
    """Magasin de secrets neuf par test.

    Les implementations par defaut sont des singletons de module : sans cette
    substitution, un secret ecrit par un test resterait visible des suivants.
    """
    return LocalSecretStore()


@pytest.fixture
def oauth_client() -> StubOAuthClient:
    """Client OAuth neuf par test, qui enregistre les revocations emises."""
    return StubOAuthClient()


@pytest.fixture
def job_dispatcher() -> RecordingJobDispatcher:
    """Dispatcher de test : enregistre sans jamais executer le job reel.

    **Substitution obligatoire pour tout test HTTP** : le dispatcher reel
    (`SynchronousJobDispatcher`) declenche recherche web, appels LLM et
    publication des l'invocation — sans cette substitution, chaque test qui
    touche `POST /runs/trigger` ou la derniere action de revue d'un run
    joindrait des services externes reels
    (`app/services/dispatcher_doubles.py`, docstring de module).
    """
    return RecordingJobDispatcher()


def _build_client(
    email_sender: RecordingEmailSender,
    secret_store: LocalSecretStore,
    oauth_client: StubOAuthClient,
    job_dispatcher: RecordingJobDispatcher,
    *,
    raise_server_exceptions: bool,
) -> Iterator[TestClient]:
    app = create_app()

    app.dependency_overrides[get_email_sender] = lambda: email_sender
    app.dependency_overrides[get_secret_store] = lambda: secret_store
    app.dependency_overrides[get_oauth_client] = lambda: oauth_client
    app.dependency_overrides[get_job_dispatcher] = lambda: job_dispatcher

    # Base HTTPS et non HTTP : les cookies de session portent l'attribut
    # `Secure` des que l'environnement n'est pas `local`
    # (`13-auth-multi-tenant.md#connexion`), et un client parlant en clair ne
    # les renverrait jamais. La suite echouait donc en CI (`APP_ENV=ci`) tout
    # en passant en local — et les tests s'executent desormais dans les
    # conditions de transport reelles de la production.
    with TestClient(
        app,
        base_url="https://testserver",
        raise_server_exceptions=raise_server_exceptions,
    ) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def client(
    email_sender: RecordingEmailSender,
    secret_store: LocalSecretStore,
    oauth_client: StubOAuthClient,
    job_dispatcher: RecordingJobDispatcher,
) -> Iterator[TestClient]:
    """Client HTTP exercant la vraie couche transactionnelle de l'application.

    Seules les dependances **externes** (email, secrets, OAuth, dispatcher de
    job) sont substituees : aucun test ne joint un service reel, mais chaque
    test verifie le vrai comportement de commit et de rollback.

    Les exceptions serveur sont relancees : un 500 inattendu doit faire echouer
    le test avec sa trace, pas se cacher derriere une reponse.
    """
    yield from _build_client(
        email_sender,
        secret_store,
        oauth_client,
        job_dispatcher,
        raise_server_exceptions=True,
    )


@pytest.fixture
def client_reading_error_responses(
    email_sender: RecordingEmailSender,
    secret_store: LocalSecretStore,
    oauth_client: StubOAuthClient,
    job_dispatcher: RecordingJobDispatcher,
) -> Iterator[TestClient]:
    """Client qui laisse passer la reponse 500 au lieu de relancer l'exception.

    Reserve aux tests qui verifient le **format** d'une erreur non prevue :
    `11-backend-api.md#principes` impose `{error_code, message}` a toute erreur
    HTTP, et cela ne se verifie qu'en lisant la reponse reellement renvoyee.
    """
    yield from _build_client(
        email_sender,
        secret_store,
        oauth_client,
        job_dispatcher,
        raise_server_exceptions=False,
    )
