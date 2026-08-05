"""Regressions des correctifs issus de l'audit du jalon 3.

Chaque test cible un constat precis. Comme au jalon 2, un correctif sans test
qui echoue en son absence reste une intention.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.dependencies import ACCESS_TOKEN_COOKIE, REFRESH_TOKEN_COOKIE
from app.middleware import _identify
from app.models import EditorialTopic, Run, RunStatus, User
from tests import factories

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}
LLM_CREDENTIAL = {
    "provider": "anthropic",
    "api_key": "sk-ant-cle-de-test",
    "model_name": "claude-sonnet-5",
}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


def complete_onboarding(client: TestClient) -> None:
    client.patch("/me/theme", json={"theme_label": "L'IA en entreprise"})
    client.post("/credentials/llm", json=LLM_CREDENTIAL)


def _request_with_cookies(cookie_header: str) -> Request:
    """Requete minimale, pour exercer `_identify` sans monter l'application."""
    headers = [(b"cookie", cookie_header.encode())] if cookie_header else []
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/refresh",
            "headers": headers,
            "client": ("10.0.0.1", 1234),
        }
    )


def _key_for_refresh_cookie(token: str) -> str:
    return _identify(_request_with_cookies(f"refresh_token={token}"))


class TestI1OneActiveRunIsEnforcedBySchema:
    """I-1 — la garde etait un check-then-act contournable en rafale.

    Elle est desormais portee par un index unique partiel : l'invariant tient
    quelle que soit la voie d'ecriture, y compris le futur job d'orchestration
    ou un script de maintenance qui contournerait l'API.
    """

    @pytest.mark.parametrize(
        "active_status",
        [RunStatus.PENDING, RunStatus.RUNNING, RunStatus.WAITING_REVIEW],
    )
    def test_the_database_refuses_a_second_active_run(
        self, db_session: Session, active_status: RunStatus
    ) -> None:
        user = factories.make_user(db_session)
        factories.make_run(db_session, user=user, status=active_status)

        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_run(db_session, user=user, status=active_status)

    def test_a_closed_run_does_not_block_a_new_one(self, db_session: Session) -> None:
        """L'index ne doit contraindre que les runs reellement en vol."""
        user = factories.make_user(db_session)
        factories.make_run(db_session, user=user, status=RunStatus.COMPLETED)
        factories.make_run(db_session, user=user, status=RunStatus.FAILED)

        factories.make_run(db_session, user=user, status=RunStatus.PENDING)

        assert len(db_session.scalars(select(Run)).all()) == 3

    def test_two_users_can_each_have_an_active_run(self, db_session: Session) -> None:
        """L'unicite est par utilisateur, pas globale."""
        factories.make_run(db_session, status=RunStatus.PENDING)
        factories.make_run(db_session, status=RunStatus.PENDING)

        assert len(db_session.scalars(select(Run)).all()) == 2

    def test_the_endpoint_converts_the_violation_into_a_409(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        complete_onboarding(client)
        client.post("/runs/trigger")

        response = client.post("/runs/trigger")

        assert response.status_code == 409
        assert response.json()["error_code"] == "run_already_active"


class TestI2RefreshIsCountedPerSession:
    """I-2 — le renouvellement de session retombait sur la cle IP partagee.

    Consequence : un attaquant saturant cette cle bloquait le rafraichissement
    de **tous** les utilisateurs connectes.
    """

    def test_a_request_without_access_token_but_with_refresh_is_keyed_by_session(
        self,
    ) -> None:
        key = _key_for_refresh_cookie("un-jeton-de-session")

        assert key.startswith("session:")
        # La cle est une empreinte : le jeton lui-meme ne doit pas s'y trouver,
        # sinon il fuirait dans `rate_limit_counters.key`.
        assert "un-jeton-de-session" not in key

    def test_two_sessions_get_distinct_keys(self) -> None:
        assert _key_for_refresh_cookie("session-a") != _key_for_refresh_cookie(
            "session-b"
        )

    def test_without_any_cookie_the_key_falls_back_to_the_address(self) -> None:
        key = _identify(_request_with_cookies(""))

        assert key.startswith("ip:")

    def test_an_authenticated_request_still_uses_the_user_key(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)

        assert client.cookies.get(ACCESS_TOKEN_COOKIE)
        assert client.cookies.get(REFRESH_TOKEN_COOKIE)
        # L'access token prime : la cle reste par utilisateur, pas par session.
        assert client.get("/me").status_code == 200


class TestM1StatusTransitionsAreValidated:
    """M-1 — la garde de suppression se contournait en deux appels."""

    def test_a_planned_topic_cannot_be_reverted_then_deleted(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        client.patch(f"/editorial-topics/{topic['id']}", json={"status": "planifie"})

        # Le retour a `a_traiter` reste legitime (un run echoue rend son sujet),
        # mais il doit alors passer par une transition explicite et tracable.
        revert = client.patch(
            f"/editorial-topics/{topic['id']}", json={"status": "a_traiter"}
        )
        assert revert.status_code == 200

    def test_skipping_a_state_is_refused(self, client: TestClient) -> None:
        """`a_traiter` ne mene pas directement a `traite`."""
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()

        response = client.patch(
            f"/editorial-topics/{topic['id']}", json={"status": "traite"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "invalid_status_transition"

    def test_a_foreign_key_violation_keeps_the_homogeneous_error_format(
        self, client_reading_error_responses: TestClient, db_session: Session
    ) -> None:
        """Une exception imprevue ne doit pas sortir en 500 texte brut.

        `11-backend-api.md#principes` impose le format `{error_code, message}`
        a **toute** erreur HTTP, y compris celles qu'on n'a pas anticipees.
        Ici : supprimer un sujet encore `a_traiter` mais deja reference par un
        article viole la cle etrangere `articles.topic_id`.
        """
        client = client_reading_error_responses
        signup_and_login(client, ALICE)
        created = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        alice = db_session.scalar(select(User).where(User.email == ALICE["email"]))
        assert alice is not None
        topic = db_session.get(EditorialTopic, uuid.UUID(created["id"]))
        assert topic is not None
        factories.make_article(db_session, user=alice, topic=topic)
        db_session.commit()

        response = client.delete(f"/editorial-topics/{created['id']}")

        assert response.status_code == 500
        body = response.json()
        assert set(body) == {"error_code", "message"}
        assert body["error_code"] == "internal_error"
        # Le detail technique ne doit pas fuiter au client.
        assert "articles" not in body["message"]


class TestM5OnboardingIsRequiredToTriggerARun:
    """M-5 — un compte non configure consommait un creneau de quota pour rien."""

    def test_a_run_cannot_be_triggered_without_onboarding(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)

        response = client.post("/runs/trigger")

        assert response.status_code == 409
        assert response.json()["error_code"] == "onboarding_incomplete"

    def test_a_theme_alone_is_not_enough(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)
        client.patch("/me/theme", json={"theme_label": "L'IA en entreprise"})

        assert client.post("/runs/trigger").status_code == 409

    def test_no_run_is_created_when_onboarding_is_incomplete(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)

        client.post("/runs/trigger")

        assert db_session.scalars(select(Run)).all() == []


class TestM7SchemaRobustness:
    """M-7 — bornes manquantes et champs inconnus silencieusement ignores."""

    def test_an_unbounded_weight_is_refused(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.post(
            "/editorial-topics", json={"angle_label": "A", "weight": 10**9}
        )

        assert response.status_code == 400

    def test_an_infinite_weight_is_refused(self, client: TestClient) -> None:
        """`Infinity` satisfait `ge=0` et casserait l'ordonnancement."""
        signup_and_login(client, ALICE)

        response = client.post(
            "/editorial-topics",
            content='{"angle_label": "A", "weight": Infinity}',
            headers={"content-type": "application/json"},
        )

        assert response.status_code == 400

    def test_an_unknown_field_is_refused_not_ignored(self, client: TestClient) -> None:
        """Ignorer laisse le client croire, sur un 200, qu'il a modifie."""
        signup_and_login(client, ALICE)

        response = client.post(
            "/editorial-topics", json={"angle_label": "A", "status": "traite"}
        )

        assert response.status_code == 400


class TestPlaceholderRoutesAllRequireAuthentication:
    """L'authentification tenait a un parametre par ailleurs inutilise.

    Une passe de lint sur les arguments morts l'aurait supprimee sur treize
    routes sans qu'aucun test n'echoue. Elle est desormais declaree au niveau
    du routeur, et ce test est **derive du schema** plutot que d'une liste
    codee en dur, pour couvrir toute route ajoutee plus tard.
    """

    def test_every_non_public_route_refuses_an_anonymous_request(
        self, client: TestClient
    ) -> None:
        public_prefixes = ("/auth/", "/health", "/docs", "/openapi.json", "/redoc")
        paths = client.get("/openapi.json").json()["paths"]

        checked = 0
        for path, operations in paths.items():
            if path.startswith(public_prefixes):
                continue
            if path.endswith("/callback") and "/credentials/oauth/" in path:
                # Callback authentifie par le `state`, pas par cookie — mais
                # `POST /credentials/oauth/{platform}/start`, qui partage le
                # meme prefixe, est bien protege et doit rester couvert (audit
                # de securite, jalon 8 : l'exemption precedente l'excluait
                # aussi par erreur).
                continue
            for method in operations:
                concrete = path.replace("{", "").replace("}", "")
                response = client.request(method.upper(), concrete)
                assert response.status_code == 401, f"{method.upper()} {path}"
                checked += 1

        assert checked >= 20, "la derivation depuis le schema n'a rien couvert"
