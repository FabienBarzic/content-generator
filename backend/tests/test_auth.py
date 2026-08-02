"""Contrats des endpoints `/auth/*`.

Ecrits avant l'implementation (TDD sur les contrats d'endpoints,
`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`).

Le comportement specifie vient de `13-auth-multi-tenant.md` : rotation du
refresh token, cookies `httpOnly`, invalidation globale des sessions apres
reinitialisation, verrouillage progressif.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dependencies import ACCESS_TOKEN_COOKIE, REFRESH_TOKEN_COOKIE
from app.models import AuditLog, AuthSession, OneTimeToken, User
from app.services import audit

REGISTER_PAYLOAD = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}


def register(client: TestClient, **overrides: str) -> None:
    client.post("/auth/register", json={**REGISTER_PAYLOAD, **overrides})


class TestRegister:
    def test_creates_an_account(self, client: TestClient, db_session: Session) -> None:
        response = client.post("/auth/register", json=REGISTER_PAYLOAD)

        assert response.status_code == 201
        user = db_session.scalar(
            select(User).where(User.email == REGISTER_PAYLOAD["email"])
        )
        assert user is not None

    def test_never_stores_the_password_in_clear(
        self, client: TestClient, db_session: Session
    ) -> None:
        client.post("/auth/register", json=REGISTER_PAYLOAD)

        user = db_session.scalar(
            select(User).where(User.email == REGISTER_PAYLOAD["email"])
        )
        assert user is not None
        assert REGISTER_PAYLOAD["password"] not in user.password_hash
        assert user.password_hash.startswith("$argon2")

    def test_never_returns_the_password_hash(self, client: TestClient) -> None:
        response = client.post("/auth/register", json=REGISTER_PAYLOAD)

        assert "password_hash" not in response.text
        assert REGISTER_PAYLOAD["password"] not in response.text

    def test_rejects_a_duplicate_email(self, client: TestClient) -> None:
        client.post("/auth/register", json=REGISTER_PAYLOAD)

        response = client.post("/auth/register", json=REGISTER_PAYLOAD)

        assert response.status_code == 409
        assert response.json()["error_code"] == "email_already_registered"

    def test_account_starts_with_onboarding_incomplete(
        self, client: TestClient, db_session: Session
    ) -> None:
        """La thematique est choisie apres la creation de compte.

        `12-frontend-web.md#onboarding-parcours` place le choix de thematique
        en etape 1 de l'onboarding, donc apres l'inscription.
        """
        client.post("/auth/register", json=REGISTER_PAYLOAD)

        user = db_session.scalar(
            select(User).where(User.email == REGISTER_PAYLOAD["email"])
        )
        assert user is not None
        assert user.theme_label == ""


class TestLogin:
    def test_sets_httponly_session_cookies(self, client: TestClient) -> None:
        register(client)

        response = client.post("/auth/login", json=REGISTER_PAYLOAD)

        assert response.status_code == 200
        for name in (ACCESS_TOKEN_COOKIE, REFRESH_TOKEN_COOKIE):
            cookie = response.cookies.get(name)
            assert cookie is not None, f"cookie manquant : {name}"
        # `httpOnly` et `SameSite=Strict` protegent respectivement d'un vol par
        # XSS et d'une requete cross-site (`13-auth-multi-tenant.md#connexion`).
        header = response.headers.get("set-cookie", "")
        assert "httponly" in header.lower()
        assert "samesite=strict" in header.lower()

    def test_stores_only_a_hash_of_the_refresh_token(
        self, client: TestClient, db_session: Session
    ) -> None:
        register(client)

        response = client.post("/auth/login", json=REGISTER_PAYLOAD)

        refresh_token = response.cookies[REFRESH_TOKEN_COOKIE]
        stored = db_session.scalars(select(AuthSession)).all()
        assert len(stored) == 1
        assert stored[0].refresh_token_hash != refresh_token

    def test_rejects_a_wrong_password(self, client: TestClient) -> None:
        register(client)

        response = client.post(
            "/auth/login", json={**REGISTER_PAYLOAD, "password": "mauvais"}
        )

        assert response.status_code == 401

    def test_gives_the_same_answer_for_unknown_email_and_wrong_password(
        self, client: TestClient
    ) -> None:
        """Ne pas permettre d'enumerer les comptes existants."""
        register(client)

        wrong_password = client.post(
            "/auth/login", json={**REGISTER_PAYLOAD, "password": "mauvais"}
        )
        unknown_email = client.post(
            "/auth/login", json={"email": "inconnu@example.com", "password": "x"}
        )

        assert wrong_password.status_code == unknown_email.status_code == 401
        assert wrong_password.json() == unknown_email.json()

    def test_records_success_and_failure_in_the_audit_log(
        self, client: TestClient, db_session: Session
    ) -> None:
        register(client)
        client.post("/auth/login", json=REGISTER_PAYLOAD)
        client.post("/auth/login", json={**REGISTER_PAYLOAD, "password": "mauvais"})

        events = set(db_session.scalars(select(AuditLog.event_type)).all())

        assert audit.EVENT_LOGIN_SUCCESS in events
        assert audit.EVENT_LOGIN_FAILURE in events

    def test_locks_the_account_after_repeated_failures(
        self, client: TestClient
    ) -> None:
        """`13-auth-multi-tenant.md#securite-complementaire` : 5 tentatives."""
        register(client)

        for _ in range(5):
            client.post("/auth/login", json={**REGISTER_PAYLOAD, "password": "mauvais"})

        # Meme avec le bon mot de passe, le compte est temporairement verrouille.
        response = client.post("/auth/login", json=REGISTER_PAYLOAD)

        assert response.status_code == 429
        assert response.json()["error_code"] == "too_many_attempts"


class TestRefresh:
    def test_rotates_the_refresh_token(
        self, client: TestClient, db_session: Session
    ) -> None:
        """La rotation limite l'impact d'un vol de refresh token."""
        register(client)
        login = client.post("/auth/login", json=REGISTER_PAYLOAD)
        original = login.cookies[REFRESH_TOKEN_COOKIE]

        response = client.post("/auth/refresh")

        assert response.status_code == 200
        assert response.cookies[REFRESH_TOKEN_COOKIE] != original
        # L'ancienne session est revoquee, pas seulement remplacee.
        revoked = [
            s for s in db_session.scalars(select(AuthSession)).all() if s.revoked_at
        ]
        assert len(revoked) == 1

    def test_rejects_a_reused_refresh_token(self, client: TestClient) -> None:
        register(client)
        login = client.post("/auth/login", json=REGISTER_PAYLOAD)
        stolen = login.cookies[REFRESH_TOKEN_COOKIE]
        client.post("/auth/refresh")

        client.cookies.set(REFRESH_TOKEN_COOKIE, stolen)
        response = client.post("/auth/refresh")

        assert response.status_code == 401

    def test_rejects_a_missing_refresh_token(self, client: TestClient) -> None:
        response = client.post("/auth/refresh")

        assert response.status_code == 401


class TestLogout:
    def test_revokes_the_current_session(
        self, client: TestClient, db_session: Session
    ) -> None:
        register(client)
        client.post("/auth/login", json=REGISTER_PAYLOAD)

        response = client.post("/auth/logout")

        assert response.status_code == 204
        sessions = db_session.scalars(select(AuthSession)).all()
        assert all(s.revoked_at is not None for s in sessions)

    def test_requires_authentication(self, client: TestClient) -> None:
        response = client.post("/auth/logout")

        assert response.status_code == 401


class TestPasswordReset:
    def test_answers_identically_for_unknown_email(self, client: TestClient) -> None:
        """Ne pas reveler si un compte existe."""
        register(client)

        known = client.post(
            "/auth/password-reset/request", json={"email": REGISTER_PAYLOAD["email"]}
        )
        unknown = client.post(
            "/auth/password-reset/request", json={"email": "inconnu@example.com"}
        )

        assert known.status_code == unknown.status_code == 202
        assert known.json() == unknown.json()

    def test_stores_only_a_hash_of_the_reset_token(
        self,
        client: TestClient,
        db_session: Session,
        sent_emails: list[tuple[str, str, str]],
    ) -> None:
        register(client)

        client.post(
            "/auth/password-reset/request", json={"email": REGISTER_PAYLOAD["email"]}
        )

        token = db_session.scalars(select(OneTimeToken)).one()
        body = sent_emails[0][2]
        assert token.token_hash not in body
        assert token.used_at is None

    def test_resets_the_password_and_revokes_every_session(
        self,
        client: TestClient,
        db_session: Session,
        sent_emails: list[tuple[str, str, str]],
    ) -> None:
        register(client)
        client.post("/auth/login", json=REGISTER_PAYLOAD)
        client.post(
            "/auth/password-reset/request", json={"email": REGISTER_PAYLOAD["email"]}
        )
        reset_token = sent_emails[0][2].strip().split()[-1]

        response = client.post(
            "/auth/password-reset/confirm",
            json={"token": reset_token, "password": "un-nouveau-mot-de-passe"},
        )

        assert response.status_code == 204
        sessions = db_session.scalars(select(AuthSession)).all()
        assert all(s.revoked_at is not None for s in sessions)
        assert client.post("/auth/login", json=REGISTER_PAYLOAD).status_code == 401
        assert (
            client.post(
                "/auth/login",
                json={
                    "email": REGISTER_PAYLOAD["email"],
                    "password": "un-nouveau-mot-de-passe",
                },
            ).status_code
            == 200
        )

    def test_rejects_a_reused_token(
        self,
        client: TestClient,
        sent_emails: list[tuple[str, str, str]],
    ) -> None:
        """Le lien est a usage unique — c'est la raison d'etre de `used_at`."""
        register(client)
        client.post(
            "/auth/password-reset/request", json={"email": REGISTER_PAYLOAD["email"]}
        )
        reset_token = sent_emails[0][2].strip().split()[-1]
        payload = {"token": reset_token, "password": "un-nouveau-mot-de-passe"}
        client.post("/auth/password-reset/confirm", json=payload)

        response = client.post("/auth/password-reset/confirm", json=payload)

        assert response.status_code == 400

    def test_rejects_an_unknown_token(self, client: TestClient) -> None:
        """Le mot de passe doit etre valide pour exercer le bon chemin.

        Une version precedente utilisait un mot de passe de 11 caracteres : le
        400 venait de la validation Pydantic, pas du rejet du jeton, et le
        chemin `invalid_token` n'etait donc jamais couvert.
        """
        response = client.post(
            "/auth/password-reset/confirm",
            json={"token": "jeton-invente", "password": "un-mot-de-passe-valide"},
        )

        assert response.status_code == 400
        assert response.json()["error_code"] == "invalid_token"
