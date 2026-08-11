"""Factories de donnees de test.

`17-pratiques-ingenierie.md#donnees-de-test` : fixtures/factories plutot que
donnees codees en dur repetees dans chaque test — DRY applique aux tests
eux-memes.

Chaque factory cree a la demande les dependances qu'on ne lui fournit pas, ce
qui evite de reconstruire toute la chaine
`user -> run -> topic -> prompt -> article` dans chaque test qui n'a besoin que
d'un article.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import (
    Article,
    ArticleSource,
    AuthSession,
    Component,
    CredentialReference,
    EditorialTopic,
    LLMCall,
    LLMProvider,
    Metric,
    MonitoringSignal,
    OneTimeToken,
    PromptVersion,
    Publication,
    Review,
    Run,
    SocialPlatform,
    SocialPost,
    Source,
    SourceCategory,
    User,
    UserLLMConfig,
)

# Garantit l'unicite des champs contraints (email, libelles) sans que chaque
# test ait a inventer une valeur distincte.
_counter = itertools.count(1)


def _next(prefix: str) -> str:
    return f"{prefix}-{next(_counter)}"


def make_user(session: Session, **overrides: object) -> User:
    defaults = {
        "email": f"{_next('user')}@example.com",
        "password_hash": "argon2-hash-de-test",
        "theme_label": "L'IA et son adoption en entreprise",
        "default_llm_provider": LLMProvider.ANTHROPIC,
    }
    user = User(**{**defaults, **overrides})
    session.add(user)
    session.flush()
    return user


def make_auth_session(
    session: Session, *, user: User | None = None, **overrides: object
) -> AuthSession:
    user = user or make_user(session)
    defaults = {
        "user_id": user.id,
        "refresh_token_hash": _next("refresh-hash"),
        "expires_at": datetime.now(UTC) + timedelta(days=30),
    }
    auth_session = AuthSession(**{**defaults, **overrides})
    session.add(auth_session)
    session.flush()
    return auth_session


def make_credential_reference(
    session: Session, *, user: User | None = None, **overrides: object
) -> CredentialReference:
    user = user or make_user(session)
    defaults = {
        "user_id": user.id,
        "purpose": "llm_anthropic",
        "secret_manager_ref": f"user/{user.id}/llm_anthropic",
    }
    credential = CredentialReference(**{**defaults, **overrides})
    session.add(credential)
    session.flush()
    return credential


def make_user_llm_config(
    session: Session,
    *,
    user: User | None = None,
    credential: CredentialReference | None = None,
    **overrides: object,
) -> UserLLMConfig:
    user = user or make_user(session)
    credential = credential or make_credential_reference(session, user=user)
    defaults = {
        "user_id": user.id,
        "provider": LLMProvider.ANTHROPIC,
        "model_name": "claude-sonnet-5",
        "credential_reference_id": credential.id,
    }
    config = UserLLMConfig(**{**defaults, **overrides})
    session.add(config)
    session.flush()
    return config


def make_one_time_token(
    session: Session, *, user: User | None = None, **overrides: object
) -> OneTimeToken:
    defaults = {
        "user_id": user.id if user else None,
        "purpose": "password_reset",
        "token_hash": _next("token-hash"),
        "expires_at": datetime.now(UTC) + timedelta(hours=1),
    }
    token = OneTimeToken(**{**defaults, **overrides})
    session.add(token)
    session.flush()
    return token


def make_source(session: Session, **overrides: object) -> Source:
    defaults = {
        "name": _next("TechCrunch"),
        "url_or_feed": "https://example.test/feed",
        "category": SourceCategory.ACTUALITE_CHAUDE,
    }
    source = Source(**{**defaults, **overrides})
    session.add(source)
    session.flush()
    return source


def make_run(session: Session, *, user: User | None = None, **overrides: object) -> Run:
    user = user or make_user(session)
    run = Run(**{"user_id": user.id, **overrides})
    session.add(run)
    session.flush()
    return run


def make_monitoring_signal(
    session: Session,
    *,
    user: User | None = None,
    run: Run | None = None,
    **overrides: object,
) -> MonitoringSignal:
    run = run or make_run(session, user=user)
    defaults = {
        "user_id": run.user_id,
        "run_id": run.id,
        "title": _next("Signal"),
        "url": f"https://example.test/{_next('article')}",
        "summary": "Resume court, jamais de citation longue.",
    }
    signal = MonitoringSignal(**{**defaults, **overrides})
    session.add(signal)
    session.flush()
    return signal


def make_editorial_topic(
    session: Session, *, user: User | None = None, **overrides: object
) -> EditorialTopic:
    user = user or make_user(session)
    defaults = {"user_id": user.id, "angle_label": _next("ROI de l'adoption IA")}
    topic = EditorialTopic(**{**defaults, **overrides})
    session.add(topic)
    session.flush()
    return topic


def make_prompt_version(session: Session, **overrides: object) -> PromptVersion:
    defaults = {
        "component": "article_generation",
        "version_label": _next("v"),
        "content": "Tu es un redacteur specialise...",
    }
    prompt_version = PromptVersion(**{**defaults, **overrides})
    session.add(prompt_version)
    session.flush()
    return prompt_version


def make_article(
    session: Session,
    *,
    user: User | None = None,
    run: Run | None = None,
    topic: EditorialTopic | None = None,
    prompt_version: PromptVersion | None = None,
    **overrides: object,
) -> Article:
    user = user or make_user(session)
    run = run or make_run(session, user=user)
    topic = topic or make_editorial_topic(session, user=user)
    prompt_version = prompt_version or make_prompt_version(session)
    defaults = {
        "user_id": user.id,
        "run_id": run.id,
        "topic_id": topic.id,
        "prompt_version_id": prompt_version.id,
        "llm_provider_used": LLMProvider.ANTHROPIC,
        "title": _next("Titre"),
        "body_markdown": "# Titre\n\nCorps de l'article.",
    }
    article = Article(**{**defaults, **overrides})
    session.add(article)
    session.flush()
    return article


def make_article_source(
    session: Session,
    *,
    article: Article,
    monitoring_signal: MonitoringSignal | None = None,
) -> ArticleSource:
    monitoring_signal = monitoring_signal or make_monitoring_signal(
        session, user_id=article.user_id, run_id=article.run_id
    )
    link = ArticleSource(
        article_id=article.id, monitoring_signal_id=monitoring_signal.id
    )
    session.add(link)
    session.flush()
    return link


def make_social_post(
    session: Session, *, article: Article | None = None, **overrides: object
) -> SocialPost:
    article = article or make_article(session)
    defaults = {
        "article_id": article.id,
        "platform": SocialPlatform.LINKEDIN,
        "prompt_version_id": article.prompt_version_id,
        "content": "Accroche du post.",
    }
    post = SocialPost(**{**defaults, **overrides})
    session.add(post)
    session.flush()
    return post


def make_publication(
    session: Session, *, social_post: SocialPost | None = None, **overrides: object
) -> Publication:
    social_post = social_post or make_social_post(session)
    defaults = {"social_post_id": social_post.id, "platform": social_post.platform}
    publication = Publication(**{**defaults, **overrides})
    session.add(publication)
    session.flush()
    return publication


def make_metric(
    session: Session, *, publication: Publication | None = None, **overrides: object
) -> Metric:
    publication = publication or make_publication(session)
    defaults = {"publication_id": publication.id, "impressions": 1000, "likes": 42}
    metric = Metric(**{**defaults, **overrides})
    session.add(metric)
    session.flush()
    return metric


def make_llm_call(
    session: Session, *, user: User | None = None, **overrides: object
) -> LLMCall:
    user = user or make_user(session)
    defaults = {
        "user_id": user.id,
        "component": Component.ARTICLE_GENERATION.value,
        "provider": LLMProvider.ANTHROPIC,
        "model_name": "claude-sonnet-5",
        "input_tokens": 100,
        "output_tokens": 50,
        "total_tokens": 150,
        "cost_estimate": Decimal("0.001"),
    }
    call = LLMCall(**{**defaults, **overrides})
    session.add(call)
    session.flush()
    return call


def make_review(
    session: Session,
    *,
    user: User | None = None,
    article: Article | None = None,
    **overrides: object,
) -> Review:
    article = article or make_article(session, user=user)
    defaults = {
        "user_id": article.user_id,
        "target_type": "article",
        "target_id": article.id,
        "action": "approved",
    }
    review = Review(**{**defaults, **overrides})
    session.add(review)
    session.flush()
    return review
