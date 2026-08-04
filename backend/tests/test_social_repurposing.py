"""Declinaison sociale (`app/services/social_repurposing.py`).

`04-declinaison-sociale.md`. Un appel LLM par plateforme, meme fournisseur
que l'article ; la qualite du texte produit n'est pas testee
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`).
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.models import LLMProvider, SocialPlatform
from app.services import prompts, social_repurposing
from app.services.llm import LLMCompletion
from app.services.llm_doubles import RecordingLLMClient
from app.services.llm_provider import ResolvedLLMProvider
from tests import factories


def _completion(content: str) -> LLMCompletion:
    return LLMCompletion(
        content=content,
        input_tokens=10,
        output_tokens=20,
        model_name="claude-opus-5",
        provider=LLMProvider.ANTHROPIC,
    )


def _setup(db_session: Session):
    user = factories.make_user(db_session)
    run = factories.make_run(db_session, user=user)
    topic = factories.make_editorial_topic(db_session, user=user)
    article_prompt = factories.make_prompt_version(
        db_session, component="article_generation", is_active=True
    )
    article = factories.make_article(
        db_session,
        user=user,
        run=run,
        topic=topic,
        prompt_version=article_prompt,
        body_markdown="# Titre\n\nCorps de l'article source.",
    )
    factories.make_prompt_version(
        db_session, component="social_repurposing", is_active=True
    )
    db_session.commit()
    return user, run, article


class TestGenerateSocialPosts:
    def test_generates_one_post_per_platform_with_one_call_each(
        self, db_session: Session
    ) -> None:
        user, run, article = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id,
            completions=[_completion("Post LinkedIn."), _completion("Post Twitter.")],
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        posts = social_repurposing.generate_social_posts(
            db_session, user, run, article, provider=provider
        )

        assert len(client.calls) == 2
        assert {post.platform for post in posts} == set(SocialPlatform)
        assert {post.article_id for post in posts} == {article.id}
        assert all(post.status.value == "draft" for post in posts)

    def test_each_call_states_only_its_own_platform(self, db_session: Session) -> None:
        user, run, article = _setup(db_session)
        client = RecordingLLMClient(
            user_id=user.id,
            completions=[_completion("a"), _completion("b")],
        )
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        social_repurposing.generate_social_posts(
            db_session, user, run, article, provider=provider
        )

        user_messages = [messages[-1].content for messages, _, _ in client.calls]
        assert any("LinkedIn" in content for content in user_messages)
        assert any("Twitter" in content for content in user_messages)
        # Aucun appel ne doit mentionner l'autre plateforme dans sa consigne.
        linkedin_call = next(c for c in user_messages if "LinkedIn" in c)
        twitter_call = next(c for c in user_messages if "Twitter" in c)
        assert "Twitter" not in linkedin_call
        assert "LinkedIn" not in twitter_call

    def test_article_body_is_delimited_in_the_user_message(
        self, db_session: Session
    ) -> None:
        """Constat d'un audit de securite du jalon 6 : l'article n'etait pas
        delimite alors qu'il s'agit de sortie LLM en amont — voir le
        changelog de `prompts/social_repurposing/v1.md`.
        """
        user, run, article = _setup(db_session)
        client = RecordingLLMClient(user_id=user.id, completions=[_completion("post")])
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        social_repurposing.generate_social_post(
            db_session, user, run, article, SocialPlatform.LINKEDIN, provider=provider
        )

        user_message = client.calls[0][0][1].content
        assert f"<article>\n{article.body_markdown}\n</article>" in user_message

    def test_rejects_an_article_belonging_to_another_user(
        self, db_session: Session
    ) -> None:
        user, run, _article = _setup(db_session)
        other_user = factories.make_user(db_session)
        # Sans `prompt_version` explicite, `make_article` en cree une propre,
        # inactive par defaut : ne collisionne pas avec celle, active, deja
        # semee par `_setup`.
        other_article = factories.make_article(db_session, user=other_user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="Article d'un autre utilisateur"):
            social_repurposing.generate_social_post(
                db_session,
                user,
                run,
                other_article,
                SocialPlatform.LINKEDIN,
                provider=provider,
            )

        assert client.calls == []

    def test_rejects_a_run_belonging_to_another_user(self, db_session: Session) -> None:
        user, _run, article = _setup(db_session)
        other_user = factories.make_user(db_session)
        other_run = factories.make_run(db_session, user=other_user)
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="Run d'un autre utilisateur"):
            social_repurposing.generate_social_post(
                db_session,
                user,
                other_run,
                article,
                SocialPlatform.LINKEDIN,
                provider=provider,
            )

        assert client.calls == []

    def test_rejects_a_client_resolved_for_another_user(
        self, db_session: Session
    ) -> None:
        user, run, article = _setup(db_session)
        other_user = factories.make_user(db_session)
        db_session.commit()
        client = RecordingLLMClient(user_id=other_user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(ValueError, match="Client LLM"):
            social_repurposing.generate_social_post(
                db_session,
                user,
                run,
                article,
                SocialPlatform.LINKEDIN,
                provider=provider,
            )

        assert client.calls == []

    def test_no_active_prompt_version_raises(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        topic = factories.make_editorial_topic(db_session, user=user)
        article_prompt = factories.make_prompt_version(
            db_session, component="article_generation", is_active=True
        )
        article = factories.make_article(
            db_session, user=user, run=run, topic=topic, prompt_version=article_prompt
        )
        db_session.commit()
        client = RecordingLLMClient(user_id=user.id)
        provider = ResolvedLLMProvider(client=client, model_name="claude-opus-5")

        with pytest.raises(prompts.NoActivePromptVersionError):
            social_repurposing.generate_social_post(
                db_session,
                user,
                run,
                article,
                SocialPlatform.LINKEDIN,
                provider=provider,
            )
