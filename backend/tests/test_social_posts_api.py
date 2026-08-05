"""Contrats des endpoints `/social-posts/*` (`11-backend-api.md`).

`04-declinaison-sociale.md#contrat-de-sortie`,
`05-revue-humaine.md#revue-des-posts-sociaux-apres-approbation-de`,
`06-publication-api.md`.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Article,
    ContentStatus,
    PublicationStatus,
    RunStatus,
    SocialPost,
    User,
)
from app.services.dispatcher_doubles import RecordingJobDispatcher
from tests import factories

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


def user_by_email(db_session: Session, email: str) -> User:
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def seed_social_post(
    db_session: Session,
    user: User,
    *,
    article_status: ContentStatus = ContentStatus.APPROVED,
    post_status: ContentStatus = ContentStatus.DRAFT,
) -> tuple[SocialPost, Article]:
    run = factories.make_run(db_session, user=user, status=RunStatus.COMPLETED)
    topic = factories.make_editorial_topic(db_session, user=user, status="traite")
    article = factories.make_article(
        db_session, user=user, run=run, topic=topic, status=article_status
    )
    post = factories.make_social_post(db_session, article=article, status=post_status)
    db_session.commit()
    return post, article


class TestReadAndUpdate:
    def test_reads_a_single_post(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.get(f"/social-posts/{post.id}")

        assert response.status_code == 200
        assert response.json()["id"] == str(post.id)

    def test_unknown_post_returns_404(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.get("/social-posts/00000000-0000-0000-0000-000000000000")

        assert response.status_code == 404

    def test_edits_the_content(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.patch(
            f"/social-posts/{post.id}", json={"content": "Nouvelle accroche."}
        )

        assert response.status_code == 200
        assert response.json()["content"] == "Nouvelle accroche."


class TestReview:
    def test_approves_the_post(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.post(
            f"/social-posts/{post.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 201
        assert client.get(f"/social-posts/{post.id}").json()["status"] == "approved"

    def test_reviewing_the_last_pending_post_dispatches_the_job(
        self,
        client: TestClient,
        db_session: Session,
        job_dispatcher: RecordingJobDispatcher,
    ) -> None:
        """`10-orchestration-jobs.md#reprise-apres-revue-humaine`."""
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, article = seed_social_post(db_session, alice)

        client.post(f"/social-posts/{post.id}/review", json={"action": "approved"})

        assert job_dispatcher.resumed == [(alice.id, article.run_id)]

    def test_edited_action_replaces_content_and_approves(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.post(
            f"/social-posts/{post.id}/review",
            json={"action": "edited", "edited_content": "Accroche corrigee."},
        )

        assert response.status_code == 201
        body = client.get(f"/social-posts/{post.id}").json()
        assert body["status"] == "approved"
        assert body["content"] == "Accroche corrigee."

    def test_rejects_the_post(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.post(
            f"/social-posts/{post.id}/review", json={"action": "rejected"}
        )

        assert response.status_code == 201
        assert client.get(f"/social-posts/{post.id}").json()["status"] == "rejected"

    def test_review_blocked_while_article_not_yet_approved(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(
            db_session, alice, article_status=ContentStatus.DRAFT
        )

        response = client.post(
            f"/social-posts/{post.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "article_not_approved"

    def test_reviewing_twice_is_a_conflict(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)
        client.post(f"/social-posts/{post.id}/review", json={"action": "approved"})

        response = client.post(
            f"/social-posts/{post.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "social_post_not_reviewable"


class TestPublication:
    def test_publish_creates_a_pending_publication(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(
            db_session, alice, post_status=ContentStatus.APPROVED
        )

        response = client.post(f"/social-posts/{post.id}/publish")

        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "pending"
        assert body["social_post_id"] == str(post.id)

    def test_publish_rejects_a_post_not_approved(
        self, client: TestClient, db_session: Session
    ) -> None:
        """`11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat`."""
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(
            db_session, alice, post_status=ContentStatus.DRAFT
        )

        response = client.post(f"/social-posts/{post.id}/publish")

        assert response.status_code == 409
        assert response.json()["error_code"] == "social_post_not_approved"

    def test_publish_twice_is_a_conflict(
        self, client: TestClient, db_session: Session
    ) -> None:
        """Idempotence : au plus une publication par post (`0007`)."""
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(
            db_session, alice, post_status=ContentStatus.APPROVED
        )
        client.post(f"/social-posts/{post.id}/publish")

        response = client.post(f"/social-posts/{post.id}/publish")

        assert response.status_code == 409
        assert response.json()["error_code"] == "publication_already_exists"

    def test_reads_the_publication_status(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(
            db_session, alice, post_status=ContentStatus.APPROVED
        )
        factories.make_publication(
            db_session, social_post=post, status=PublicationStatus.PUBLISHED
        )
        db_session.commit()

        response = client.get(f"/social-posts/{post.id}/publication")

        assert response.status_code == 200
        assert response.json()["status"] == "published"

    def test_no_publication_yet_returns_404(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, _article = seed_social_post(db_session, alice)

        response = client.get(f"/social-posts/{post.id}/publication")

        assert response.status_code == 404
