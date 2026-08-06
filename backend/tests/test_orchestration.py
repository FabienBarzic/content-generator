"""Sequencement du run hebdomadaire (`app/services/orchestration.py`,
`10-orchestration-jobs.md`).

Pipeline complet execute en local avec LLM et recherche web mockes
(`17-pratiques-ingenierie.md#interface-llm-mockable`) : c'est le premier
jalon ou le systeme est demontrable de bout en bout.

Deux points d'entree distincts testes separement (audit de securite,
jalon 9) : `run_weekly_job` (etapes 1 a 4, `TestRunWeeklyJobGeneration`) et
`resume_after_review` (etape 6 pour un run precis, `TestResumeAfterReview`).
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Article,
    ContentStatus,
    CredentialReference,
    LLMProvider,
    MonitoringSignal,
    PromptVersion,
    Publication,
    PublicationStatus,
    Run,
    RunStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import credentials, orchestration
from app.services.llm import LLMCompletion
from app.services.llm_doubles import RecordingLLMClient
from app.services.llm_provider import ResolvedLLMProvider
from app.services.providers import StubOAuthClient
from app.services.publication_doubles import (
    FailingSocialPublisherClient,
    RecordingSocialPublisherClient,
)
from app.services.search import SearchResult
from app.services.search_doubles import RecordingWebSearchClient
from app.services.secrets import LocalSecretStore, build_secret_name
from tests import factories

_NO_SLEEP: Callable[[float], None] = lambda seconds: None  # noqa: E731


def _completion(content: str) -> LLMCompletion:
    return LLMCompletion(
        content=content,
        input_tokens=100,
        output_tokens=200,
        model_name="claude-sonnet-5",
        provider=LLMProvider.ANTHROPIC,
    )


def _resolver(
    client: RecordingLLMClient,
) -> Callable[[Session, User], ResolvedLLMProvider]:
    def _resolve(session: Session, user: User) -> ResolvedLLMProvider:
        return ResolvedLLMProvider(client=client, model_name="claude-sonnet-5")

    return _resolve


def _seed_user_ready_for_generation(db_session: Session) -> User:
    user = factories.make_user(db_session)
    factories.make_editorial_topic(db_session, user=user, status="a_traiter")
    factories.make_editorial_topic(db_session, user=user, status="a_traiter")
    factories.make_prompt_version(
        db_session, component="article_generation", is_active=True
    )
    factories.make_prompt_version(
        db_session, component="social_repurposing", is_active=True
    )
    db_session.commit()
    return user


def _search_client_with_one_result() -> RecordingWebSearchClient:
    return RecordingWebSearchClient(
        results=[SearchResult(title="Un signal", url="https://example.test/a")]
    )


class TestRunWeeklyJobGeneration:
    def test_full_pipeline_reaches_waiting_review(self, db_session: Session) -> None:
        user = _seed_user_ready_for_generation(db_session)
        llm_client = RecordingLLMClient(
            user_id=user.id,
            completions=[
                _completion("Titre : Un titre\n\nUn corps.\n---\nSources citées : "),
                _completion("Post LinkedIn."),
                _completion("Post Twitter."),
            ],
        )

        run = orchestration.run_weekly_job(
            db_session,
            user,
            search_client=_search_client_with_one_result(),
            resolve_provider=_resolver(llm_client),
        )

        assert run.status == RunStatus.WAITING_REVIEW
        assert run.current_step == "human_review"
        signals = db_session.scalars(
            select(MonitoringSignal).where(MonitoringSignal.run_id == run.id)
        ).all()
        assert len(signals) == 1
        article = db_session.scalar(select(Article).where(Article.run_id == run.id))
        assert article is not None
        assert article.status == ContentStatus.DRAFT
        posts = db_session.scalars(
            select(SocialPost).where(SocialPost.article_id == article.id)
        ).all()
        assert len(posts) == 2
        assert len(llm_client.calls) == 3

    def test_reuses_the_existing_pending_run_instead_of_creating_a_new_one(
        self, db_session: Session
    ) -> None:
        user = _seed_user_ready_for_generation(db_session)
        existing = factories.make_run(db_session, user=user, status=RunStatus.PENDING)
        db_session.commit()
        llm_client = RecordingLLMClient(
            user_id=user.id,
            completions=[
                _completion("Titre : T\n\nC."),
                _completion("Post LinkedIn."),
                _completion("Post Twitter."),
            ],
        )

        run = orchestration.run_weekly_job(
            db_session,
            user,
            search_client=_search_client_with_one_result(),
            resolve_provider=_resolver(llm_client),
        )

        assert run.id == existing.id
        total_runs = db_session.scalars(select(Run).where(Run.user_id == user.id)).all()
        assert len(total_runs) == 1

    def test_does_not_touch_a_run_already_waiting_for_review(
        self, db_session: Session
    ) -> None:
        """Audit de securite, jalon 9 : ce point d'entree ne doit jamais
        faire progresser un run dont le contenu n'a pas ete revu — c'est le
        role exclusif de `resume_after_review`, invoquee pour un run precis
        deja verifie."""
        user = _seed_user_ready_for_generation(db_session)
        existing = factories.make_run(
            db_session, user=user, status=RunStatus.WAITING_REVIEW
        )
        db_session.commit()
        llm_client = RecordingLLMClient(user_id=user.id)

        run = orchestration.run_weekly_job(
            db_session,
            user,
            search_client=RecordingWebSearchClient(),
            resolve_provider=_resolver(llm_client),
        )

        assert run.id == existing.id
        assert run.status == RunStatus.WAITING_REVIEW
        assert llm_client.calls == []

    def test_resumes_after_monitoring_already_collected(
        self, db_session: Session
    ) -> None:
        user = _seed_user_ready_for_generation(db_session)
        run = factories.make_run(db_session, user=user, status=RunStatus.PENDING)
        factories.make_monitoring_signal(db_session, user=user, run=run)
        db_session.commit()
        search_client = _search_client_with_one_result()
        llm_client = RecordingLLMClient(
            user_id=user.id,
            completions=[
                _completion("Titre : T\n\nC."),
                _completion("Post LinkedIn."),
                _completion("Post Twitter."),
            ],
        )

        orchestration.run_weekly_job(
            db_session,
            user,
            search_client=search_client,
            resolve_provider=_resolver(llm_client),
        )

        assert search_client.calls == []

    def test_resumes_after_article_already_generated(self, db_session: Session) -> None:
        user = _seed_user_ready_for_generation(db_session)
        run = factories.make_run(db_session, user=user, status=RunStatus.PENDING)
        factories.make_monitoring_signal(db_session, user=user, run=run)
        topic = factories.make_editorial_topic(db_session, user=user, status="planifie")
        prompt_version = db_session.scalar(
            select(PromptVersion).where(PromptVersion.component == "article_generation")
        )
        assert prompt_version is not None
        article = factories.make_article(
            db_session, user=user, run=run, topic=topic, prompt_version=prompt_version
        )
        db_session.commit()
        llm_client = RecordingLLMClient(
            user_id=user.id,
            completions=[_completion("Post LinkedIn."), _completion("Post Twitter.")],
        )

        result = orchestration.run_weekly_job(
            db_session,
            user,
            search_client=_search_client_with_one_result(),
            resolve_provider=_resolver(llm_client),
        )

        assert result.status == RunStatus.WAITING_REVIEW
        posts = db_session.scalars(
            select(SocialPost).where(SocialPost.article_id == article.id)
        ).all()
        assert len(posts) == 2
        assert len(llm_client.calls) == 2

    def test_failure_sets_the_run_to_failed_with_a_message(
        self, db_session: Session
    ) -> None:
        user = _seed_user_ready_for_generation(db_session)

        class _AlwaysFailingSearchClient:
            def search(self, query: str, *, intent: object, limit: int) -> list[object]:
                from app.services.search_tavily import WebSearchError

                raise WebSearchError("Panne simulee.")

        run = orchestration.run_weekly_job(
            db_session,
            user,
            search_client=_AlwaysFailingSearchClient(),  # type: ignore[arg-type]
            resolve_provider=_resolver(RecordingLLMClient(user_id=user.id)),
        )

        assert run.status == RunStatus.FAILED
        assert run.error_message is not None
        assert run.finished_at is not None


class TestIsRunFullyReviewed:
    def test_draft_article_is_not_fully_reviewed(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        factories.make_article(db_session, user=user, run=run)
        db_session.commit()

        assert orchestration.is_run_fully_reviewed(db_session, run.id) is False

    def test_rejected_article_is_fully_reviewed(self, db_session: Session) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        article = factories.make_article(
            db_session, user=user, run=run, status=ContentStatus.REJECTED
        )
        factories.make_social_post(
            db_session, article=article, status=ContentStatus.REJECTED
        )
        db_session.commit()

        assert orchestration.is_run_fully_reviewed(db_session, run.id) is True

    def test_approved_article_with_pending_posts_is_not_fully_reviewed(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        article = factories.make_article(
            db_session, user=user, run=run, status=ContentStatus.APPROVED
        )
        factories.make_social_post(
            db_session, article=article, status=ContentStatus.DRAFT
        )
        db_session.commit()

        assert orchestration.is_run_fully_reviewed(db_session, run.id) is False

    def test_approved_article_with_all_posts_decided_is_fully_reviewed(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        article = factories.make_article(
            db_session, user=user, run=run, status=ContentStatus.APPROVED
        )
        factories.make_social_post(
            db_session, article=article, status=ContentStatus.APPROVED
        )
        factories.make_social_post(
            db_session,
            article=article,
            status=ContentStatus.REJECTED,
            platform="twitter",
        )
        db_session.commit()

        assert orchestration.is_run_fully_reviewed(db_session, run.id) is True

    def test_approved_article_without_any_post_is_fully_reviewed(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user)
        factories.make_article(
            db_session, user=user, run=run, status=ContentStatus.APPROVED
        )
        db_session.commit()

        assert orchestration.is_run_fully_reviewed(db_session, run.id) is True


def _seed_waiting_review_run_with_approved_posts(
    db_session: Session, secret_store: LocalSecretStore, *, post_count: int = 2
) -> tuple[User, Run, list[SocialPost]]:
    user = factories.make_user(db_session)
    run = factories.make_run(db_session, user=user, status=RunStatus.WAITING_REVIEW)
    article = factories.make_article(
        db_session, user=user, run=run, status=ContentStatus.APPROVED
    )
    platforms = [SocialPlatform.LINKEDIN, SocialPlatform.TWITTER]
    posts = [
        factories.make_social_post(
            db_session,
            article=article,
            status=ContentStatus.APPROVED,
            platform=platforms[index % 2],
        )
        for index in range(post_count)
    ]
    purpose = credentials.oauth_purpose(posts[0].platform)
    secret_ref = secret_store.write(
        build_secret_name(str(user.id), purpose),
        json.dumps({"access_token": "tok-abc", "refresh_token": "refresh-abc"}),
    )
    factories.make_credential_reference(
        db_session,
        user=user,
        purpose=purpose,
        secret_manager_ref=secret_ref,
        status=credentials.STATUS_VALID,
    )
    if post_count > 1:
        purpose_2 = credentials.oauth_purpose(posts[1].platform)
        secret_ref_2 = secret_store.write(
            build_secret_name(str(user.id), purpose_2),
            json.dumps({"access_token": "tok-abc", "refresh_token": "refresh-abc"}),
        )
        factories.make_credential_reference(
            db_session,
            user=user,
            purpose=purpose_2,
            secret_manager_ref=secret_ref_2,
            status=credentials.STATUS_VALID,
        )
    db_session.commit()
    return user, run, posts


class TestResumeAfterReview:
    def test_publishes_all_approved_posts_and_completes_the_run(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store
        )
        publisher = RecordingSocialPublisherClient()

        result = orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        assert result.status == RunStatus.COMPLETED
        assert result.finished_at is not None
        assert len(publisher.calls) == 2
        publications = db_session.scalars(
            select(Publication).where(
                Publication.social_post_id.in_([post.id for post in posts])
            )
        ).all()
        assert all(pub.status == PublicationStatus.PUBLISHED for pub in publications)

    def test_skips_posts_that_are_not_approved(self, db_session: Session) -> None:
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store, post_count=1
        )
        rejected_post = factories.make_social_post(
            db_session,
            article=db_session.get(Article, posts[0].article_id),
            status=ContentStatus.REJECTED,
            platform="twitter",
        )
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        assert len(publisher.calls) == 1
        assert (
            db_session.scalar(
                select(Publication).where(
                    Publication.social_post_id == rejected_post.id
                )
            )
            is None
        )

    def test_skips_a_post_already_published(self, db_session: Session) -> None:
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store, post_count=1
        )
        factories.make_publication(
            db_session,
            social_post=posts[0],
            status=PublicationStatus.PUBLISHED,
            external_post_id="ext-existing",
        )
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        assert publisher.calls == []

    def test_one_posts_permanent_failure_does_not_block_the_other(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store, post_count=2
        )

        class _FailsForOnePlatform:
            def __init__(self) -> None:
                self.calls: list[tuple[SocialPlatform, str, str]] = []

            def publish(
                self, platform: SocialPlatform, *, content: str, access_token: str
            ) -> str:
                self.calls.append((platform, content, access_token))
                if platform == SocialPlatform.LINKEDIN:
                    return FailingSocialPublisherClient().publish(
                        platform, content=content, access_token=access_token
                    )
                return "ext-twitter-1"

        publisher = _FailsForOnePlatform()

        orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        publications = db_session.scalars(
            select(Publication).where(
                Publication.social_post_id.in_([post.id for post in posts])
            )
        ).all()
        statuses = {pub.status for pub in publications}
        assert PublicationStatus.PUBLISHED in statuses
        assert PublicationStatus.FAILED in statuses

    def test_retries_a_transient_failure_and_eventually_succeeds(
        self, db_session: Session
    ) -> None:
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store, post_count=1
        )

        class _FailsOnceThenSucceeds:
            def __init__(self) -> None:
                self.attempts = 0

            def publish(
                self, platform: SocialPlatform, *, content: str, access_token: str
            ) -> str:
                self.attempts += 1
                if self.attempts == 1:
                    return FailingSocialPublisherClient().publish(
                        platform, content=content, access_token=access_token
                    )
                return "ext-retry-success"

        publisher = _FailsOnceThenSucceeds()

        orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        assert publisher.attempts == 2
        publication = db_session.scalar(
            select(Publication).where(Publication.social_post_id == posts[0].id)
        )
        assert publication is not None
        assert publication.status == PublicationStatus.PUBLISHED

    def test_stops_retrying_once_the_credential_expires(
        self, db_session: Session
    ) -> None:
        """Audit de securite, jalon 9 : ne pas rejouer des tentatives dont
        l'issue est deja connue une fois le credential expire."""
        secret_store = LocalSecretStore()
        user, run, posts = _seed_waiting_review_run_with_approved_posts(
            db_session, secret_store, post_count=1
        )
        publisher = FailingSocialPublisherClient(authentication_error=True)

        orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=secret_store,
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        reference = db_session.scalar(select(CredentialReference))
        assert reference is not None
        assert reference.status == credentials.STATUS_EXPIRED

    def test_does_nothing_if_the_run_is_not_waiting_for_review(
        self, db_session: Session
    ) -> None:
        user = factories.make_user(db_session)
        run = factories.make_run(db_session, user=user, status=RunStatus.RUNNING)
        db_session.commit()
        publisher = RecordingSocialPublisherClient()

        result = orchestration.resume_after_review(
            db_session,
            user,
            run,
            publisher=publisher,
            secret_store=LocalSecretStore(),
            oauth_client=StubOAuthClient(),
            sleep=_NO_SLEEP,
        )

        assert result.status == RunStatus.RUNNING
        assert publisher.calls == []

    def test_raises_for_a_run_belonging_to_another_user(
        self, db_session: Session
    ) -> None:
        owner = factories.make_user(db_session)
        run = factories.make_run(
            db_session, user=owner, status=RunStatus.WAITING_REVIEW
        )
        stranger = factories.make_user(db_session)
        db_session.commit()

        with pytest.raises(ValueError):
            orchestration.resume_after_review(
                db_session,
                stranger,
                run,
                publisher=RecordingSocialPublisherClient(),
                secret_store=LocalSecretStore(),
                oauth_client=StubOAuthClient(),
                sleep=_NO_SLEEP,
            )
