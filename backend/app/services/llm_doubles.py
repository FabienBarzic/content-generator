"""Doubles de `LLMClient` pour le developpement et les tests.

Aucun test ne joint un fournisseur LLM reel
(`17-pratiques-ingenierie.md#interface-llm-mockable`) : rapide, deterministe,
sans cout ni dependance reseau. Meme discipline que
`app/services/search_doubles.py` pour la recherche web.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.models import LLMProvider
from app.services.llm import GenerationParams, LLMCompletion, LLMError, LLMMessage


@dataclass
class RecordingLLMClient:
    """Retourne des completions programmees et enregistre les appels recus.

    Enregistrer les appels permet d'asserter sur ce qu'un composant
    **demande** au LLM (messages assembles, modele, parametres) — pas
    seulement sur ce qu'il fait du resultat. C'est le point de verification
    central des tests d'injection de prompt : `system` doit rester du texte
    de confiance, `monitoring_signals` ne doit jamais y apparaitre.

    `user_id` est obligatoire et sans defaut : un audit de securite du
    jalon 5 a signale le risque d'un `user_id` incoherent avec le client qui
    porte effectivement le credential — l'exiger explicitement dans les tests
    evite qu'un double masque ce genre d'erreur d'assemblage.
    """

    provider = LLMProvider.ANTHROPIC

    user_id: uuid.UUID
    completions: list[LLMCompletion] = field(default_factory=list)
    calls: list[tuple[tuple[LLMMessage, ...], str, GenerationParams]] = field(
        default_factory=list
    )

    def complete(
        self,
        messages: Sequence[LLMMessage],
        *,
        model_name: str,
        params: GenerationParams,
    ) -> LLMCompletion:
        index = len(self.calls)
        self.calls.append((tuple(messages), model_name, params))
        if index < len(self.completions):
            return self.completions[index]
        return LLMCompletion(
            content="",
            input_tokens=0,
            output_tokens=0,
            model_name=model_name,
            provider=self.provider,
        )


@dataclass
class FailingLLMClient:
    """Echoue systematiquement — verifie le chemin `status = error`."""

    provider = LLMProvider.ANTHROPIC

    user_id: uuid.UUID
    message: str = "Le fournisseur a refuse l'appel."

    def complete(
        self,
        messages: Sequence[LLMMessage],
        *,
        model_name: str,
        params: GenerationParams,
    ) -> LLMCompletion:
        raise LLMError(self.message)
