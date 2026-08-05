"""Tests du service de collecte de metriques (`07-mesure-performance.md`).

Portee : `collect_metrics` (etapes 2-5 de `#mecanique-de-collecte`,
executee ici directement — l'orchestration qui l'invoquera en production
n'existe pas encore, `10-orchestration-jobs.md`) et `compute_engagement_rate`.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models import (
    ContentStatus,
    CredentialReference,
    Publication,
    PublicationStatus,
    SocialPost,
    User,
)
from app.services import credentials
from app.services.metrics_collection import (
    EngagementSnapshot,
    MetricsCollectionError,
    collect_metrics,
    compute_engagement_rate,
)
from app.services.metrics_doubles import (
    FailingEngagementMetricsClient,
    RecordingEngagementMetricsClient,
    TokenExpiringEngagementMetricsClient,
)
from app.services.providers import StubOAuthClient
from app.services.secrets import LocalSecretStore, build_secret_name
from tests import factories


def _seed_published_post(
    db_session: Session,
) -> tuple[User, SocialPost, Publication]:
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
        external_post_id="ext-123",
    )
    db_session.commit()
    return user, post, publication


def _seed_credential(
    db_session: Session, secret_store: LocalSecretStore, user: User, post: SocialPost
) -> CredentialReference:
    purpose = credentials.oauth_purpose(post.platform)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps({"access_token": "tok-abc", "refresh_token": "refresh-abc"}),
    )
    reference = factories.make_credential_reference(
        db_session,
        user=user,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=credentials.STATUS_VALID,
    )
    db_session.commit()
    return reference


class TestComputeEngagementRate:
    def test_ratio_of_interactions_to_impressions(self) -> None:
        snapshot = EngagementSnapshot(
            impressions=1000, likes=40, comments=5, shares=3, clicks=2
        )

        assert compute_engagement_rate(snapshot) == Decimal(50) / Decimal(1000)

    def test_missing_impressions_yields_no_rate(self) -> None:
        assert compute_engagement_rate(EngagementSnapshot(likes=10)) is None

    def test_zero_impressions_yields_no_rate(self) -> None:
        snapshot = EngagementSnapshot(impressions=0, likes=10)

        assert compute_engagement_rate(snapshot) is None

    def test_missing_interaction_fields_count_as_zero(self) -> None:
        snapshot = EngagementSnapshot(impressions=100, likes=5)

        assert compute_engagement_rate(snapshot) == Decimal(5) / Decimal(100)


class TestCollectMetrics:
    def test_creates_a_metric_from_the_snapshot(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, publication = _seed_published_post(db_session)
        _seed_credential(db_session, secret_store, user, post)
        client = RecordingEngagementMetricsClient()

        metric = collect_metrics(
            db_session,
            user,
            post,
            publication,
            client=client,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert metric.publication_id == publication.id
        assert metric.impressions == 1000
        assert metric.engagement_rate is not None
        assert client.calls == [(post.platform, "ext-123", "tok-abc")]

    def test_rejects_a_publication_that_is_not_published(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, publication = _seed_published_post(db_session)
        publication.status = PublicationStatus.PENDING
        db_session.commit()

        with pytest.raises(MetricsCollectionError):
            collect_metrics(
                db_session,
                user,
                post,
                publication,
                client=RecordingEngagementMetricsClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

    def test_publishing_someone_elses_post_raises(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        owner, post, publication = _seed_published_post(db_session)
        _seed_credential(db_session, secret_store, owner, post)
        stranger = factories.make_user(db_session)
        db_session.commit()

        with pytest.raises(ValueError):
            collect_metrics(
                db_session,
                stranger,
                post,
                publication,
                client=RecordingEngagementMetricsClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

    def test_mismatched_publication_raises(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, _publication = _seed_published_post(db_session)
        _other_user, _other_post, other_publication = _seed_published_post(db_session)

        with pytest.raises(ValueError):
            collect_metrics(
                db_session,
                user,
                post,
                other_publication,
                client=RecordingEngagementMetricsClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

    def test_credential_unavailable_propagates_without_creating_a_metric(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, publication = _seed_published_post(db_session)

        with pytest.raises(credentials.CredentialUnavailableError):
            collect_metrics(
                db_session,
                user,
                post,
                publication,
                client=RecordingEngagementMetricsClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

    def test_authentication_failure_expires_the_credential(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """Meme mecanisme partage que la publication
        (`app/services/credentials.py:call_platform_with_refresh`)."""
        user, post, publication = _seed_published_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post)
        client = FailingEngagementMetricsClient(authentication_error=True)

        with pytest.raises(credentials.PlatformAuthenticationError):
            collect_metrics(
                db_session,
                user,
                post,
                publication,
                client=client,
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_EXPIRED

    def test_transient_failure_propagates_without_touching_the_credential(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, publication = _seed_published_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post)
        client = FailingEngagementMetricsClient()

        with pytest.raises(MetricsCollectionError):
            collect_metrics(
                db_session,
                user,
                post,
                publication,
                client=client,
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID

    def test_expired_access_token_is_refreshed_and_retry_succeeds(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """Meme mecanisme partage que la publication : un 401 declenche un
        rafraichissement avant toute expiration
        (`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` §4.2.5)."""
        user, post, publication = _seed_published_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post)
        refreshed_token = f"refreshed-{post.platform.value}-refresh-abc"
        client = TokenExpiringEngagementMetricsClient(valid_token=refreshed_token)

        metric = collect_metrics(
            db_session,
            user,
            post,
            publication,
            client=client,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert metric.impressions == 1000
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID
        assert client.calls == [
            (post.platform, "ext-123", "tok-abc"),
            (post.platform, "ext-123", refreshed_token),
        ]

    def test_revoked_credential_is_not_overwritten(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post, publication = _seed_published_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post)
        reference.status = credentials.STATUS_REVOKED
        db_session.commit()
        client = FailingEngagementMetricsClient(authentication_error=True)

        with pytest.raises(credentials.CredentialUnavailableError):
            collect_metrics(
                db_session,
                user,
                post,
                publication,
                client=client,
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_REVOKED
