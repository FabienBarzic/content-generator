"""Resolution du fournisseur LLM effectif (`app/services/llm_provider.py`).

`03-generation-article.md#gestion-multi-fournisseur`.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.models import LLMProvider
from app.services import credentials
from app.services.llm_anthropic import AnthropicLLMClient
from app.services.llm_provider import LLMProviderUnavailableError, resolve_llm_provider
from app.services.secrets import LocalSecretStore
from tests import factories


def test_resolves_the_users_active_config(
    db_session: Session, secret_store: LocalSecretStore
) -> None:
    user = factories.make_user(db_session, default_llm_provider=LLMProvider.ANTHROPIC)
    reference = factories.make_credential_reference(db_session, user=user)
    secret_store.write(reference.secret_manager_ref, "sk-ant-test")
    factories.make_user_llm_config(
        db_session, user=user, credential=reference, model_name="claude-opus-5"
    )

    resolved = resolve_llm_provider(db_session, user, secret_store=secret_store)

    assert isinstance(resolved.client, AnthropicLLMClient)
    assert resolved.client.user_id == user.id
    assert resolved.model_name == "claude-opus-5"


def test_no_active_config_raises(
    db_session: Session, secret_store: LocalSecretStore
) -> None:
    user = factories.make_user(db_session)

    with pytest.raises(LLMProviderUnavailableError):
        resolve_llm_provider(db_session, user, secret_store=secret_store)


def test_inactive_config_is_ignored(
    db_session: Session, secret_store: LocalSecretStore
) -> None:
    user = factories.make_user(db_session)
    factories.make_user_llm_config(db_session, user=user, is_active=False)

    with pytest.raises(LLMProviderUnavailableError):
        resolve_llm_provider(db_session, user, secret_store=secret_store)


def test_invalid_credential_raises(
    db_session: Session, secret_store: LocalSecretStore
) -> None:
    user = factories.make_user(db_session)
    reference = factories.make_credential_reference(
        db_session, user=user, status=credentials.STATUS_REVOKED
    )
    factories.make_user_llm_config(db_session, user=user, credential=reference)

    with pytest.raises(LLMProviderUnavailableError):
        resolve_llm_provider(db_session, user, secret_store=secret_store)


def test_non_anthropic_provider_raises(
    db_session: Session, secret_store: LocalSecretStore
) -> None:
    """Seul Anthropic est branche derriere l'interface en v1, signale explicitement."""
    user = factories.make_user(db_session, default_llm_provider=LLMProvider.OPENAI)
    reference = factories.make_credential_reference(
        db_session, user=user, purpose="llm_openai"
    )
    factories.make_user_llm_config(
        db_session, user=user, credential=reference, provider=LLMProvider.OPENAI
    )

    with pytest.raises(LLMProviderUnavailableError):
        resolve_llm_provider(db_session, user, secret_store=secret_store)
