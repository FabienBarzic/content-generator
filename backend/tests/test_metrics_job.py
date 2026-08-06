"""Job de collecte de metriques
(`10-orchestration-jobs.md#job-de-collecte-de-metriques-cycle-separe`,
`07-mesure-performance.md#mecanique-de-collecte`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ContentStatus, Metric, Publication, PublicationStatus, User
from app.services import credentials
from app.services.metrics_doubles import (
    FailingEngagementMetricsClient,
    RecordingEngagementMetricsClient,
)
from app.services.metrics_job import run_metrics_collection_job
from app.services.providers import StubOAuthClient
from app.services.secrets import LocalSecretStore, build_secret_name
from tests import factories


def _seed_published_post(
    db_session: Session, secret_store: LocalSecretStore, *, published_at: datetime
) -> tuple[User, Publication]:
    user = factories.make_user(db_session)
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
        published_at=published_at,
    )
    purpose = credentials.oauth_purpose(post.platform)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps({"access_token": "tok-abc", "refresh_token": "refresh-abc"}),
    )
    factories.make_credential_reference(
        db_session,
        user=user,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=credentials.STATUS_VALID,
    )
    db_session.commit()
    return user, publication


class TestRunMetricsCollectionJob:
    def test_collects_a_publication_due_at_day_1(self, db_session: Session) -> None:
        secret_store = LocalSecretStore()
        _user, publication = _seed_published_post(
            db_session, secret_store, published_at=datetime.now(UTC) - timedelta(days=2)
        )

        collected = run_metrics_collection_job(
            db_session,
            client=RecordingEngagementMetricsClient(),
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert len(collected) == 1
        assert collected[0].publication_id == publication.id

    def test_does_not_collect_a_publication_not_yet_due(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        _user, _publication = _seed_published_post(
            db_session, secret_store, published_at=datetime.now(UTC)
        )

        collected = run_metrics_collection_job(
            db_session,
            client=RecordingEngagementMetricsClient(),
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert collected == []

    def test_collects_the_second_point_only_after_the_first_is_done(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        _user, publication = _seed_published_post(
            db_session,
            secret_store,
            published_at=datetime.now(UTC) - timedelta(days=10),
        )
        factories.make_metric(db_session, publication=publication)
        db_session.commit()

        collected = run_metrics_collection_job(
            db_session,
            client=RecordingEngagementMetricsClient(),
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert len(collected) == 1

    def test_stops_after_two_collection_points(self, db_session: Session) -> None:
        secret_store = LocalSecretStore()
        _user, publication = _seed_published_post(
            db_session,
            secret_store,
            published_at=datetime.now(UTC) - timedelta(days=30),
        )
        factories.make_metric(db_session, publication=publication)
        factories.make_metric(db_session, publication=publication)
        db_session.commit()

        collected = run_metrics_collection_job(
            db_session,
            client=RecordingEngagementMetricsClient(),
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert collected == []

    def test_one_publications_failure_does_not_block_the_others(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        _user_a, _pub_a = _seed_published_post(
            db_session, secret_store, published_at=datetime.now(UTC) - timedelta(days=2)
        )
        _user_b, _pub_b = _seed_published_post(
            db_session, secret_store, published_at=datetime.now(UTC) - timedelta(days=2)
        )

        collected = run_metrics_collection_job(
            db_session,
            client=FailingEngagementMetricsClient(),
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        # Les deux publications sont dues, mais le double echoue
        # systematiquement : aucun releve ne doit avoir ete cree, et aucune
        # exception ne doit s'echapper.
        assert collected == []
        assert db_session.scalars(select(Metric)).all() == []
