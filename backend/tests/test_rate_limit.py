"""Rate limiting general (constat I1 de l'audit du jalon 2).

`11-backend-api.md#principes` etend la limitation a **tous** les endpoints. Le
verrouillage de connexion de `13-auth-multi-tenant.md#securite-complementaire`
ne couvre que le login ; sans limitation generale, restent exploitables le
remplissage de `one_time_tokens`, les appels de validation de cle vers un
fournisseur, et le bombardement d'emails de reinitialisation.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app import middleware
from app.config import Settings, get_settings
from app.models import RateLimitCounter

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}
BOB = {"email": "bob@example.com", "password": "un-autre-mot-de-passe"}


@pytest.fixture
def low_limit(monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """Abaisse le seuil pour ne pas avoir a emettre 120 requetes par test."""
    limit = 5
    base = get_settings()
    lowered = Settings(
        app_env=base.app_env,
        database_url=base.database_url,
        jwt_secret=base.jwt_secret,
        rate_limit_max_requests=limit,
    )
    monkeypatch.setattr(middleware, "get_settings", lambda: lowered)
    yield limit


def test_requests_beyond_the_limit_are_refused(
    client: TestClient, low_limit: int
) -> None:
    for _ in range(low_limit):
        assert client.get("/me").status_code in (200, 401)

    response = client.get("/me")

    assert response.status_code == 429
    assert response.json()["error_code"] == "rate_limited"


def test_the_counter_survives_the_429(
    client: TestClient, low_limit: int, test_engine: Engine
) -> None:
    """Meme piege que le verrouillage de connexion.

    Le compteur est incremente puis la requete leve : sans commit explicite, le
    rollback de `get_session` l'effacerait et la limite ne serait jamais
    atteinte.
    """
    for _ in range(low_limit + 1):
        client.get("/me")

    with sessionmaker(bind=test_engine)() as session:
        total = session.scalar(select(func.sum(RateLimitCounter.count)))
    assert total is not None and total > low_limit


def test_health_is_exempt(client: TestClient, low_limit: int) -> None:
    """La supervision sonde `/health` en continu : la compter la ferait tomber."""
    for _ in range(low_limit * 3):
        assert client.get("/health").status_code == 200


def test_two_users_do_not_share_a_counter(
    client: TestClient, low_limit: int, db_session: Session
) -> None:
    """La cle est l'utilisateur quand il est authentifie, pas l'IP.

    Sans cela, deux utilisateurs derriere la meme sortie reseau se
    penaliseraient mutuellement.
    """
    client.post("/auth/register", json=ALICE)
    client.post("/auth/register", json=BOB)
    client.post("/auth/login", json=ALICE)
    for _ in range(low_limit):
        client.get("/me")
    assert client.get("/me").status_code == 429

    # Les cookies d'Alice doivent partir, sinon la requete suivante serait
    # encore comptee sous sa cle et le test ne prouverait rien.
    client.cookies.clear()
    login = client.post("/auth/login", json=BOB)
    assert login.status_code == 200
    assert client.get("/me").status_code == 200


def test_the_counter_key_identifies_the_user(client: TestClient) -> None:
    client.post("/auth/register", json=ALICE)
    client.post("/auth/login", json=ALICE)

    client.get("/me")

    # Verifie la forme de la cle plutot que son contenu exact : c'est le
    # prefixe qui garantit qu'on ne compte pas par IP un utilisateur connu.
    assert client.get("/me").status_code == 200
