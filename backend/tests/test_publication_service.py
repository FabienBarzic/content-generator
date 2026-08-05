"""Tests du service de publication (`06-publication-api.md`).

Portee : `create_pending_publication` (etapes 1-3) et `attempt_publication`
(etapes 4-6, executee ici directement — l'orchestration qui l'invoquera en
production n'existe pas encore, `10-orchestration-jobs.md`).
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    AuditLog,
    ContentStatus,
    CredentialReference,
    PublicationStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import audit, credentials
from app.services.providers import StubOAuthClient
from app.services.publication import attempt_publication, create_pending_publication
from app.services.publication_doubles import (
    FailingSocialPublisherClient,
    RecordingSocialPublisherClient,
    TokenExpiringSocialPublisherClient,
)
from app.services.secrets import LocalSecretStore, build_secret_name
from tests import factories


def _seed_post(
    db_session: Session, *, post_status: ContentStatus = ContentStatus.APPROVED
) -> tuple[User, SocialPost]:
    user = factories.make_user(db_session)
    article = factories.make_article(
        db_session, user=user, status=ContentStatus.APPROVED
    )
    post = factories.make_social_post(db_session, article=article, status=post_status)
    db_session.commit()
    return user, post


def _seed_credential(
    db_session: Session,
    secret_store: LocalSecretStore,
    user: User,
    platform: SocialPlatform,
    *,
    refresh_token: str | None = "refresh-abc",
    status: str = "valid",
) -> CredentialReference:
    purpose = credentials.oauth_purpose(platform)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps({"access_token": "tok-abc", "refresh_token": refresh_token}),
    )
    reference = factories.make_credential_reference(
        db_session,
        user=user,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=status,
    )
    db_session.commit()
    return reference


class TestCreatePendingPublication:
    def test_creates_a_pending_publication_for_an_approved_post(
        self, db_session: Session
    ) -> None:
        _user, post = _seed_post(db_session)

        publication = create_pending_publication(db_session, post)

        assert publication.status == PublicationStatus.PENDING
        assert publication.social_post_id == post.id

    def test_rejects_a_post_that_is_not_approved(self, db_session: Session) -> None:
        _user, post = _seed_post(db_session, post_status=ContentStatus.DRAFT)

        with pytest.raises(ApiError) as excinfo:
            create_pending_publication(db_session, post)

        assert excinfo.value.status_code == 409
        assert excinfo.value.error_code == "social_post_not_approved"

    def test_second_publication_for_the_same_post_is_rejected(
        self, db_session: Session
    ) -> None:
        """Idempotence portee par `uq_publications_social_post_id` (`0007`)."""
        _user, post = _seed_post(db_session)
        create_pending_publication(db_session, post)
        db_session.commit()

        with pytest.raises(ApiError) as excinfo:
            create_pending_publication(db_session, post)

        assert excinfo.value.status_code == 409
        assert excinfo.value.error_code == "publication_already_exists"


class TestAttemptPublication:
    def test_successful_publication_records_the_external_id(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.PUBLISHED
        assert result.external_post_id is not None
        assert result.published_at is not None
        assert publisher.calls == [(post.platform, post.content, "tok-abc")]

    def test_revalidates_approval_status_at_execution_time(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """Defense en profondeur : le post a pu changer d'etat entre-temps."""
        user, post = _seed_post(db_session)
        publication = create_pending_publication(db_session, post)
        post.status = ContentStatus.REJECTED
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        assert publisher.calls == []

    def test_transient_failure_leaves_the_credential_untouched(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = FailingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        assert result.error_message is not None
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID

    def test_authentication_failure_expires_the_credential_after_failed_refresh(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """401 persistant meme apres rafraichissement : credential `expired`
        (`06-publication-api.md#gestion-des-erreurs-et-retry`)."""
        user, post = _seed_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = FailingSocialPublisherClient(authentication_error=True)

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_EXPIRED
        entry = db_session.scalar(
            select(AuditLog).where(
                AuditLog.event_type == audit.EVENT_CREDENTIAL_EXPIRED
            )
        )
        assert entry is not None
        assert entry.user_id == user.id

    def test_expired_access_token_is_refreshed_and_retry_succeeds(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` §4.2.5 :
        rafraichir avant d'expirer, pas expirer au premier 401."""
        user, post = _seed_post(db_session)
        reference = _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        refreshed_token = f"refreshed-{post.platform.value}-refresh-abc"
        publisher = TokenExpiringSocialPublisherClient(valid_token=refreshed_token)

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.PUBLISHED
        assert result.external_post_id is not None
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID
        assert publisher.calls == [
            (post.platform, post.content, "tok-abc"),
            (post.platform, post.content, refreshed_token),
        ]

    def test_missing_refresh_token_expires_credential_immediately(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        reference = _seed_credential(
            db_session, secret_store, user, post.platform, refresh_token=None
        )
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = FailingSocialPublisherClient(authentication_error=True)

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_EXPIRED

    def test_no_credential_is_failed_without_calling_the_platform(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        assert publisher.calls == []

    def test_unreadable_secret_fails_without_touching_the_credential(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """Panne du magasin de secrets != rejet de la plateforme (H-2,
        audit de securite jalon 7) : ne doit pas marquer `expired`."""
        user, post = _seed_post(db_session)
        reference = factories.make_credential_reference(
            db_session,
            user=user,
            purpose=credentials.oauth_purpose(post.platform),
            secret_manager_ref="jamais-ecrit",
            status=credentials.STATUS_VALID,
        )
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        assert publisher.calls == []
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID

    def test_revoked_credential_is_not_overwritten(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        reference = _seed_credential(
            db_session,
            secret_store,
            user,
            post.platform,
            status=credentials.STATUS_REVOKED,
        )
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_REVOKED

    def test_platform_error_message_is_stripped_of_the_access_token(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """B-1 (audit de securite jalon 7) : un message d'erreur de plateforme
        ne doit jamais faire fuiter le jeton utilise pour l'appel."""
        user, post = _seed_post(db_session)
        _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        publisher = FailingSocialPublisherClient(message="401 for token tok-abc")

        result = attempt_publication(
            db_session,
            user,
            post,
            publication,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
        )

        assert result.status == PublicationStatus.FAILED
        assert result.error_message is not None
        assert "tok-abc" not in result.error_message

    def test_publishing_someone_elses_post_raises(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """H-1 (audit de securite jalon 7) : garde d'appartenance, meme sans
        routeur HTTP pour la garantir en amont."""
        owner, post = _seed_post(db_session)
        _seed_credential(db_session, secret_store, owner, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        stranger = factories.make_user(db_session)
        db_session.commit()

        with pytest.raises(ValueError):
            attempt_publication(
                db_session,
                stranger,
                post,
                publication,
                publisher=RecordingSocialPublisherClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )

    def test_mismatched_publication_raises(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        user, post = _seed_post(db_session)
        _seed_credential(db_session, secret_store, user, post.platform)
        publication = create_pending_publication(db_session, post)
        db_session.commit()
        _other_user, other_post = _seed_post(db_session)
        other_publication = create_pending_publication(db_session, other_post)
        db_session.commit()

        with pytest.raises(ValueError):
            attempt_publication(
                db_session,
                user,
                post,
                other_publication,
                publisher=RecordingSocialPublisherClient(),
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
            )
        # Contre-epreuve : le couple correct fonctionne toujours.
        assert publication.social_post_id == post.id
