"""Verification minimale de l'adaptateur Anthropic reel.

Aucun test ne doit joindre le fournisseur
(`17-pratiques-ingenierie.md#interface-llm-mockable`) :
les autres tests de la suite passent exclusivement par les doublures
d'`app/services/llm_doubles.py`, ce qui signifie qu'aucun d'eux n'importe
jamais ce module. C'est exactement la situation qui a laisse passer
l'adaptateur de veille ecrit avec `httpx` au lieu de `httpx2` — un module qui
aurait fait planter la production des le premier appel, sans qu'aucun test ne
s'en apercoive. Ce fichier verifie donc, sans aucun appel reseau, que le
module s'importe et que le client s'instancie.
"""

from __future__ import annotations

import pytest

from app.services.llm import GenerationParams, LLMError, LLMMessage, MessageRole
from app.services.llm_anthropic import AnthropicLLMClient


def test_module_imports_and_client_instantiates() -> None:
    """Construire `anthropic.Anthropic(api_key=...)` ne fait aucun appel reseau."""
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee")

    assert client.provider.value == "anthropic"


def test_rejects_temperature_before_any_network_call() -> None:
    """Verifie le garde-fou sans reseau : l'echec doit survenir avant l'appel.

    Les modeles Claude actuels rejettent `temperature` avec une erreur 400
    (cf. `app/services/llm.py`, `GenerationParams`) ; si ce test contactait
    reellement l'API pour le verifier, il violerait la meme regle qu'il
    controle.
    """
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee")

    with pytest.raises(LLMError, match="temperature"):
        client.complete(
            [LLMMessage(role=MessageRole.USER, content="Bonjour")],
            model_name="claude-opus-5",
            params=GenerationParams(max_tokens=100, temperature=0.7),
        )
