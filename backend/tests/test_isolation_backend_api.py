"""Isolation multi-tenant des endpoints du jalon 3.

Categorie dediee (`17-pratiques-ingenierie.md#tests-d-isolation-multi-tenant`),
distincte des tests de contrat : ici on ne verifie pas qu'un endpoint marche,
mais qu'aucun chemin n'expose les donnees d'un autre utilisateur.

`11-backend-api.md#application-de-la-dependance-d-authentification` impose
**404 et non 403** pour une ressource appartenant a un autre tenant : un 403
confirmerait son existence.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Correction, CorrectionType, Review, User
from tests import factories

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}
BOB = {"email": "bob@example.com", "password": "un-autre-mot-de-passe"}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


def user_by_email(db_session: Session, email: str) -> User:
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


class TestEveryRouteRequiresAuthentication:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/me"),
            ("patch", "/me/theme"),
            ("patch", "/me/default-llm-provider"),
            ("get", "/editorial-topics"),
            ("post", "/editorial-topics"),
            ("get", "/runs"),
            ("post", "/runs/trigger"),
            ("get", "/corrections"),
            ("get", "/metrics/summary"),
            ("get", "/llm-usage/summary"),
        ],
    )
    def test_unauthenticated_access_is_refused(
        self, client: TestClient, method: str, path: str
    ) -> None:
        response = getattr(client, method)(path)

        assert response.status_code == 401


class TestCrossTenantResourcesAreInvisible:
    def test_another_users_topic_returns_404_on_update(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        client.post("/auth/logout")

        signup_and_login(client, BOB)
        response = client.patch(
            f"/editorial-topics/{topic['id']}", json={"angle_label": "vole"}
        )

        assert response.status_code == 404

    def test_another_users_topic_returns_404_on_delete(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        topic = client.post("/editorial-topics", json={"angle_label": "A"}).json()
        client.post("/auth/logout")

        signup_and_login(client, BOB)

        assert client.delete(f"/editorial-topics/{topic['id']}").status_code == 404

    def test_another_users_topic_is_absent_from_the_list(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        client.post("/editorial-topics", json={"angle_label": "A"})
        client.post("/auth/logout")

        signup_and_login(client, BOB)

        assert client.get("/editorial-topics").json() == []

    def test_another_users_run_returns_404(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        run = factories.make_run(db_session, user=alice)
        run_id = run.id
        db_session.commit()
        client.post("/auth/logout")

        signup_and_login(client, BOB)

        assert client.get(f"/runs/{run_id}").status_code == 404

    def test_an_unknown_identifier_also_returns_404(self, client: TestClient) -> None:
        """Meme reponse qu'une ressource d'autrui : aucune distinction possible."""
        signup_and_login(client, ALICE)

        assert client.get(f"/runs/{uuid.uuid4()}").status_code == 404
        assert client.delete(f"/editorial-topics/{uuid.uuid4()}").status_code == 404


class TestJoinBasedIsolation:
    """Les tables sans `user_id` propre.

    `corrections` s'isole via `reviews.user_id`. C'est le chemin le plus facile
    a oublier dans une requete de lecture, donc celui qui merite un test
    explicite plutot qu'une relecture attentive.
    """

    def test_corrections_of_another_user_are_not_listed(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        client.post("/auth/logout")
        signup_and_login(client, BOB)

        alice = user_by_email(db_session, ALICE["email"])
        review = factories.make_review(db_session, user=alice)
        db_session.add(
            Correction(
                review_id=review.id,
                correction_type=CorrectionType.TON,
                summary="Ton trop promotionnel",
            )
        )
        db_session.commit()

        response = client.get("/corrections")

        assert response.status_code == 200
        assert response.json() == []

    def test_own_corrections_are_listed(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Contre-epreuve : la jointure ne doit pas non plus tout masquer."""
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        review = factories.make_review(db_session, user=alice)
        db_session.add(
            Correction(
                review_id=review.id,
                correction_type=CorrectionType.ACCROCHE,
                summary="Accroche trop faible",
            )
        )
        db_session.commit()

        response = client.get("/corrections")

        assert len(response.json()) == 1
        assert response.json()[0]["correction_type"] == "accroche"

    def test_the_review_used_by_the_factory_belongs_to_the_expected_user(
        self, db_session: Session
    ) -> None:
        """Garde-fou sur la factory elle-meme.

        Si `make_review` rattachait la revue au mauvais utilisateur, les deux
        tests ci-dessus passeraient pour la mauvaise raison.
        """
        owner = factories.make_user(db_session)
        review = factories.make_review(db_session, user=owner)

        stored = db_session.scalars(select(Review)).one()
        assert stored.user_id == owner.id
        assert review.user_id == owner.id
