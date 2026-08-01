"""Contrat de l'endpoint /health.

Ecrit avant l'implementation (TDD sur les contrats d'endpoints, cf.
specs/components/17-pratiques-ingenierie.md#perimetre-realiste-du-tdd).
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_returns_ok_when_database_is_reachable(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_unknown_route_uses_the_homogeneous_error_format(client: TestClient) -> None:
    """`11-backend-api.md#principes` : *toute* erreur suit ce format.

    Y compris celles levees par FastAPI lui-meme, pas seulement celles des
    endpoints applicatifs.
    """
    response = client.get("/route-inexistante")

    assert response.status_code == 404
    body = response.json()
    assert set(body) == {"error_code", "message"}
    assert body["error_code"] == "not_found"
