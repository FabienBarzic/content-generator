"""Tests d'isolation multi-tenant — categorie dediee.

`17-pratiques-ingenierie.md#tests-d-isolation-multi-tenant` demande une
categorie **distincte des tests fonctionnels classiques** : ces tests ne
verifient pas qu'une fonctionnalite marche, mais qu'aucun chemin ne permet a un
utilisateur d'atteindre les donnees d'un autre. C'est la verification
automatisee du risque « fuite de donnees cross-tenant » de
`16-securite-transverse.md#synthese-des-risques-et-mitigations`, plutot qu'une
confiance dans la revue de code.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dependencies import ACCESS_TOKEN_COOKIE
from app.models import AuditLog, CredentialReference, User
from app.services import audit

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}
BOB = {"email": "bob@example.com", "password": "un-autre-mot-de-passe"}

LLM_CREDENTIAL = {
    "provider": "anthropic",
    "api_key": "sk-ant-cle-de-test",
    "model_name": "claude-sonnet-5",
}


def signup_and_login(client: TestClient, credentials: dict[str, str]) -> None:
    client.post("/auth/register", json=credentials)
    client.post("/auth/login", json=credentials)


class TestUserIdIsNeverTakenFromTheClient:
    """`13-auth-multi-tenant.md#isolation-multi-tenant`, principe non negociable.

    Le `user_id` se resout **exclusivement** depuis le claim du JWT verifie.
    """

    def test_a_user_id_in_the_body_is_ignored(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        bob = db_session.scalar(select(User).where(User.email == BOB["email"]))
        assert bob is None  # Bob n'existe pas encore

        client.post("/auth/register", json=BOB)
        bob = db_session.scalar(select(User).where(User.email == BOB["email"]))
        assert bob is not None

        # Alice tente d'attribuer un credential a Bob en le nommant dans le corps.
        response = client.post(
            "/credentials/llm", json={**LLM_CREDENTIAL, "user_id": str(bob.id)}
        )

        assert response.status_code == 201
        created = db_session.scalars(select(CredentialReference)).all()
        assert len(created) == 1
        # Le credential appartient a Alice, l'emettrice du jeton — pas a Bob.
        assert created[0].user_id != bob.id

    def test_no_endpoint_is_reachable_without_a_verified_token(
        self, client: TestClient
    ) -> None:
        for method, path in [
            ("get", "/credentials"),
            ("post", "/credentials/llm"),
            ("post", "/auth/logout"),
            ("delete", "/me"),
        ]:
            response = getattr(client, method)(path)
            assert response.status_code == 401, f"{method.upper()} {path}"

    def test_a_forged_token_is_rejected(self, client: TestClient) -> None:
        """Un jeton non signe par le backend ne doit jamais etre accepte."""
        signup_and_login(client, ALICE)
        client.cookies.set(ACCESS_TOKEN_COOKIE, "jeton.completement.invente")

        response = client.get("/credentials")

        assert response.status_code == 401


class TestCrossTenantAccess:
    def test_a_user_cannot_see_another_users_credentials(
        self, client: TestClient
    ) -> None:
        signup_and_login(client, ALICE)
        client.post("/credentials/llm", json=LLM_CREDENTIAL)
        client.post("/auth/logout")

        signup_and_login(client, BOB)
        response = client.get("/credentials")

        assert response.status_code == 200
        assert response.json() == []

    def test_revoking_another_users_credential_returns_404_not_403(
        self, client: TestClient, db_session: Session
    ) -> None:
        """404 et non 403.

        `11-backend-api.md#application-de-la-dependance-d-authentification` :
        repondre 403 confirmerait a un tiers que la ressource existe.
        """
        signup_and_login(client, ALICE)
        client.post("/credentials/llm", json=LLM_CREDENTIAL)
        alice_credential = db_session.scalars(select(CredentialReference)).one()
        client.post("/auth/logout")

        signup_and_login(client, BOB)
        response = client.delete(f"/credentials/{alice_credential.id}")

        assert response.status_code == 404
        db_session.refresh(alice_credential)
        assert alice_credential.status == "valid"


class TestSecretsNeverLeak:
    """`14-configuration-secrets.md#principes` : aucune valeur de secret en base."""

    def test_the_api_key_is_never_persisted_in_the_database(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)

        client.post("/credentials/llm", json=LLM_CREDENTIAL)

        reference = db_session.scalars(select(CredentialReference)).one()
        assert LLM_CREDENTIAL["api_key"] not in reference.secret_manager_ref
        # La reference suit la convention `user/{user_id}/{purpose}`.
        assert reference.secret_manager_ref.startswith("user/")
        assert reference.secret_manager_ref.endswith("/llm_anthropic")

    def test_the_api_key_is_never_returned_by_the_api(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        created = client.post("/credentials/llm", json=LLM_CREDENTIAL)
        listed = client.get("/credentials")

        assert LLM_CREDENTIAL["api_key"] not in created.text
        assert LLM_CREDENTIAL["api_key"] not in listed.text

    def test_the_audit_log_never_contains_a_secret(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        client.post("/credentials/llm", json=LLM_CREDENTIAL)

        entries = db_session.scalars(select(AuditLog)).all()

        assert entries
        for entry in entries:
            assert LLM_CREDENTIAL["api_key"] not in (entry.event_metadata or "")
            assert ALICE["password"] not in (entry.event_metadata or "")


class TestOAuthStateIsSingleUse:
    """`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x`.

    Le `state` est la seule protection contre une CSRF sur ce flow ; sa
    verification stricte est explicitement non negociable.
    """

    def _start(self, client: TestClient) -> str:
        response = client.post("/credentials/oauth/linkedin/start")
        assert response.status_code == 200
        url = response.json()["authorization_url"]
        return url.split("state=")[1].split("&")[0]

    def test_a_valid_state_is_accepted_once(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)
        state = self._start(client)

        response = client.get(
            "/credentials/oauth/linkedin/callback",
            params={"code": "code-autorisation", "state": state},
            follow_redirects=False,
        )

        # Redirige vers l'ecran Parametres du frontend plutot que de renvoyer
        # le credential en JSON (jalon 10) : ce callback n'est jamais atteint
        # par un `fetch`, seulement par une redirection de navigateur.
        assert response.status_code == 303
        assert response.headers["location"].endswith(
            "/settings?oauth_connected=linkedin"
        )

    def test_a_replayed_state_is_rejected_and_audited(
        self, client: TestClient, db_session: Session
    ) -> None:
        signup_and_login(client, ALICE)
        state = self._start(client)
        params = {"code": "code-autorisation", "state": state}
        client.get(
            "/credentials/oauth/linkedin/callback",
            params=params,
            follow_redirects=False,
        )

        response = client.get("/credentials/oauth/linkedin/callback", params=params)

        assert response.status_code == 400
        assert response.json()["error_code"] == "invalid_oauth_state"
        events = set(db_session.scalars(select(AuditLog.event_type)).all())
        assert audit.EVENT_OAUTH_CALLBACK_REJECTED in events

    def test_an_unknown_state_is_rejected(self, client: TestClient) -> None:
        signup_and_login(client, ALICE)

        response = client.get(
            "/credentials/oauth/linkedin/callback",
            params={"code": "code", "state": "state-invente"},
        )

        assert response.status_code == 400

    def test_a_state_issued_for_another_platform_is_rejected(
        self, client: TestClient
    ) -> None:
        """Un `state` LinkedIn ne doit pas autoriser un callback Twitter."""
        signup_and_login(client, ALICE)
        state = self._start(client)

        response = client.get(
            "/credentials/oauth/twitter/callback",
            params={"code": "code", "state": state},
        )

        assert response.status_code == 400
