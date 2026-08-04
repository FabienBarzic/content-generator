"""Contrat de l'interface d'abstraction LLM (`app/services/llm.py`).

`03-generation-article.md#interface-d-abstraction-llm`.
"""

from __future__ import annotations

from app.models import LLMProvider
from app.services.llm import (
    GenerationParams,
    LLMCompletion,
    LLMMessage,
    MessageRole,
    split_system,
)


class TestSplitSystem:
    def test_concatenates_multiple_system_messages(self) -> None:
        messages = [
            LLMMessage(role=MessageRole.SYSTEM, content="Regle 1."),
            LLMMessage(role=MessageRole.USER, content="Angle du run."),
            LLMMessage(role=MessageRole.SYSTEM, content="Regle 2."),
        ]

        system_text, remaining = split_system(messages)

        assert system_text == "Regle 1.\n\nRegle 2."
        assert remaining == [messages[1]]

    def test_empty_system_text_when_no_system_message(self) -> None:
        messages = [LLMMessage(role=MessageRole.USER, content="Angle du run.")]

        system_text, remaining = split_system(messages)

        assert system_text == ""
        assert remaining == messages


class TestLLMCompletion:
    def test_total_tokens_sums_input_and_output(self) -> None:
        completion = LLMCompletion(
            content="Un article.",
            input_tokens=120,
            output_tokens=430,
            model_name="claude-opus-5",
            provider=LLMProvider.ANTHROPIC,
        )

        assert completion.total_tokens == 550


def test_generation_params_temperature_defaults_to_none() -> None:
    """Absent par defaut : aucun appelant ne doit devoir le fournir."""
    params = GenerationParams(max_tokens=1000)

    assert params.temperature is None
