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

from app.models import (
    ContentStatus,
    Correction,
    CorrectionType,
    Metric,
    Publication,
    Review,
    User,
)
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
            ("get", "/articles"),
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


class TestArticlesAndSocialPostsIsolation:
    """`social_posts` et `publications` s'isolent par jointure jusqu'a
    `articles.user_id` — le chemin le plus fragile signale par
    `app/models/generation.py` (docstring de module).
    """

    def test_another_users_article_returns_404_on_read(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(db_session, user=bob)
        db_session.commit()

        signup_and_login(client, ALICE)

        assert client.get(f"/articles/{article.id}").status_code == 404

    def test_another_users_article_returns_404_on_patch(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(db_session, user=bob)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.patch(f"/articles/{article.id}", json={"title": "Vole"})

        assert response.status_code == 404

    def test_another_users_article_returns_404_on_review(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(db_session, user=bob)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.post(
            f"/articles/{article.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 404

    def test_another_users_article_is_absent_from_the_list(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        factories.make_article(db_session, user=bob)
        db_session.commit()

        signup_and_login(client, ALICE)

        assert client.get("/articles").json()["items"] == []

    def test_another_users_social_post_returns_404(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Isolation par jointure : `social_posts` ne porte pas de `user_id`."""
        bob = factories.make_user(db_session)
        article = factories.make_article(db_session, user=bob)
        post = factories.make_social_post(db_session, article=article)
        db_session.commit()

        signup_and_login(client, ALICE)

        assert client.get(f"/social-posts/{post.id}").status_code == 404

    def test_another_users_social_post_returns_404_on_patch(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(db_session, user=bob)
        post = factories.make_social_post(db_session, article=article)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.patch(f"/social-posts/{post.id}", json={"content": "Vole"})

        assert response.status_code == 404

    def test_another_users_social_post_returns_404_on_publish(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(
            db_session, user=bob, status=ContentStatus.APPROVED
        )
        post = factories.make_social_post(
            db_session, article=article, status=ContentStatus.APPROVED
        )
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.post(f"/social-posts/{post.id}/publish")

        assert response.status_code == 404

    def test_publication_read_isolated_by_owning_article(
        self, client: TestClient, db_session: Session
    ) -> None:
        """La publication n'a pas non plus de `user_id` propre."""
        bob = factories.make_user(db_session)
        article = factories.make_article(
            db_session, user=bob, status=ContentStatus.APPROVED
        )
        post = factories.make_social_post(
            db_session, article=article, status=ContentStatus.APPROVED
        )
        publication = factories.make_publication(db_session, social_post=post)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.get(f"/social-posts/{post.id}/publication")

        assert response.status_code == 404
        # Contre-epreuve : la publication existe bien, seule sa visibilite est
        # bloquee — sinon ce test passerait meme si l'endpoint etait cassé.
        assert db_session.get(Publication, publication.id) is not None

    def test_another_users_social_post_metrics_return_404(
        self, client: TestClient, db_session: Session
    ) -> None:
        """`metrics` s'isole par une jointure a trois niveaux (`publications`
        -> `social_posts` -> `articles`) — la plus longue du schema, cf.
        `app/models/review.py` (docstring de module).
        """
        bob = factories.make_user(db_session)
        article = factories.make_article(
            db_session, user=bob, status=ContentStatus.APPROVED
        )
        post = factories.make_social_post(
            db_session, article=article, status=ContentStatus.APPROVED
        )
        publication = factories.make_publication(
            db_session, social_post=post, status="published", external_post_id="ext-1"
        )
        metric = factories.make_metric(db_session, publication=publication)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.get(f"/social-posts/{post.id}/metrics")

        assert response.status_code == 404
        assert db_session.get(Metric, metric.id) is not None

    def test_metrics_summary_excludes_another_users_metrics(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article = factories.make_article(
            db_session, user=bob, status=ContentStatus.APPROVED
        )
        post = factories.make_social_post(
            db_session, article=article, status=ContentStatus.APPROVED
        )
        publication = factories.make_publication(
            db_session, social_post=post, status="published", external_post_id="ext-1"
        )
        factories.make_metric(db_session, publication=publication, impressions=12345)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.get("/metrics/summary")

        assert response.status_code == 200
        assert response.json()["impressions"] == 0

    def test_llm_usage_summary_excludes_another_users_calls(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        factories.make_llm_call(db_session, user=bob, total_tokens=9999)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.get("/llm-usage/summary")

        assert response.status_code == 200
        assert response.json()["total_tokens"] == 0
