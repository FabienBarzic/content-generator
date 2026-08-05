"""Contrats des endpoints de mesure de performance et de cout LLM
(`11-backend-api.md#mesure-de-performance-et-couts`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    ContentStatus,
    Metric,
    Publication,
    PublicationStatus,
    SocialPost,
    User,
)
from tests import factories

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


def user_by_email(db_session: Session, email: str) -> User:
    user = db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


def seed_published_post(
    db_session: Session, user: User, **overrides: object
) -> tuple[SocialPost, Publication, Metric]:
    article = factories.make_article(
        db_session, user=user, status=ContentStatus.APPROVED
    )
    post = factories.make_social_post(
        db_session, article=article, status=ContentStatus.APPROVED
    )
    publication = factories.make_publication(
        db_session,
        social_post=post,
        status=PublicationStatus.PUBLISHED,
        external_post_id="ext-1",
    )
    metric = factories.make_metric(db_session, publication=publication, **overrides)
    db_session.commit()
    return post, publication, metric


class TestSocialPostMetrics:
    def test_lists_the_history_ordered_by_collection_date(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        post, publication, _first = seed_published_post(
            db_session, alice, impressions=100
        )
        second = factories.make_metric(
            db_session,
            publication=publication,
            impressions=200,
            collected_at=datetime.now(UTC) + timedelta(days=7),
        )
        db_session.commit()

        response = client.get(f"/social-posts/{post.id}/metrics")

        assert response.status_code == 200
        body = response.json()
        assert len(body) == 2
        assert body[-1]["id"] == str(second.id)

    def test_unknown_post_returns_404(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.get(
            "/social-posts/00000000-0000-0000-0000-000000000000/metrics"
        )

        assert response.status_code == 404


class TestMetricsSummary:
    def test_aggregates_the_users_own_metrics(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        seed_published_post(
            db_session,
            alice,
            impressions=1000,
            likes=40,
            comments=5,
            shares=3,
            clicks=2,
        )

        response = client.get("/metrics/summary")

        assert response.status_code == 200
        body = response.json()
        assert body["impressions"] == 1000
        assert body["likes"] == 40
        assert len(body["by_platform"]) == 1
        assert body["by_platform"][0]["collections_count"] == 1

    def test_filters_by_platform(self, client: TestClient, db_session: Session) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        seed_published_post(db_session, alice, impressions=100)

        response = client.get("/metrics/summary", params={"platform": "twitter"})

        assert response.status_code == 200
        assert response.json()["impressions"] == 0
        assert response.json()["by_platform"] == []

    def test_filters_by_date_range(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        seed_published_post(
            db_session,
            alice,
            impressions=500,
            collected_at=datetime.now(UTC) - timedelta(days=30),
        )

        response = client.get(
            "/metrics/summary", params={"since": datetime.now(UTC).isoformat()}
        )

        assert response.status_code == 200
        assert response.json()["impressions"] == 0

    def test_excludes_other_users_metrics(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        seed_published_post(db_session, bob, impressions=999)
        db_session.commit()
        signup_and_login(client, ALICE)

        response = client.get("/metrics/summary")

        assert response.status_code == 200
        assert response.json()["impressions"] == 0

    def test_empty_summary_has_no_average_rate(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)

        response = client.get("/metrics/summary")

        assert response.status_code == 200
        assert response.json()["average_engagement_rate"] is None


class TestLlmUsageSummary:
    def test_aggregates_the_users_own_calls(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        factories.make_llm_call(
            db_session, user=alice, input_tokens=100, output_tokens=50, total_tokens=150
        )
        db_session.commit()

        response = client.get("/llm-usage/summary")

        assert response.status_code == 200
        body = response.json()
        assert body["call_count"] == 1
        assert body["input_tokens"] == 100
        assert body["total_tokens"] == 150
        assert len(body["by_component"]) == 1
        assert len(body["by_provider"]) == 1

    def test_excludes_other_users_calls(
        self, client: TestClient, db_session: Session
    ) -> None:
        bob = factories.make_user(db_session)
        factories.make_llm_call(db_session, user=bob)
        db_session.commit()
        signup_and_login(client, ALICE)

        response = client.get("/llm-usage/summary")

        assert response.status_code == 200
        assert response.json()["call_count"] == 0
        assert response.json()["by_component"] == []

    def test_breaks_down_by_component_and_provider(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        alice = user_by_email(db_session, ALICE["email"])
        factories.make_llm_call(db_session, user=alice, component="article_generation")
        factories.make_llm_call(db_session, user=alice, component="social_repurposing")
        db_session.commit()

        response = client.get("/llm-usage/summary")

        assert response.status_code == 200
        components = {row["component"] for row in response.json()["by_component"]}
        assert components == {"article_generation", "social_repurposing"}
