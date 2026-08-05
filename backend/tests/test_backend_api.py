"""Contrats des endpoints du jalon 3 (`11-backend-api.md`).

TDD sur les contrats d'endpoints
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`), plus la couverture
des conflits d'etat de #gestion-des-erreurs-et-conflits-d-etat, qui sont la
partie la plus facile a oublier d'une API CRUD.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import RunStatus, User
from app.services.dispatcher_doubles import RecordingJobDispatcher
from tests import factories

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}
BOB = {"email": "bob@example.com", "password": "un-autre-mot-de-passe"}

LLM_CREDENTIAL = {
    "provider": "anthropic",
    "api_key": "sk-ant-cle-de-test",
    "model_name": "claude-sonnet-5",
}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


def complete_onboarding(client: TestClient) -> None:
    """Thematique + credential valide.

    Requis pour declencher un run : `13-auth-multi-tenant.md#inscription-onboarding`
    conditionne l'usage du compte a un onboarding termine.
    """
    client.patch("/me/theme", json={"theme_label": "L'IA en entreprise"})
    client.post("/credentials/llm", json=LLM_CREDENTIAL)


def process_topic(client: TestClient, topic_id: str) -> None:
    """Amene un sujet a `traite` en respectant les transitions autorisees.

    `a_traiter` ne mene pas directement a `traite` : un sujet passe par
    `planifie` quand un run le selectionne.
    """
    client.patch(f"/editorial-topics/{topic_id}", json={"status": "planifie"})
    client.patch(f"/editorial-topics/{topic_id}", json={"status": "traite"})


def current_user(db_session: Session, email: str) -> User:
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


class TestProfile:
    def test_returns_the_current_profile(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.get("/me")

        assert response.status_code == 200
        body = response.json()
        assert body["email"] == ALICE["email"]
        assert body["theme_scope"] == "tech_numerique"

    def test_onboarding_is_incomplete_without_a_theme(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        assert client.get("/me").json()["onboarding_complete"] is False

    def test_onboarding_needs_both_a_theme_and_a_valid_credential(
        self, client: TestClient
    ) -> None:
        """Les deux conditions de `13-auth-multi-tenant.md#inscription-onboarding`."""
        signup_and_login(client, ALICE)

        client.patch("/me/theme", json={"theme_label": "L'IA en entreprise"})
        assert client.get("/me").json()["onboarding_complete"] is False

        client.post("/credentials/llm", json=LLM_CREDENTIAL)
        assert client.get("/me").json()["onboarding_complete"] is True

    def test_theme_scope_cannot_be_changed(self, client: TestClient) -> None:
        """La restriction v1 n'est modifiable par aucun endpoint."""
        signup_and_login(client, ALICE)

        client.patch(
            "/me/theme",
            json={"theme_label": "Recrutement", "theme_scope": "rh"},
        )

        assert client.get("/me").json()["theme_scope"] == "tech_numerique"

    def test_default_provider_requires_an_active_configuration(
        self, client: TestClient
    ) -> None:
        """Sinon un run partirait sur un fournisseur sans credential."""
        signup_and_login(client, ALICE)

        response = client.patch(
            "/me/default-llm-provider", json={"provider": "mistral"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "provider_not_configured"

    def test_default_provider_accepts_a_configured_one(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        client.post("/credentials/llm", json=LLM_CREDENTIAL)

        response = client.patch(
            "/me/default-llm-provider", json={"provider": "anthropic"}
        )

        assert response.status_code == 200
        assert response.json()["default_llm_provider"] == "anthropic"


class TestEditorialTopics:
    def test_creates_and_lists_topics(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        created = client.post("/editorial-topics", json={"angle_label": "ROI de l'IA"})
        listed = client.get("/editorial-topics")

        assert created.status_code == 201
        assert created.json()["status"] == "a_traiter"
        assert [t["angle_label"] for t in listed.json()] == ["ROI de l'IA"]

    def test_filters_by_status(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)
        first = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        client.post("/editorial-topics", json={"angle_label": "B"})
        client.patch(f"/editorial-topics/{first['id']}", json={"status": "planifie"})

        response = client.get("/editorial-topics", params={"status": "planifie"})

        assert [t["angle_label"] for t in response.json()] == ["A"]

    def test_a_processed_topic_can_no_longer_be_modified(
        self, client: TestClient
    ) -> None:
        """Il a servi a produire un article : le modifier fausserait la trace."""
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        process_topic(client, topic["id"])

        response = client.patch(
            f"/editorial-topics/{topic['id']}", json={"angle_label": "B"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "topic_already_processed"

    @pytest.mark.parametrize("blocking_status", ["planifie", "traite"])
    def test_only_a_pending_topic_can_be_deleted(
        self, client: TestClient, blocking_status: str
    ) -> None:
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        if blocking_status == "traite":
            process_topic(client, topic["id"])
        else:
            client.patch(
                f"/editorial-topics/{topic['id']}", json={"status": blocking_status}
            )

        response = client.delete(f"/editorial-topics/{topic['id']}")

        assert response.status_code == 409
        assert response.json()["error_code"] == "topic_not_deletable"

    def test_a_pending_topic_is_deletable(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()

        assert client.delete(f"/editorial-topics/{topic['id']}").status_code == 204
        assert client.get("/editorial-topics").json() == []


class TestRuns:
    def test_lists_only_the_users_runs(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = current_user(db_session, ALICE["email"])
        factories.make_run(db_session, user=alice)
        factories.make_run(db_session)  # run d'un autre utilisateur
        db_session.commit()

        response = client.get("/runs")

        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_trigger_creates_a_pending_run(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)
        complete_onboarding(client)

        response = client.post("/runs/trigger")

        assert response.status_code == 202
        assert response.json()["status"] == "pending"

    def test_trigger_dispatches_the_job(
        self,
        client: TestClient,
        db_session: Session,
        job_dispatcher: RecordingJobDispatcher,
    ) -> None:
        """`10-orchestration-jobs.md#declenchement-manuel`."""
        signup_and_login(client, ALICE)
        complete_onboarding(client)
        alice = current_user(db_session, ALICE["email"])

        client.post("/runs/trigger")

        assert job_dispatcher.dispatched == [alice.id]

    def test_trigger_refuses_when_a_run_is_already_active(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        complete_onboarding(client)
        client.post("/runs/trigger")

        response = client.post("/runs/trigger")

        assert response.status_code == 409
        assert response.json()["error_code"] == "run_already_active"

    def test_trigger_enforces_the_quota(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Quota d'abus de cout LLM, cf. la synthese securite.

        Les runs precedents sont clos pour que ce soit bien le quota qui
        bloque, et non la garde « un seul run actif ».
        """
        signup_and_login(client, ALICE)
        complete_onboarding(client)
        alice = current_user(db_session, ALICE["email"])
        for _ in range(3):
            factories.make_run(
                db_session,
                user=alice,
                status=RunStatus.COMPLETED,
                started_at=datetime.now(UTC),
            )
        db_session.commit()

        response = client.post("/runs/trigger")

        assert response.status_code == 429
        assert response.json()["error_code"] == "run_quota_exceeded"

    def test_runs_outside_the_window_do_not_count(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        complete_onboarding(client)
        alice = current_user(db_session, ALICE["email"])
        old = datetime.now(UTC) - timedelta(days=30)
        for _ in range(5):
            factories.make_run(
                db_session, user=alice, status=RunStatus.COMPLETED, started_at=old
            )
        db_session.commit()

        assert client.post("/runs/trigger").status_code == 202


class TestApiContractCompleteness:
    """Le contrat OpenAPI doit couvrir tous les endpoints specifies.

    Le frontend genere ses types depuis ce schema
    (`17-pratiques-ingenierie.md#dry`) — un endpoint absent du contrat casse
    la generation de types cote frontend des qu'il devient necessaire.
    """

    def test_the_openapi_schema_covers_every_specified_endpoint(
        self, client: TestClient
    ) -> None:
        paths = client.get("/openapi.json").json()["paths"]

        for path in [
            "/me",
            "/me/theme",
            "/me/default-llm-provider",
            "/editorial-topics",
            "/editorial-topics/{topic_id}",
            "/runs",
            "/runs/{run_id}",
            "/runs/trigger",
            "/articles",
            "/articles/{article_id}",
            "/articles/{article_id}/review",
            "/articles/{article_id}/social-posts",
            "/social-posts/{social_post_id}",
            "/social-posts/{social_post_id}/review",
            "/social-posts/{social_post_id}/publication",
            "/social-posts/{social_post_id}/publish",
            "/social-posts/{social_post_id}/metrics",
            "/metrics/summary",
            "/llm-usage/summary",
            "/corrections",
        ]:
            assert path in paths, f"absent du contrat OpenAPI : {path}"

    def test_no_article_metrics_endpoint_exists(self, client: TestClient) -> None:
        """Absence volontaire, pas un oubli.

        `11-backend-api.md#mesure-de-performance-et-couts` : aucune metrique
        n'est collectee pour l'article lui-meme en v1, faute de mecanisme de
        diffusion. Ce test empeche qu'on « complete » l'API par symetrie.
        """
        paths = client.get("/openapi.json").json()["paths"]

        assert "/articles/{article_id}/metrics" not in paths
