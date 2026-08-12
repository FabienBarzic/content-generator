"""Suppression de compte et purge RGPD.

`13-auth-multi-tenant.md#deconnexion-revocation` exige ce mecanisme des la v1.
Ces tests verifient qu'il purge reellement les deux magasins — base applicative
**et** magasin de secrets — et qu'il revoque les jetons cote plateforme.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, AuthSession, CredentialReference, User
from app.services import audit
from app.services.providers import StubOAuthClient
from app.services.secrets import LocalSecretStore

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


def test_deletes_the_account_and_its_sessions(
    client: TestClient, db_session: Session
) -> None:
    signup_and_login(client, ALICE)

    response = client.request("DELETE", "/me", json={"password": ALICE["password"]})

    assert response.status_code == 204
    assert db_session.scalar(select(User).where(User.email == ALICE["email"])) is None
    assert db_session.scalars(select(AuthSession)).all() == []


def test_purges_the_secret_store_not_only_the_database(
    client: TestClient, db_session: Session, secret_store: LocalSecretStore
) -> None:
    """Oublier le magasin de secrets laisserait des jetons actifs orphelins."""
    signup_and_login(client, ALICE)
    client.post("/credentials/llm", json=LLM_CREDENTIAL)
    reference = db_session.scalars(select(CredentialReference)).one()
    stored_ref = reference.secret_manager_ref
    assert secret_store.read(stored_ref) == LLM_CREDENTIAL["api_key"]

    client.request("DELETE", "/me", json={"password": ALICE["password"]})

    assert db_session.scalars(select(CredentialReference)).all() == []
    assert stored_ref not in secret_store._secrets


def test_revokes_oauth_tokens_with_the_platform(
    client: TestClient, oauth_client: StubOAuthClient
) -> None:
    """`14-configuration-secrets.md#revocation-manuelle`.

    Le statut en base ne suffit pas : sans appel a la plateforme, le jeton
    reste utilisable cote fournisseur.
    """
    signup_and_login(client, ALICE)
    start = client.post("/credentials/oauth/linkedin/start")
    state = start.json()["authorization_url"].split("state=")[1].split("&")[0]
    client.get(
        "/credentials/oauth/linkedin/callback",
        params={"code": "code-autorisation", "state": state},
        follow_redirects=False,
    )

    client.request("DELETE", "/me", json={"password": ALICE["password"]})

    assert len(oauth_client.revoked) == 1
    platform, tokens = oauth_client.revoked[0]
    assert platform.value == "linkedin"
    assert tokens.access_token


def test_keeps_the_audit_trail_but_detaches_it_from_the_account(
    client: TestClient, db_session: Session
) -> None:
    """`audit_log.user_id` est nullable exactement pour ce cas.

    La trace de securite doit survivre a la suppression du compte sans
    continuer a le referencer.
    """
    signup_and_login(client, ALICE)

    client.request("DELETE", "/me", json={"password": ALICE["password"]})

    entries = db_session.scalars(select(AuditLog)).all()
    assert entries
    assert all(entry.user_id is None for entry in entries)
    assert audit.EVENT_ACCOUNT_DELETED in {entry.event_type for entry in entries}


def test_does_not_touch_another_users_data(
    client: TestClient, db_session: Session
) -> None:
    signup_and_login(client, BOB)
    client.post("/credentials/llm", json=LLM_CREDENTIAL)
    client.post("/auth/logout")

    signup_and_login(client, ALICE)
    client.request("DELETE", "/me", json={"password": ALICE["password"]})

    bob = db_session.scalar(select(User).where(User.email == BOB["email"]))
    assert bob is not None
    remaining = db_session.scalars(select(CredentialReference)).all()
    assert len(remaining) == 1
    assert remaining[0].user_id == bob.id
