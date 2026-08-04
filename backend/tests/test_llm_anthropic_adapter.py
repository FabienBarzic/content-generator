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

Les tests de regroupement des messages `user` interceptent
`client._client.messages.create` (le point d'entree du SDK vers le reseau)
pour capturer les arguments envoyes sans jamais les emettre — ce n'est donc
pas un appel reseau, seulement une substitution locale d'attribut.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest

from app.services.llm import GenerationParams, LLMError, LLMMessage, MessageRole
from app.services.llm_anthropic import AnthropicLLMClient

_USER_ID = uuid.uuid4()


@dataclass
class _FakeTextBlock:
    type: str
    text: str


@dataclass
class _FakeUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class _FakeResponse:
    content: list[_FakeTextBlock]
    usage: _FakeUsage
    model: str


def test_module_imports_and_client_instantiates() -> None:
    """Construire `anthropic.Anthropic(api_key=...)` ne fait aucun appel reseau."""
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee", user_id=_USER_ID)

    assert client.provider.value == "anthropic"
    assert client.user_id == _USER_ID


def test_rejects_temperature_before_any_network_call() -> None:
    """Verifie le garde-fou sans reseau : l'echec doit survenir avant l'appel.

    Les modeles Claude actuels rejettent `temperature` avec une erreur 400
    (cf. `app/services/llm.py`, `GenerationParams`) ; si ce test contactait
    reellement l'API pour le verifier, il violerait la meme regle qu'il
    controle.
    """
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee", user_id=_USER_ID)

    with pytest.raises(LLMError, match="temperature"):
        client.complete(
            [LLMMessage(role=MessageRole.USER, content="Bonjour")],
            model_name="claude-opus-5",
            params=GenerationParams(max_tokens=100, temperature=0.7),
        )


def test_rejects_empty_user_content_before_any_network_call() -> None:
    """Un message uniquement `system` ne doit jamais atteindre le reseau.

    L'API Messages exige au moins un message de role `user` ; constat de
    l'audit de securite du jalon 5, avant lequel ce cas produisait un appel
    reseau voue a echouer plutot qu'un echec de validation local.
    """
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee", user_id=_USER_ID)

    with pytest.raises(LLMError, match="user"):
        client.complete(
            [LLMMessage(role=MessageRole.SYSTEM, content="Instructions seules.")],
            model_name="claude-opus-5",
            params=GenerationParams(max_tokens=100),
        )


def test_merges_consecutive_user_messages_into_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """L'API Messages exige l'alternance stricte des roles.

    Le contrat `LLMClient` n'autorise que `system`/`user`
    (`app/services/llm.py`, `MessageRole`) : plusieurs messages `user`
    consecutifs seraient rejetes par l'API si envoyes tels quels — constat de
    l'audit de securite du jalon 5. L'adaptateur doit donc les regrouper en un
    seul message.
    """
    client = AnthropicLLMClient(api_key="cle-de-test-jamais-envoyee", user_id=_USER_ID)
    captured: dict[str, object] = {}

    def fake_create(**kwargs: object) -> _FakeResponse:
        captured.update(kwargs)
        return _FakeResponse(
            content=[_FakeTextBlock(type="text", text="ok")],
            usage=_FakeUsage(input_tokens=1, output_tokens=1),
            model="claude-opus-5",
        )

    monkeypatch.setattr(client._client.messages, "create", fake_create)

    client.complete(
        [
            LLMMessage(role=MessageRole.USER, content="Premier."),
            LLMMessage(role=MessageRole.USER, content="Second."),
        ],
        model_name="claude-opus-5",
        params=GenerationParams(max_tokens=100),
    )

    assert captured["messages"] == [{"role": "user", "content": "Premier.\n\nSecond."}]
