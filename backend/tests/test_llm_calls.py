"""Journalisation `llm_calls` (`app/services/llm_calls.py`).

`09-stockage.md`, table `llm_calls` : un enregistrement par appel effectif,
y compris en echec.

La journalisation ecrit sur sa propre session, independante de celle de
l'appelant (voir la note de module de `app/services/llm_calls.py`) : tout
identifiant reference par un `llm_calls` (`user_id` via le client, `run_id`,
`prompt_version_id`, `target_id`) doit donc deja etre **committe** au moment
de l'appel, sans quoi l'ecriture echoue sur une violation de cle etrangere.
Les tests suivants committent explicitement leurs prealables pour refleter
cette contrainte reelle plutot que la masquer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Component, LLMCall, LLMProvider, User
from app.services import llm_calls
from app.services.llm import (
    GenerationParams,
    LLMCompletion,
    LLMError,
    LLMMessage,
    LLMValidationError,
    MessageRole,
)
from app.services.llm_doubles import FailingLLMClient, RecordingLLMClient
from tests import factories

_MESSAGES = [
    LLMMessage(role=MessageRole.SYSTEM, content="Tu es un redacteur."),
    LLMMessage(role=MessageRole.USER, content="Redige un article sur l'IA."),
]
_PARAMS = GenerationParams(max_tokens=1000)


@dataclass
class _ValidationFailingClient:
    """Double local : echoue en validation, avant tout appel reseau."""

    provider = LLMProvider.ANTHROPIC

    user_id: uuid.UUID

    def complete(
        self, messages: object, *, model_name: str, params: GenerationParams
    ) -> LLMCompletion:
        raise LLMValidationError("Parametre invalide.")


@dataclass
class _CrashingClient:
    """Double local : leve une exception hors hierarchie `LLMError`."""

    provider = LLMProvider.ANTHROPIC

    user_id: uuid.UUID

    def complete(
        self, messages: object, *, model_name: str, params: GenerationParams
    ) -> LLMCompletion:
        raise AttributeError("Bug d'implementation de l'adaptateur.")


def test_success_journals_tokens_provider_and_cost(db_session: Session) -> None:
    user = factories.make_user(db_session)
    db_session.commit()
    client = RecordingLLMClient(
        user_id=user.id,
        completions=[
            LLMCompletion(
                content="Un article.",
                input_tokens=100,
                output_tokens=200,
                model_name="claude-opus-5",
                provider=LLMProvider.ANTHROPIC,
            )
        ],
    )

    completion = llm_calls.call_llm(
        client,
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
    db_session.commit()
    client = FailingLLMClient(user_id=user.id, message="Cle API revoquee.")

    with pytest.raises(LLMError, match="Cle API revoquee."):
        llm_calls.call_llm(
            client,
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


def test_validation_error_is_never_journaled(db_session: Session) -> None:
    """Aucun appel emis : pas d'enregistrement `llm_calls` fantome."""
    user = factories.make_user(db_session)
    db_session.commit()
    client = _ValidationFailingClient(user_id=user.id)

    with pytest.raises(LLMValidationError):
        llm_calls.call_llm(
            client,
            component=Component.ARTICLE_GENERATION,
            messages=_MESSAGES,
            model_name="claude-opus-5",
            params=_PARAMS,
        )

    assert db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id)) is None


def test_unexpected_exception_is_still_journaled(db_session: Session) -> None:
    """Un bug d'adaptateur hors `LLMError` ne doit pas disparaitre sans trace."""
    user = factories.make_user(db_session)
    db_session.commit()
    client = _CrashingClient(user_id=user.id)

    with pytest.raises(AttributeError):
        llm_calls.call_llm(
            client,
            component=Component.ARTICLE_GENERATION,
            messages=_MESSAGES,
            model_name="claude-opus-5",
            params=_PARAMS,
        )

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.status == "error"
    assert "AttributeError" in (call.error_message or "")


def test_journal_write_is_independent_of_the_callers_transaction(
    db_session: Session,
) -> None:
    """Ni le commit ni le rollback de l'appelant n'affectent la journalisation.

    Reproduit le rollback que declenche `get_session` sur une exception qui
    se propage, en presence d'une ecriture non liee encore en attente sur la
    session de l'appelant (un second utilisateur, jamais committe). Cette
    ecriture doit disparaitre au rollback ; l'enregistrement `llm_calls`, lui,
    doit survivre — la preuve que la journalisation n'a jamais partage la
    transaction de l'appelant, dans aucun des deux sens.
    """
    user = factories.make_user(db_session)
    db_session.commit()
    client = FailingLLMClient(user_id=user.id)

    unrelated = factories.make_user(db_session)

    with pytest.raises(LLMError):
        llm_calls.call_llm(
            client,
            component=Component.ARTICLE_GENERATION,
            messages=_MESSAGES,
            model_name="claude-opus-5",
            params=_PARAMS,
        )

    db_session.rollback()

    assert db_session.get(User, unrelated.id) is None

    call = db_session.scalar(select(LLMCall).where(LLMCall.user_id == user.id))
    assert call is not None
    assert call.status == "error"


def test_unpriced_model_journals_a_null_cost_estimate(db_session: Session) -> None:
    user = factories.make_user(db_session)
    db_session.commit()
    client = RecordingLLMClient(
        user_id=user.id,
        completions=[
            LLMCompletion(
                content="...",
                input_tokens=10,
                output_tokens=10,
                model_name="un-modele-non-tarife",
                provider=LLMProvider.ANTHROPIC,
            )
        ],
    )

    llm_calls.call_llm(
        client,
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
    # Toutes les FK referencees ci-dessous doivent etre committees avant
    # l'appel : la journalisation ecrit sur une session independante.
    db_session.commit()
    client = RecordingLLMClient(
        user_id=user.id,
        completions=[
            LLMCompletion(
                content="...",
                input_tokens=1,
                output_tokens=1,
                model_name="claude-opus-5",
                provider=LLMProvider.ANTHROPIC,
            )
        ],
    )

    llm_calls.call_llm(
        client,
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
