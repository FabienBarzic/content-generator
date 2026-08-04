"""Activation d'une version de prompt (`app/services/prompts.py`).

`03-generation-article.md#creation-d-une-nouvelle-version`.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.services.prompts import PromptVersionNotFoundError, activate_prompt_version
from tests import factories


def test_activates_target_and_deactivates_the_previous_version(
    db_session: Session,
) -> None:
    old = factories.make_prompt_version(
        db_session, component="article_generation", version_label="v1", is_active=True
    )
    new = factories.make_prompt_version(
        db_session, component="article_generation", version_label="v2", is_active=False
    )

    activate_prompt_version(
        db_session, component="article_generation", version_label="v2"
    )
    db_session.refresh(old)
    db_session.refresh(new)

    assert new.is_active is True
    assert old.is_active is False


def test_other_components_are_left_untouched(db_session: Session) -> None:
    social = factories.make_prompt_version(
        db_session, component="social_repurposing", version_label="v1", is_active=True
    )
    factories.make_prompt_version(
        db_session, component="article_generation", version_label="v1", is_active=True
    )
    new_article_version = factories.make_prompt_version(
        db_session, component="article_generation", version_label="v2", is_active=False
    )

    activate_prompt_version(
        db_session, component="article_generation", version_label="v2"
    )
    db_session.refresh(social)

    assert social.is_active is True
    assert new_article_version.is_active is True


def test_unknown_version_raises(db_session: Session) -> None:
    with pytest.raises(PromptVersionNotFoundError):
        activate_prompt_version(
            db_session, component="article_generation", version_label="v99"
        )


def test_reactivating_the_already_active_version_is_a_no_op(
    db_session: Session,
) -> None:
    active = factories.make_prompt_version(
        db_session, component="article_generation", version_label="v1", is_active=True
    )

    activated = activate_prompt_version(
        db_session, component="article_generation", version_label="v1"
    )

    assert activated.id == active.id
    assert activated.is_active is True
