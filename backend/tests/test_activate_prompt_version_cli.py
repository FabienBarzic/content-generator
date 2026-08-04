"""Commande CLI d'activation (`app/cli/activate_prompt_version.py`).

Exerce le vrai point d'entree — pas seulement le service sous-jacent
(`tests/test_prompts.py`) — pour couvrir la transaction telle qu'elle
s'execute reellement en production : ouverture de sa propre session via
`app.db.SessionLocal`, commit ou rollback explicite, code de sortie.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli.activate_prompt_version import main
from app.models import PromptVersion
from tests import factories


def test_activates_the_requested_version(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    factories.make_prompt_version(
        db_session, component="article_generation", version_label="v1", is_active=True
    )
    factories.make_prompt_version(
        db_session, component="article_generation", version_label="v2", is_active=False
    )
    # Le script ouvre sa propre session (connexion distincte) : les
    # prealables doivent etre committes pour lui etre visibles.
    db_session.commit()

    exit_code = main(["article_generation", "v2"])

    assert exit_code == 0
    assert "v2" in capsys.readouterr().out

    active = db_session.scalar(
        select(PromptVersion).where(
            PromptVersion.component == "article_generation",
            PromptVersion.is_active.is_(True),
        )
    )
    assert active is not None
    assert active.version_label == "v2"


def test_unknown_version_exits_nonzero_and_changes_nothing(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    factories.make_prompt_version(
        db_session, component="article_generation", version_label="v1", is_active=True
    )
    db_session.commit()

    exit_code = main(["article_generation", "v99"])

    assert exit_code == 1
    assert "Erreur" in capsys.readouterr().err

    active = db_session.scalar(
        select(PromptVersion).where(
            PromptVersion.component == "article_generation",
            PromptVersion.is_active.is_(True),
        )
    )
    assert active is not None
    assert active.version_label == "v1"
