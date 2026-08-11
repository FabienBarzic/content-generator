"""Contrats des endpoints `/articles/*` (`11-backend-api.md`).

TDD sur les contrats d'endpoints
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`), machine a etats
complete de `05-revue-humaine.md`, y compris la cascade de rejet.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Article, ContentStatus, Correction, Review, Run, RunStatus, User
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


def seed_article(
    db_session: Session, user: User, *, status: ContentStatus = ContentStatus.DRAFT
) -> tuple[Article, Run]:
    # `COMPLETED` : `uq_runs_one_active_per_user` bloquerait un deuxieme run
    # actif (`pending`/`running`/`waiting_review`) pour le meme utilisateur
    # des qu'un test seede plusieurs articles pour une meme personne.
    run = factories.make_run(db_session, user=user, status=RunStatus.COMPLETED)
    topic = factories.make_editorial_topic(db_session, user=user, status="planifie")
    article = factories.make_article(
        db_session, user=user, run=run, topic=topic, status=status
    )
    db_session.commit()
    return article, run


class TestReadAndList:
    def test_lists_only_the_users_own_articles(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        seed_article(db_session, alice)

        response = client.get("/articles")

        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1

    def test_filters_by_status(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        seed_article(db_session, alice, status=ContentStatus.DRAFT)
        seed_article(db_session, alice, status=ContentStatus.APPROVED)

        response = client.get("/articles", params={"status": "approved"})

        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_reads_a_single_article(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.get(f"/articles/{article.id}")

        assert response.status_code == 200
        body = response.json()
        assert body["id"] == str(article.id)
        assert body["status"] == "draft"

    def test_unknown_article_returns_404(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.get("/articles/00000000-0000-0000-0000-000000000000")

        assert response.status_code == 404

    def test_reads_the_articles_cited_sources(
        self, client: TestClient, db_session: Session
    ) -> None:
        """`12-frontend-web.md#revue-humaine-parcours` (point 3) : les
        sources citees doivent etre consultables sans quitter l'ecran."""
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)
        signal = factories.make_monitoring_signal(
            db_session,
            user_id=alice.id,
            run_id=article.run_id,
            title="Un signal cite",
            url="https://example.test/signal-cite",
        )
        factories.make_article_source(
            db_session, article=article, monitoring_signal=signal
        )
        db_session.commit()

        response = client.get(f"/articles/{article.id}")

        assert response.status_code == 200
        sources = response.json()["sources"]
        assert len(sources) == 1
        assert sources[0]["url"] == "https://example.test/signal-cite"
        assert sources[0]["title"] == "Un signal cite"

    def test_source_of_another_users_article_is_never_returned(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        article, _run = seed_article(db_session, bob)
        factories.make_article_source(db_session, article=article)
        db_session.commit()

        signup_and_login(client, ALICE)
        response = client.get(f"/articles/{article.id}")

        assert response.status_code == 404


class TestUpdate:
    def test_edits_title_and_body(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.patch(
            f"/articles/{article.id}",
            json={"title": "Nouveau titre", "body_markdown": "Nouveau corps."},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["title"] == "Nouveau titre"
        assert body["body_markdown"] == "Nouveau corps."

    def test_partial_update_leaves_other_fields_untouched(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)
        original_title = article.title

        response = client.patch(
            f"/articles/{article.id}", json={"body_markdown": "Corps seul."}
        )

        assert response.status_code == 200
        assert response.json()["title"] == original_title

    def test_unknown_field_is_rejected(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.patch(f"/articles/{article.id}", json={"status": "approved"})

        assert response.status_code == 400


class TestReviewApproval:
    def test_approves_the_article(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.post(
            f"/articles/{article.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 201
        assert client.get(f"/articles/{article.id}").json()["status"] == "approved"

    def test_edited_action_replaces_the_body_and_approves(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.post(
            f"/articles/{article.id}/review",
            json={"action": "edited", "edited_content": "Corps corrige."},
        )

        assert response.status_code == 201
        body = client.get(f"/articles/{article.id}").json()
        assert body["status"] == "approved"
        assert body["body_markdown"] == "Corps corrige."

    def test_edited_action_without_content_is_rejected(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.post(
            f"/articles/{article.id}/review", json={"action": "edited"}
        )

        assert response.status_code == 400

    def test_reviewing_twice_is_a_conflict(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)
        client.post(f"/articles/{article.id}/review", json={"action": "approved"})

        response = client.post(
            f"/articles/{article.id}/review", json={"action": "approved"}
        )

        assert response.status_code == 409
        assert response.json()["error_code"] == "article_not_reviewable"


class TestReviewRejectionCascade:
    """`05-revue-humaine.md#revue-de-l-article-obligatoire-en-premier`."""

    def test_rejection_cascades_to_derived_social_posts(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)
        post_a = factories.make_social_post(db_session, article=article)
        post_b = factories.make_social_post(
            db_session, article=article, platform="twitter"
        )
        db_session.commit()

        response = client.post(
            f"/articles/{article.id}/review", json={"action": "rejected"}
        )

        assert response.status_code == 201
        assert client.get(f"/articles/{article.id}").json()["status"] == "rejected"
        assert client.get(f"/social-posts/{post_a.id}").json()["status"] == "rejected"
        assert client.get(f"/social-posts/{post_b.id}").json()["status"] == "rejected"

    def test_rejection_triggers_the_job_dispatcher(
        self,
        client: TestClient,
        db_session: Session,
        job_dispatcher: RecordingJobDispatcher,
    ) -> None:
        """`05-revue-humaine.md#semantique-de-runs-status-completed`.

        Un rejet ne laisse plus rien en attente de revue : la reprise de
        l'etape 6 est declenchee immediatement (`orchestration.is_run_fully_reviewed`,
        jalon 9), qui termine le run sans rien publier. La transition
        `runs.status = completed` elle-meme est testee au niveau du service
        d'orchestration (`tests/test_orchestration.py`), pas ici — ce test
        verifie seulement que le routeur declenche bien la reprise.
        """
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        client.post(f"/articles/{article.id}/review", json={"action": "rejected"})

        assert job_dispatcher.resumed == [(alice.id, article.run_id)]


class TestReviewCreatesCorrections:
    """`08-post-mortem.md#mecanique` : saisie optionnelle, tout ou rien."""

    def test_correction_created_when_both_fields_are_provided(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.post(
            f"/articles/{article.id}/review",
            json={
                "action": "rejected",
                "correction_type": "fait_errone",
                "summary": "Statistique inventee.",
            },
        )

        assert response.status_code == 201
        review = db_session.scalar(select(Review).where(Review.target_id == article.id))
        assert review is not None
        correction = db_session.scalar(
            select(Correction).where(Correction.review_id == review.id)
        )
        assert correction is not None
        assert correction.correction_type.value == "fait_errone"

    def test_correction_type_without_summary_is_rejected(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        response = client.post(
            f"/articles/{article.id}/review",
            json={"action": "rejected", "correction_type": "fait_errone"},
        )

        assert response.status_code == 400

    def test_no_correction_is_created_without_optional_fields(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        article, _run = seed_article(db_session, alice)

        client.post(f"/articles/{article.id}/review", json={"action": "approved"})

        assert db_session.scalars(select(Correction)).all() == []
