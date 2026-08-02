"""Semantique transactionnelle des requetes.

Ces tests existent parce que le jalon 2 a livre un backend qui ne committait
**rien** : `get_session` fermait la session sans commit, et l'ancien harnais
injectait la session du test dans l'application, si bien que 61 tests passaient
alors qu'aucune ecriture ne survivait a une requete en production (defaut C1 de
l'audit de securite).

Ils verifient donc ce qu'aucun test fonctionnel ne verifiait : qu'une ecriture
franchit reellement la frontiere de la requete. Les cas les plus importants
sont ceux des **chemins d'erreur** — compteur de tentatives et journal d'audit
doivent survivre a une reponse 4xx, alors que le rollback de `get_session` les
effacerait s'ils n'etaient pas committes explicitement.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models import AuditLog, AuthSession, RateLimitCounter, User
from app.services import audit

ALICE = {"email": "alice@example.com", "password": "un-mot-de-passe-solide"}


def fresh_session(engine: Engine) -> Session:
    """Session neuve, sans lien avec celles ouvertes par l'application.

    Une lecture faite ici ne peut voir que des donnees reellement committees.
    """
    return sessionmaker(bind=engine, expire_on_commit=False)()


class TestSuccessfulRequestsPersist:
    def test_a_registered_account_survives_the_request(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        client.post("/auth/register", json=ALICE)

        with fresh_session(test_engine) as session:
            assert (
                session.scalar(select(User).where(User.email == ALICE["email"]))
                is not None
            )

    def test_a_session_opened_by_login_survives_the_request(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        client.post("/auth/register", json=ALICE)
        client.post("/auth/login", json=ALICE)

        with fresh_session(test_engine) as session:
            assert session.scalar(select(func.count()).select_from(AuthSession)) == 1


class TestFailedRequestsStillPersistSecurityWrites:
    """Le cas que `get_session` seul ne peut pas couvrir.

    Une exception declenche le rollback : ces ecritures doivent donc committer
    avant de lever, sinon le verrouillage brute-force ne compte jamais au-dela
    de un et les tentatives ne laissent aucune trace.
    """

    def test_a_failed_login_increments_a_persisted_counter(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        client.post("/auth/register", json=ALICE)

        client.post("/auth/login", json={**ALICE, "password": "mauvais"})
        client.post("/auth/login", json={**ALICE, "password": "mauvais"})

        with fresh_session(test_engine) as session:
            # Filtre sur la cle de verrouillage : depuis l'ajout du rate
            # limiting general, la table porte aussi un compteur par requete,
            # qu'une somme globale melangerait a celui des echecs.
            total = session.scalar(
                select(func.sum(RateLimitCounter.count)).where(
                    RateLimitCounter.key == f"login:{ALICE['email']}"
                )
            )
        assert total == 2, "le compteur d'echecs n'a pas survecu a la reponse 401"

    def test_a_failed_login_leaves_an_audit_trail(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        client.post("/auth/register", json=ALICE)

        client.post("/auth/login", json={**ALICE, "password": "mauvais"})

        with fresh_session(test_engine) as session:
            events = set(session.scalars(select(AuditLog.event_type)).all())
        assert audit.EVENT_LOGIN_FAILURE in events

    def test_a_rejected_oauth_callback_leaves_an_audit_trail(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        """Une tentative de CSRF doit rester tracee malgre la reponse 400."""
        client.post("/auth/register", json=ALICE)
        client.post("/auth/login", json=ALICE)

        response = client.get(
            "/credentials/oauth/linkedin/callback",
            params={"code": "code", "state": "state-invente"},
        )

        assert response.status_code == 400
        with fresh_session(test_engine) as session:
            events = set(session.scalars(select(AuditLog.event_type)).all())
        assert audit.EVENT_OAUTH_CALLBACK_REJECTED in events

    def test_the_lockout_actually_triggers_across_requests(
        self, client: TestClient
    ) -> None:
        """Verrouillage de bout en bout, requete par requete.

        C'est la verification qui manquait : le test fonctionnel equivalent
        passait grace au compteur non committe partage par le harnais.
        """
        client.post("/auth/register", json=ALICE)

        for _ in range(5):
            client.post("/auth/login", json={**ALICE, "password": "mauvais"})

        assert client.post("/auth/login", json=ALICE).status_code == 429


class TestRollbackOnFailure:
    def test_a_rejected_request_leaves_no_partial_write(
        self, client: TestClient, test_engine: Engine
    ) -> None:
        """Un email deja pris doit annuler la creation, pas la laisser a moitie."""
        client.post("/auth/register", json=ALICE)

        response = client.post("/auth/register", json=ALICE)

        assert response.status_code == 409
        with fresh_session(test_engine) as session:
            count = session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.email == ALICE["email"])
            )
        assert count == 1
