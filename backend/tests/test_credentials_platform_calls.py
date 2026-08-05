"""Tests de `credentials.call_platform_with_refresh`.

Portee : le helper partage par `app/services/publication.py` et
`app/services/metrics_collection.py` (jalon 8) pour resoudre un credential
OAuth, executer un appel de plateforme, et rafraichir/expirer selon le
resultat. Teste ici independamment de ses deux appelants.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, CredentialReference, SocialPlatform, User
from app.services import audit, credentials
from app.services.providers import OAuthTokens, StubOAuthClient
from app.services.secrets import LocalSecretStore, build_secret_name
from tests import factories

_PLATFORM = SocialPlatform.LINKEDIN


def _seed_credential(
    db_session: Session,
    secret_store: LocalSecretStore,
    *,
    refresh_token: str | None = "refresh-abc",
) -> tuple[CredentialReference, User]:
    user = factories.make_user(db_session)
    purpose = credentials.oauth_purpose(_PLATFORM)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps({"access_token": "tok-abc", "refresh_token": refresh_token}),
    )
    reference = factories.make_credential_reference(
        db_session,
        user=user,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=credentials.STATUS_VALID,
    )
    db_session.commit()
    return reference, user


class TestCallPlatformWithRefresh:
    def test_transient_refresh_failure_does_not_expire_the_credential(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        """Un echec reseau pendant le rafraichissement n'est pas un rejet
        d'authentification (audit de securite, jalon 8)."""
        reference, user = _seed_credential(db_session, secret_store)
        oauth_client = StubOAuthClient(refresh_error=ConnectionError("timeout reseau"))

        def _always_rejects(access_token: str) -> str:
            raise credentials.PlatformAuthenticationError("401")

        with pytest.raises(ConnectionError):
            credentials.call_platform_with_refresh(
                db_session,
                user,
                _PLATFORM,
                secret_store=secret_store,
                oauth_client=oauth_client,
                call=_always_rejects,
            )

        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_VALID
        assert (
            db_session.scalar(
                select(AuditLog).where(
                    AuditLog.event_type == audit.EVENT_CREDENTIAL_EXPIRED
                )
            )
            is None
        )

    def test_genuine_refresh_rejection_expires_the_credential(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        reference, user = _seed_credential(db_session, secret_store)
        oauth_client = StubOAuthClient(
            refresh_error=credentials.PlatformAuthenticationError("refresh token mort")
        )

        def _always_rejects(access_token: str) -> str:
            raise credentials.PlatformAuthenticationError("401")

        with pytest.raises(credentials.PlatformAuthenticationError):
            credentials.call_platform_with_refresh(
                db_session,
                user,
                _PLATFORM,
                secret_store=secret_store,
                oauth_client=oauth_client,
                call=_always_rejects,
            )

        db_session.refresh(reference)
        assert reference.status == credentials.STATUS_EXPIRED

    def test_access_token_is_redacted_from_a_non_authentication_failure(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        _reference, user = _seed_credential(db_session, secret_store)

        def _leaks_the_token(access_token: str) -> str:
            raise RuntimeError(f"echec pour le jeton {access_token}")

        with pytest.raises(RuntimeError) as excinfo:
            credentials.call_platform_with_refresh(
                db_session,
                user,
                _PLATFORM,
                secret_store=secret_store,
                oauth_client=StubOAuthClient(),
                call=_leaks_the_token,
            )

        assert "tok-abc" not in str(excinfo.value)

    def test_refresh_response_without_a_new_refresh_token_keeps_the_old_one(
        self, db_session: Session, secret_store: LocalSecretStore
    ) -> None:
        reference, user = _seed_credential(db_session, secret_store)

        class _NoRefreshTokenOAuthClient(StubOAuthClient):
            def refresh(
                self, platform: SocialPlatform, tokens: OAuthTokens
            ) -> OAuthTokens:
                return OAuthTokens(access_token="fresh-token", refresh_token=None)

        calls: list[str] = []

        def _call(access_token: str) -> str:
            calls.append(access_token)
            if access_token == "tok-abc":
                raise credentials.PlatformAuthenticationError("401")
            return "ok"

        credentials.call_platform_with_refresh(
            db_session,
            user,
            _PLATFORM,
            secret_store=secret_store,
            oauth_client=_NoRefreshTokenOAuthClient(),
            call=_call,
        )

        stored = json.loads(secret_store.read(reference.secret_manager_ref))
        assert stored["refresh_token"] == "refresh-abc"
