"""`force_real_llm` / `force_real_search` (`app/config.py`).

Deux flags d'echappement independants, permettant de forcer ponctuellement un
vrai appel LLM et/ou recherche web depuis `dispatch()` en `local` — sans
jamais s'activer ailleurs, meme si la variable etait positionnee par erreur
(contrainte `17-pratiques-ingenierie.md#interface-llm-mockable`).
"""

from __future__ import annotations

import pytest

from app.config import Settings, get_settings
from app.services import dispatch_fixtures
from app.services.search_doubles import RecordingWebSearchClient
from app.services.search_tavily import TavilyWebSearchClient


def _settings(**overrides: object) -> Settings:
    base = get_settings()
    fields: dict[str, object] = {
        "app_env": base.app_env,
        "database_url": base.database_url,
        "jwt_secret": base.jwt_secret,
    }
    fields.update(overrides)
    return Settings(**fields)  # type: ignore[arg-type]


class TestForceRealSearch:
    def test_defaults_to_the_double_in_local(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            dispatch_fixtures, "get_settings", lambda: _settings(app_env="local")
        )

        client = dispatch_fixtures.get_run_search_client()

        assert isinstance(client, RecordingWebSearchClient)

    def test_force_real_search_switches_to_the_real_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            dispatch_fixtures,
            "get_settings",
            lambda: _settings(app_env="local", force_real_search=True),
        )

        client = dispatch_fixtures.get_run_search_client()

        assert isinstance(client, TavilyWebSearchClient)

    def test_force_real_search_has_no_effect_outside_local(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Meme positionnee, la variable ne doit jamais s'appliquer en `ci`/`test`
        — la doublure y reste obligatoire (aucun appel reseau reel dans les
        tests)."""
        monkeypatch.setattr(
            dispatch_fixtures,
            "get_settings",
            lambda: _settings(app_env="test", force_real_search=True),
        )

        client = dispatch_fixtures.get_run_search_client()

        assert isinstance(client, RecordingWebSearchClient)


class TestForceRealLlm:
    def test_defaults_to_the_double_in_local(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = _settings(app_env="local")
        monkeypatch.setattr(dispatch_fixtures, "get_settings", lambda: settings)

        resolver = dispatch_fixtures.get_run_provider_resolver(secret_store=None)  # type: ignore[arg-type]

        assert resolver is dispatch_fixtures._resolve_double_provider

    def test_force_real_llm_switches_to_the_real_resolver(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = _settings(app_env="local", force_real_llm=True)
        monkeypatch.setattr(dispatch_fixtures, "get_settings", lambda: settings)

        resolver = dispatch_fixtures.get_run_provider_resolver(secret_store=None)  # type: ignore[arg-type]

        assert resolver is not dispatch_fixtures._resolve_double_provider

    def test_force_real_llm_has_no_effect_outside_local(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings = _settings(app_env="test", force_real_llm=True)
        monkeypatch.setattr(dispatch_fixtures, "get_settings", lambda: settings)

        resolver = dispatch_fixtures.get_run_provider_resolver(secret_store=None)  # type: ignore[arg-type]

        assert resolver is dispatch_fixtures._resolve_double_provider
