"""Regressions des correctifs issus de l'audit de securite du jalon 2.

Un correctif sans test qui echoue en son absence n'est pas un correctif : c'est
une intention. Chaque test ci-dessous cible un constat precis de l'audit.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import FORBIDDEN_JWT_SECRETS, Settings
from app.models import AuditLog, CredentialReference, OneTimeToken, User
from app.services import audit
from app.services.providers import StubOAuthClient
from app.services.secrets import LocalSecretStore

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


class TestI4EmailIsCaseInsensitive:
    """I4 — `Alice@` et `alice@` designaient deux comptes distincts."""

    def test_registering_a_case_variant_is_rejected(self, client: TestClient) -> None:
        client.post("/auth/register", json=ALICE)

        response = client.post(
            "/auth/register", json={**ALICE, "email": "ALICE@example.com"}
        )

        assert response.status_code == 409

    def test_login_accepts_a_case_variant(self, client: TestClient) -> None:
        client.post("/auth/register", json=ALICE)

        response = client.post(
            "/auth/login", json={**ALICE, "email": "Alice@Example.COM"}
        )

        assert response.status_code == 200

    def test_the_stored_email_is_normalized(
        self, client: TestClient, db_session: Session
    ) -> None:
        client.post("/auth/register", json={**ALICE, "email": "ALICE@Example.com"})

        user = db_session.scalars(select(User)).one()
        assert user.email == "alice@example.com"


class TestI6WeakJWTSecretsAreRejected:
    """I6 — le placeholder de `.env.example` passait le controle de longueur."""

    @pytest.mark.parametrize("secret", sorted(FORBIDDEN_JWT_SECRETS))
    def test_the_example_value_is_refused(self, secret: str) -> None:
        """Peu importe lequel des deux controles rejette.

        Le placeholder historique fait 27 octets et tombe sur le controle de
        longueur ; le nouveau est assez long et tombe sur la liste de valeurs
        interdites. Ce qui compte est qu'aucun ne demarre.
        """
        with pytest.raises(ValueError, match="JWT_SECRET"):
            Settings(
                database_url="postgresql://u:p@localhost:5432/db",
                jwt_secret=secret,
            )

    def test_a_long_placeholder_is_refused_as_an_example_value(self) -> None:
        """Le cas reellement nouveau : long mais publiquement connu."""
        with pytest.raises(ValueError, match="valeur d'exemple"):
            Settings(
                database_url="postgresql://u:p@localhost:5432/db",
                jwt_secret="remplacer-par-une-valeur-aleatoire-de-32-octets-minimum",
            )

    def test_a_short_secret_is_refused(self) -> None:
        with pytest.raises(ValueError, match="au moins 32 octets"):
            Settings(
                database_url="postgresql://u:p@localhost:5432/db",
                jwt_secret="trop-court",
            )


class TestI5TestDoublesAreRefusedOutsideDevelopment:
    """I5 — les doublures etaient les dependances par defaut en production."""

    def test_production_does_not_allow_doubles(self) -> None:
        settings = Settings(
            app_env="production",
            database_url="postgresql://u:p@localhost:5432/db",
            jwt_secret="une-cle-suffisamment-longue-pour-hs256-et-plus",
        )

        assert settings.allows_test_doubles is False
        assert settings.cookies_require_https is True


class TestI7RevocationFailureIsNotSilent:
    """I7 — un secret illisible faisait sauter la revocation cote plateforme."""

    def test_an_unreadable_secret_blocks_the_revocation(
        self,
        client: TestClient,
        db_session: Session,
        secret_store: LocalSecretStore,
        oauth_client: StubOAuthClient,
    ) -> None:
        signup_and_login(client, ALICE)
        start = client.post("/credentials/oauth/linkedin/start")
        state = start.json()["authorization_url"].split("state=")[1].split("&")[0]
        client.get(
            "/credentials/oauth/linkedin/callback",
            params={"code": "code", "state": state},
            follow_redirects=False,
        )
        reference = db_session.scalars(select(CredentialReference)).one()
        # Le secret devient illisible, comme si Secret Manager etait indisponible.
        secret_store.delete(reference.secret_manager_ref)

        response = client.delete(f"/credentials/{reference.id}")

        assert response.status_code == 502
        assert response.json()["error_code"] == "revocation_failed"
        assert oauth_client.revoked == []
        # La reference reste intacte : une nouvelle tentative doit rester possible.
        db_session.expire_all()
        assert db_session.scalars(select(CredentialReference)).one().status == "valid"
        events = set(db_session.scalars(select(AuditLog.event_type)).all())
        assert audit.EVENT_CREDENTIAL_REVOCATION_FAILED in events


class TestM9AccountDeletionRequiresReauthentication:
    """M9 — une action irreversible ne doit pas dependre du seul cookie."""

    def test_a_wrong_password_blocks_the_deletion(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)

        response = client.request("DELETE", "/me", json={"password": "pas-le-bon"})

        assert response.status_code == 403
        assert db_session.scalars(select(User)).one() is not None


class TestM10OtherResetTokensAreInvalidated:
    """M10 — les demandes en vol restaient valides une heure de plus."""

    def test_a_pending_reset_token_is_consumed_by_another_reset(
        self,
        client: TestClient,
        db_session: Session,
        sent_emails: list[tuple[str, str, str]],
    ) -> None:
        client.post("/auth/register", json=ALICE)
        client.post("/auth/password-reset/request", json={"email": ALICE["email"]})
        client.post("/auth/password-reset/request", json={"email": ALICE["email"]})
        first_token = sent_emails[0][2].strip().split()[-1]
        second_token = sent_emails[1][2].strip().split()[-1]

        client.post(
            "/auth/password-reset/confirm",
            json={"token": second_token, "password": "un-nouveau-mot-de-passe"},
        )

        # Le premier lien, encore dans la boite mail, ne doit plus fonctionner.
        response = client.post(
            "/auth/password-reset/confirm",
            json={"token": first_token, "password": "encore-un-autre-passe"},
        )
        assert response.status_code == 400
        db_session.expire_all()
        assert all(
            t.used_at is not None for t in db_session.scalars(select(OneTimeToken))
        )
