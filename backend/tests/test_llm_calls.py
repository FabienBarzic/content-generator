"""Journalisation `llm_calls` (`app/services/llm_calls.py`).

`09-stockage.md`, table `llm_calls` : un enregistrement par appel effectif,
y compris en echec.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Component, LLMCall, LLMProvider
from app.services import llm_calls
from app.services.llm import (
    GenerationParams,
    LLMCompletion,
    LLMError,
    LLMMessage,
    MessageRole,
)
from app.services.llm_doubles import FailingLLMClient, RecordingLLMClient
from tests import factories

_MESSAGES = [
    LLMMessage(role=MessageRole.SYSTEM, content="Tu es un redacteur."),
    LLMMessage(role=MessageRole.USER, content="Redige un article sur l'IA."),
]
_PARAMS = GenerationParams(max_tokens=1000)


def test_success_journals_tokens_provider_and_cost(db_session: Session) -> None:
    user = factories.make_user(db_session)
    client = RecordingLLMClient(
        completions=[
            LLMCompletion(
                content="Un article.",
                input_tokens=100,
                output_tokens=200,
                model_name="claude-opus-5",
                provider=LLMProvider.ANTHROPIC,
            )
        ]
    )

    completion = llm_calls.call_llm(
        db_session,
        client,
        user_id=user.id,
        component=Component.ARTICLE_GENERATION,
        messages=_MESSAGES,
        model_name="claude-opus-5",
        params=_PARAMS,
    )

    assert completion.content == "Un article."

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.status == "success"
    assert call.component == "article_generation"
    assert call.provider == LLMProvider.ANTHROPIC
    assert call.model_name == "claude-opus-5"
    assert call.input_tokens == 100
    assert call.output_tokens == 200
    assert call.total_tokens == 300
    assert call.cost_estimate == Decimal("0.005500")
    assert call.error_message is None


def test_error_journals_status_error_and_reraises(db_session: Session) -> None:
    user = factories.make_user(db_session)
    client = FailingLLMClient(message="Cle API revoquee.")

    with pytest.raises(LLMError, match="Cle API revoquee."):
        llm_calls.call_llm(
            db_session,
            client,
            user_id=user.id,
            component=Component.ARTICLE_GENERATION,
            messages=_MESSAGES,
            model_name="claude-opus-5",
            params=_PARAMS,
        )

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.status == "error"
    assert call.error_message == "Cle API revoquee."
    assert call.input_tokens == 0
    assert call.output_tokens == 0
    assert call.cost_estimate is None


def test_error_record_survives_a_rollback(db_session: Session) -> None:
    """Reproduit le rollback que declenche `get_session` sur une exception.

    Sans le commit explicite du chemin d'echec, ce test tomberait exactement
    comme le defaut C1 du jalon 2 : l'enregistrement d'echec existerait le
    temps du test, mais jamais en production.
    """
    user = factories.make_user(db_session)
    client = FailingLLMClient()

    with pytest.raises(LLMError):
        llm_calls.call_llm(
            db_session,
            client,
            user_id=user.id,
            component=Component.ARTICLE_GENERATION,
            messages=_MESSAGES,
            model_name="claude-opus-5",
            params=_PARAMS,
        )

    db_session.rollback()

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.status == "error"


def test_unpriced_model_journals_a_null_cost_estimate(db_session: Session) -> None:
    user = factories.make_user(db_session)
    client = RecordingLLMClient(
        completions=[
            LLMCompletion(
                content="...",
                input_tokens=10,
                output_tokens=10,
                model_name="un-modele-non-tarife",
                provider=LLMProvider.ANTHROPIC,
            )
        ]
    )

    llm_calls.call_llm(
        db_session,
        client,
        user_id=user.id,
        component=Component.ARTICLE_GENERATION,
        messages=_MESSAGES,
        model_name="un-modele-non-tarife",
        params=_PARAMS,
    )

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.cost_estimate is None


def test_optional_fields_are_passed_through(db_session: Session) -> None:
    user = factories.make_user(db_session)
    run = factories.make_run(db_session, user=user)
    prompt_version = factories.make_prompt_version(db_session)
    target_id = factories.make_article(
        db_session, user=user, run=run, prompt_version=prompt_version
    ).id
    client = RecordingLLMClient(
        completions=[
            LLMCompletion(
                content="...",
                input_tokens=1,
                output_tokens=1,
                model_name="claude-opus-5",
                provider=LLMProvider.ANTHROPIC,
            )
        ]
    )

    llm_calls.call_llm(
        db_session,
        client,
        user_id=user.id,
        component=Component.SOCIAL_REPURPOSING,
        messages=_MESSAGES,
        model_name="claude-opus-5",
        params=_PARAMS,
        run_id=run.id,
        target_type="article",
        target_id=target_id,
        prompt_version_id=prompt_version.id,
    )

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.run_id == run.id
    assert call.target_type == "article"
    assert call.target_id == target_id
    assert call.prompt_version_id == prompt_version.id
