"""Adaptateur Anthropic de `LLMClient`.

Seul fournisseur reellement branche en v1
(`03-generation-article.md#gestion-multi-fournisseur`) : les trois autres
valeurs de l'enum `llm_provider` (OpenAI, DeepSeek, Mistral) restent non
implementees derriere l'interface, point signale explicitement plutot que
suppose.

Aucun test ne doit instancier cette classe avec une vraie cle API — les tests
utilisent les doublures de `app/services/llm_doubles.py`
(`17-pratiques-ingenierie.md#interface-llm-mockable`).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

# Import direct du SDK officiel, et non de `httpx`/`httpx2` : la dependance a
# ete ajoutee au jalon d'implementation de l'interface LLM. Le piege du jalon
# de veille (adaptateur ecrit avec `httpx` au lieu de `httpx2`, invisible tant
# qu'aucun test n'importait le module reel) ne peut pas se reproduire ici de la
# meme facon puisque le SDK gere son propre transport — mais
# `tests/test_llm_anthropic_adapter.py` verifie neanmoins que ce module
# s'importe et que le client s'instancie, pour la meme raison qui a manque
# alors : aucun autre test ne touche l'adaptateur reel.
import anthropic

from app.models import LLMProvider
from app.services.llm import (
    GenerationParams,
    LLMCompletion,
    LLMError,
    LLMMessage,
    LLMValidationError,
    format_error_message,
    split_system,
)


class AnthropicLLMClient:
    """Client Anthropic, derriere le contrat `LLMClient`.

    `user_id` identifie l'utilisateur dont le credential a servi a construire
    ce client — jamais recu en parametre libre par `call_llm`
    (`app/services/llm.py`, `LLMClient`).
    """

    provider = LLMProvider.ANTHROPIC

    def __init__(self, api_key: str, *, user_id: uuid.UUID) -> None:
        self.user_id = user_id
        self._client = anthropic.Anthropic(api_key=api_key)

    def complete(
        self,
        messages: Sequence[LLMMessage],
        *,
        model_name: str,
        params: GenerationParams,
    ) -> LLMCompletion:
        # Echec explicite plutot qu'un parametre silencieusement ignore : les
        # modeles Claude actuels (4.6 et ulterieurs) rejettent `temperature`
        # avec une erreur 400 — cf. `app/services/llm.py`, `GenerationParams`.
        # `LLMValidationError` et non `LLMError` : aucun appel n'a encore ete
        # emis, `call_llm` ne doit donc rien journaliser pour ce cas.
        if params.temperature is not None:
            raise LLMValidationError(
                "L'adaptateur Anthropic ne supporte pas le parametre "
                "'temperature' sur les modeles Claude actuels."
            )

        system_text, user_messages = split_system(messages)

        # Un seul message `user`, jamais un par element de `user_messages` :
        # l'API Messages exige une alternance stricte des roles et rejette
        # deux messages `user` consecutifs. Le contrat `LLMClient` n'expose
        # que `system`/`user` (`MessageRole`) — regrouper est donc toujours
        # correct, pas une perte d'information.
        user_content = "\n\n".join(message.content for message in user_messages)
        if not user_content.strip():
            raise LLMValidationError(
                "Aucun message utilisateur fourni : l'API Anthropic exige au "
                "moins un message de role 'user'."
            )

        # `system` omis plutot que passe vide : le SDK exige `Omit` (ou un
        # sentinel de version), pas `None`/`""`, pour signifier « absent ».
        # Construire les arguments conditionnellement evite de dependre du
        # nom exact de ce sentinel d'une version de SDK a l'autre.
        create_kwargs: dict[str, Any] = {
            "model": model_name,
            "max_tokens": params.max_tokens,
            "messages": [{"role": "user", "content": user_content}],
        }
        if system_text:
            create_kwargs["system"] = system_text

        try:
            response = self._client.messages.create(**create_kwargs)
        except anthropic.APIError as exc:
            # Base commune a `APIStatusError` (4xx/5xx) et
            # `APIConnectionError` : la distinction retry/non-retry est du
            # ressort de l'orchestration (jalon 9), pas de cette interface,
            # dont le role est de normaliser — pas de propager la hierarchie
            # d'exceptions propre au SDK. `from None` et message borne : une
            # cle API malformee peut apparaitre dans l'exception bas niveau du
            # transport HTTP, `format_error_message` ne conserve que le
            # message de l'exception Anthropic elle-meme, et `from None`
            # empeche la chaine complete (donc l'exception de transport
            # d'origine) de se retrouver dans un log applicatif.
            raise LLMError(format_error_message(exc)) from None

        content = "".join(
            block.text for block in response.content if block.type == "text"
        )

        return LLMCompletion(
            content=content,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            # Le modele effectivement servi, pas celui demande : identiques en
            # v1 (aucun fallback configure), mais c'est la valeur que
            # `llm_calls.model_name` doit refleter si cela devait diverger.
            model_name=response.model,
            provider=self.provider,
        )
