"""Redaction de l'article (`app/services/article_generation.py`).

`03-generation-article.md`. Le contexte assemble pour un prompt ne contient
que des donnees du `user_id` du run -> tests d'isolation dedies ; la qualite
du texte produit n'est pas testee
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`).
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ArticleSource, Component, LLMProvider
from app.services import article_generation, prompts
from app.services.llm import LLMCompletion
from app.services.llm_doubles import RecordingLLMClient
from app.services.llm_provider import ResolvedLLMProvider
from tests import factories


def _completion(content: str) -> LLMCompletion:
    return LLMCompletion(
        content=content,
        input_tokens=100,
        output_tokens=200,
        model_name="claude-opus-5",
        provider=LLMProvider.ANTHROPIC,
    )


def _setup(db_session: Session):
    user = factories.make_user(db_session)
    run = factories.make_run(db_session, user=user)
    topic = factories.make_editorial_topic(db_session, user=user)
    signal = factories.make_monitoring_signal(
        db_session,
        user=user,
        run=run,
        url="https://example.test/a",
        title="Un signal",
    )
    factories.make_prompt_version(
        db_session, component="article_generation", is_active=True
    )
    db_session.commit()
    return user, run, topic, signal


class TestPromptAssembly:
    """Verifie que le contenu externe reste strictement delimite.

    Constat d'un audit de securite du jalon 6 : aucun test n'inspectait
    reellement le message assemble pour le confirmer
    (`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
    """

    def test_system_message_is_the_prompt_version_content_unchanged(
        self, db_session: Session
    ) -> None:
        user, run, topic, signal = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id, completions=[_completion("Titre : T\n\nC")]
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")
        active_prompt = prompts.get_active_prompt_version(
            db_session, Component.ARTICLE_GENERATION
        )

        article_generation.generate_article(
            db_session, user, run, topic, [signal], provider=provider
        )

        system_message = client.calls[0][0][0]
        assert system_message.content == active_prompt.content

    def test_angle_and_signals_are_delimited_in_the_user_message(
        self, db_session: Session
    ) -> None:
        user, run, topic, signal = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id, completions=[_completion("Titre : T\n\nC")]
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        article_generation.generate_article(
            db_session, user, run, topic, [signal], provider=provider
        )

        user_message = client.calls[0][0][1].content
        assert f"<angle>{topic.angle_label}</angle>" in user_message
        assert "<monitoring_signals>" in user_message
        assert f"[{signal.url}]" in user_message
        assert user_message.index("<angle>") < user_message.index(
            "<monitoring_signals>"
        )


class TestGenerateArticle:
    def test_creates_the_article_and_traces_cited_sources(
        self, db_session: Session
    ) -> None:
        user, run, topic, signal = _setup(db_session)
        content = (
            "Titre : L'IA generative en entreprise\n\n"
            "Corps de l'article, plusieurs paragraphes.\n\n"
            "---\n"
            f"Sources citées : {signal.url}"
        )
        client = RecordingLLMClient(user_id=user.id, completions=[_completion(content)])
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        article = article_generation.generate_article(
            db_session, user, run, topic, [signal], provider=provider
        )

        assert article.title == "L'IA generative en entreprise"
        assert "plusieurs paragraphes" in article.body_markdown
        assert "Sources cit" not in article.body_markdown
        assert "---" not in article.body_markdown
        assert article.user_id == user.id
        assert article.run_id == run.id
        assert article.topic_id == topic.id

        sources = db_session.scalars(
            select(ArticleSource).where(ArticleSource.article_id == article.id)
        ).all()
        assert len(sources) == 1
        assert sources[0].monitoring_signal_id == signal.id

    def test_uncited_signals_produce_no_article_source(
        self, db_session: Session
    ) -> None:
        user, run, topic, signal = _setup(db_session)
        content = "Titre : Sans source\n\nCorps de l'article.\n\n---\nSources citées : "
        client = RecordingLLMClient(user_id=user.id, completions=[_completion(content)])
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        article = article_generation.generate_article(
            db_session, user, run, topic, [signal], provider=provider
        )

        sources = db_session.scalars(
            select(ArticleSource).where(ArticleSource.article_id == article.id)
        ).all()
        assert sources == []

    def test_a_cited_url_absent_from_context_is_not_recorded(
        self, db_session: Session
    ) -> None:
        """Une URL citee qui ne correspond a aucun signal fourni n'est pas enregistree.

        Point de securite : la correspondance se fait uniquement dans la
        liste de signaux deja scopee au tenant recue en parametre, jamais par
        une requete large qui pourrait accrocher le signal d'un autre
        utilisateur.
        """
        user, run, topic, signal = _setup(db_session)
        content = (
            "Titre : Titre\n\nCorps de l'article.\n\n---\n"
            "Sources citées : https://exemple-invente.test/x"
        )
        client = RecordingLLMClient(user_id=user.id, completions=[_completion(content)])
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        article = article_generation.generate_article(
            db_session, user, run, topic, [signal], provider=provider
        )

        sources = db_session.scalars(
            select(ArticleSource).where(ArticleSource.article_id == article.id)
        ).all()
        assert sources == []

    def test_response_without_a_title_line_raises(self, db_session: Session) -> None:
        user, run, topic, signal = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id, completions=[_completion("Pas de ligne Titre ici.")]
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(article_generation.ArticleParsingError):
            article_generation.generate_article(
                db_session, user, run, topic, [signal], provider=provider
            )

    def test_empty_body_raises(self, db_session: Session) -> None:
        user, run, topic, signal = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id, completions=[_completion("Titre : Un titre\n\n")]
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(article_generation.ArticleParsingError):
            article_generation.generate_article(
                db_session, user, run, topic, [signal], provider=provider
            )

    def test_rejects_a_topic_belonging_to_another_user(
        self, db_session: Session
    ) -> None:
        user, run, _topic, signal = _setup(db_session)
        other_user = factories.make_user(db_session)
        db_session.commit()
        other_topic = factories.make_editorial_topic(db_session, user=other_user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="autre utilisateur"):
            article_generation.generate_article(
                db_session, user, run, other_topic, [signal], provider=provider
            )

        assert client.calls == []

    def test_rejects_a_signal_belonging_to_another_user(
        self, db_session: Session
    ) -> None:
        user, run, topic, _signal = _setup(db_session)
        other_user = factories.make_user(db_session)
        other_run = factories.make_run(db_session, user=other_user)
        db_session.commit()
        foreign_signal = factories.make_monitoring_signal(
            db_session, user=other_user, run=other_run
        )
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="autre utilisateur"):
            article_generation.generate_article(
                db_session, user, run, topic, [foreign_signal], provider=provider
            )

        assert client.calls == []

    def test_rejects_a_run_belonging_to_another_user(self, db_session: Session) -> None:
        user, _run, topic, signal = _setup(db_session)
        other_user = factories.make_user(db_session)
        other_run = factories.make_run(db_session, user=other_user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="Run d'un autre utilisateur"):
            article_generation.generate_article(
                db_session, user, other_run, topic, [signal], provider=provider
            )

        assert client.calls == []

    def test_rejects_a_client_resolved_for_another_user(
        self, db_session: Session
    ) -> None:
        user, run, topic, signal = _setup(db_session)
        other_user = factories.make_user(db_session)
        db_session.commit()
        client = RecordingLLMClient(user_id=other_user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="Client LLM"):
            article_generation.generate_article(
                db_session, user, run, topic, [signal], provider=provider
            )

        assert client.calls == []

    def test_no_active_prompt_version_raises(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        topic = factories.make_editorial_topic(db_session, user=user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(prompts.NoActivePromptVersionError):
            article_generation.generate_article(
                db_session, user, run, topic, [], provider=provider
            )
