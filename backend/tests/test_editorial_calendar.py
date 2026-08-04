"""Selection de l'angle editorial (`app/services/editorial_calendar.py`).

`02-calendrier-editorial.md#mecanique-de-selection-par-run`. La ponderation
et l'anti-repetition sont deterministes -> TDD ; la qualite des propositions
generees par LLM n'est pas testee
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EditorialTopic, LLMProvider
from app.services import editorial_calendar as calendar
from app.services.llm import LLMCompletion
from app.services.llm_doubles import RecordingLLMClient
from app.services.llm_provider import ResolvedLLMProvider
from tests import factories

_NOW = datetime(2026, 8, 2, tzinfo=UTC)


def _provider(
    user_id: object, *, completions: list[LLMCompletion] | None = None
) -> ResolvedLLMProvider:
    client = RecordingLLMClient(user_id=user_id, completions=completions or [])
    return ResolvedLLMProvider(client=client, model_name="claude-opus-5")


class TestSelectionWithSufficientReserve:
    def test_does_not_call_the_llm(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        factories.make_editorial_topic(db_session, user=user)
        factories.make_editorial_topic(db_session, user=user)
        run = factories.make_run(db_session, user=user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=provider,
            now=_NOW,
        )

        assert client.calls == []

    def test_selects_the_highest_effective_weight(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        factories.make_editorial_topic(db_session, user=user, weight=Decimal("1.0"))
        high = factories.make_editorial_topic(
            db_session, user=user, weight=Decimal("5.0")
        )
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=_provider(user.id),
            now=_NOW,
        )

        assert selected.id == high.id

    def test_marks_the_selection_planifie_and_stamps_last_used_at(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        factories.make_editorial_topic(db_session, user=user)
        factories.make_editorial_topic(db_session, user=user)
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=_provider(user.id),
            now=_NOW,
        )

        assert selected.status == calendar.STATUS_PLANIFIE
        assert selected.last_used_at == _NOW

    def test_recently_used_topic_is_penalised(self, db_session: Session) -> None:
        """Un sujet recemment utilise, meme a poids eleve, cede la place."""
        user = factories.make_user(db_session)
        recently_used = factories.make_editorial_topic(
            db_session,
            user=user,
            weight=Decimal("5.0"),
            last_used_at=_NOW - timedelta(days=1),
        )
        other = factories.make_editorial_topic(
            db_session, user=user, weight=Decimal("1.0")
        )
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=_provider(user.id),
            now=_NOW,
        )

        assert selected.id == other.id
        assert selected.id != recently_used.id

    def test_penalty_expires_after_the_cooldown_window(
        self, db_session: Session
    ) -> None:
        """La penalite est temporaire, pas definitive."""
        user = factories.make_user(db_session)
        settings = get_settings()
        long_ago = _NOW - timedelta(days=settings.editorial_topic_cooldown_days + 1)
        previously_used = factories.make_editorial_topic(
            db_session, user=user, weight=Decimal("5.0"), last_used_at=long_ago
        )
        factories.make_editorial_topic(db_session, user=user, weight=Decimal("1.0"))
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=_provider(user.id),
            now=_NOW,
        )

        assert selected.id == previously_used.id

    def test_only_the_users_own_topics_are_considered(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        other_user = factories.make_user(db_session)
        factories.make_editorial_topic(
            db_session, user=other_user, weight=Decimal("99")
        )
        factories.make_editorial_topic(db_session, user=user)
        factories.make_editorial_topic(db_session, user=user)
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[],
            provider=_provider(user.id),
            now=_NOW,
        )

        assert selected.user_id == user.id


class TestProposalWhenReserveIsInsufficient:
    def test_calls_the_llm_and_creates_new_topics(self, db_session: Session) -> None:
        user = factories.make_user(db_session, theme_label="IA en entreprise")
        run = factories.make_run(db_session, user=user)
        signal = factories.make_monitoring_signal(db_session, user=user, run=run)
        db_session.commit()
        client = RecordingLLMClient(
            user_id=user.id,
            completions=[
                LLMCompletion(
                    content="- Angle un\n- Angle deux",
                    input_tokens=10,
                    output_tokens=10,
                    model_name="claude-opus-5",
                    provider=LLMProvider.ANTHROPIC,
                )
            ],
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        selected = calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[signal],
            provider=provider,
            now=_NOW,
        )

        assert len(client.calls) == 1
        remaining = db_session.scalars(
            select(EditorialTopic).where(
                EditorialTopic.user_id == user.id,
                EditorialTopic.status == calendar.STATUS_A_TRAITER,
            )
        ).all()
        # Une proposition a ete selectionnee (planifie), l'autre reste en reserve.
        assert len(remaining) == 1
        assert selected.status == calendar.STATUS_PLANIFIE

    def test_never_proposes_more_than_the_configured_maximum(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        signal = factories.make_monitoring_signal(db_session, user=user, run=run)
        db_session.commit()
        settings = get_settings()
        many_lines = "\n".join(f"- Angle {i}" for i in range(20))
        provider = _provider(
            user.id,
            completions=[
                LLMCompletion(
                    content=many_lines,
                    input_tokens=10,
                    output_tokens=10,
                    model_name="claude-opus-5",
                    provider=LLMProvider.ANTHROPIC,
                )
            ],
        )

        calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[signal],
            provider=provider,
            now=_NOW,
        )

        total = db_session.scalars(
            select(EditorialTopic).where(EditorialTopic.user_id == user.id)
        ).all()
        assert len(total) <= settings.editorial_topics_proposals_max

    def test_no_signals_and_no_reserve_raises(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        db_session.commit()

        with pytest.raises(calendar.InsufficientMonitoringSignalsError):
            calendar.select_topic(
                db_session,
                user,
                run=run,
                monitoring_signals=[],
                provider=_provider(user.id),
                now=_NOW,
            )

    def test_propose_new_topics_rejects_a_signal_from_another_user(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        other_user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        other_run = factories.make_run(db_session, user=other_user)
        db_session.commit()
        foreign_signal = factories.make_monitoring_signal(
            db_session, user=other_user, run=other_run
        )
        db_session.commit()

        with pytest.raises(ValueError, match="autre utilisateur"):
            calendar.propose_new_topics(
                db_session,
                user,
                run=run,
                monitoring_signals=[foreign_signal],
                provider=_provider(user.id),
            )

    def test_propose_new_topics_rejects_a_run_from_another_user(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        other_user = factories.make_user(db_session)
        other_run = factories.make_run(db_session, user=other_user)
        db_session.commit()
        signal = factories.make_monitoring_signal(db_session, user=user, run=other_run)
        db_session.commit()

        with pytest.raises(ValueError, match="Run d'un autre utilisateur"):
            calendar.propose_new_topics(
                db_session,
                user,
                run=other_run,
                monitoring_signals=[signal],
                provider=_provider(user.id),
            )

    def test_propose_new_topics_rejects_a_client_resolved_for_another_user(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        other_user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        db_session.commit()
        signal = factories.make_monitoring_signal(db_session, user=user, run=run)
        db_session.commit()

        with pytest.raises(ValueError, match="Client LLM"):
            calendar.propose_new_topics(
                db_session,
                user,
                run=run,
                monitoring_signals=[signal],
                provider=_provider(other_user.id),
            )


class TestPromptAssembly:
    """Verifie que le contenu externe reste strictement delimite.

    Constat d'un audit de securite du jalon 6 : aucun test n'inspectait
    reellement le message assemble pour le confirmer
    (`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
    """

    def test_signals_are_delimited_in_the_proposal_message(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        signal = factories.make_monitoring_signal(db_session, user=user, run=run)
        db_session.commit()
        client = RecordingLLMClient(
            user_id=user.id,
            completions=[
                LLMCompletion(
                    content="- Angle un",
                    input_tokens=10,
                    output_tokens=10,
                    model_name="claude-opus-5",
                    provider=LLMProvider.ANTHROPIC,
                )
            ],
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        calendar.select_topic(
            db_session,
            user,
            run=run,
            monitoring_signals=[signal],
            provider=provider,
            now=_NOW,
        )

        system_message, user_message = client.calls[0][0]
        assert system_message.content == calendar._PROPOSAL_SYSTEM_PROMPT
        assert "<monitoring_signals>" in user_message.content
        assert f"[{signal.url}]" in user_message.content
