"""Lecture, edition et revue des articles (`11-backend-api.md`).

`03-generation-article.md#contrat-de-sortie`,
`05-revue-humaine.md#revue-de-l-article-obligatoire-en-premier`.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.errors import ApiError
from app.models import (
    TARGET_TYPE_ARTICLE,
    Article,
    ArticleSource,
    ContentStatus,
    Correction,
    MonitoringSignal,
    Review,
    SocialPost,
)
from app.schemas.generation import (
    ArticleListResponse,
    ArticleResponse,
    ArticleSourceOut,
    ArticleUpdate,
    ContentStatusOut,
    SocialPostResponse,
)
from app.schemas.review import ReviewAction, ReviewCreate, ReviewResponse
from app.services import orchestration
from app.services.dispatcher import JobDispatcher, get_job_dispatcher

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/articles", tags=["articles"])

SessionDep = Annotated[Session, Depends(get_session)]
DispatcherDep = Annotated[JobDispatcher, Depends(get_job_dispatcher)]


def _to_response(
    article: Article, sources: list[ArticleSourceOut] | None = None
) -> ArticleResponse:
    return ArticleResponse(
        id=article.id,
        run_id=article.run_id,
        topic_id=article.topic_id,
        prompt_version_id=article.prompt_version_id,
        llm_provider_used=article.llm_provider_used,
        title=article.title,
        body_markdown=article.body_markdown,
        status=ContentStatusOut(article.status.value),
        created_at=article.created_at,
        sources=sources or [],
    )


def _fetch_sources(
    session: Session, article_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[ArticleSourceOut]]:
    """Signaux de veille effectivement cites, groupes par article.

    Isolation implicite : `article_ids` provient toujours d'articles deja
    filtres sur `Article.user_id == current_user.id` par l'appelant — cette
    fonction ne fait que joindre `article_sources` a `monitoring_signals`
    pour ces identifiants precis, jamais une requete plus large.
    """
    if not article_ids:
        return {}

    rows = session.execute(
        select(
            ArticleSource.article_id,
            MonitoringSignal.id,
            MonitoringSignal.url,
            MonitoringSignal.title,
        )
        .join(
            MonitoringSignal,
            MonitoringSignal.id == ArticleSource.monitoring_signal_id,
        )
        .where(ArticleSource.article_id.in_(article_ids))
    ).all()

    grouped: dict[uuid.UUID, list[ArticleSourceOut]] = {}
    for article_id, signal_id, url, title in rows:
        grouped.setdefault(article_id, []).append(
            ArticleSourceOut(id=signal_id, url=url, title=title)
        )
    return grouped


def _social_post_to_response(post: SocialPost) -> SocialPostResponse:
    return SocialPostResponse(
        id=post.id,
        article_id=post.article_id,
        platform=post.platform,
        prompt_version_id=post.prompt_version_id,
        content=post.content,
        status=ContentStatusOut(post.status.value),
        created_at=post.created_at,
    )


def _get_owned_article(
    session: Session, user: CurrentUser, article_id: uuid.UUID
) -> Article:
    """404 — et non 403 — pour un article d'un autre tenant.

    (`11-backend-api.md#application-de-la-dependance-d-authentification`).
    """
    article = session.scalar(
        select(Article).where(Article.id == article_id, Article.user_id == user.id)
    )
    if article is None:
        raise ApiError(
            status_code=404, error_code="not_found", message="Article introuvable."
        )
    return article


@router.get("")
def list_articles(
    session: SessionDep,
    current_user: CurrentUser,
    article_status: Annotated[ContentStatusOut | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ArticleListResponse:
    conditions = [Article.user_id == current_user.id]
    if article_status is not None:
        conditions.append(Article.status == ContentStatus(article_status.value))

    total = (
        session.scalar(select(func.count()).select_from(Article).where(*conditions))
        or 0
    )
    articles = session.scalars(
        select(Article)
        .where(*conditions)
        .order_by(Article.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    sources_by_article = _fetch_sources(session, [article.id for article in articles])

    return ArticleListResponse(
        items=[
            _to_response(article, sources_by_article.get(article.id))
            for article in articles
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{article_id}")
def read_article(
    article_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> ArticleResponse:
    article = _get_owned_article(session, current_user, article_id)
    sources = _fetch_sources(session, [article.id]).get(article.id)
    return _to_response(article, sources)


@router.patch("/{article_id}")
def update_article(
    article_id: uuid.UUID,
    payload: ArticleUpdate,
    session: SessionDep,
    current_user: CurrentUser,
) -> ArticleResponse:
    """Edition manuelle directe — independante du flux de revue.

    Voir `app/schemas/generation.py`, `ArticleUpdate` pour la distinction
    avec `POST /articles/{id}/review` (action `edited`).
    """
    article = _get_owned_article(session, current_user, article_id)

    if payload.title is not None:
        article.title = payload.title.strip()
    if payload.body_markdown is not None:
        article.body_markdown = payload.body_markdown.strip()

    session.flush()
    sources = _fetch_sources(session, [article.id]).get(article.id)
    return _to_response(article, sources)


@router.get("/{article_id}/social-posts")
def list_article_social_posts(
    article_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> list[SocialPostResponse]:
    article = _get_owned_article(session, current_user, article_id)
    posts = session.scalars(
        select(SocialPost)
        .where(SocialPost.article_id == article.id)
        .order_by(SocialPost.created_at)
    ).all()
    return [_social_post_to_response(post) for post in posts]


@router.post("/{article_id}/review", status_code=status.HTTP_201_CREATED)
def review_article(
    article_id: uuid.UUID,
    payload: ReviewCreate,
    session: SessionDep,
    current_user: CurrentUser,
    dispatcher: DispatcherDep,
) -> ReviewResponse:
    """`05-revue-humaine.md#revue-de-l-article-obligatoire-en-premier`.

    Trois actions : `approved` et `edited` approuvent (`edited` remplace au
    passage `body_markdown` par `edited_content`) ; `rejected` rejette et
    **cascade** sur les `social_posts` derives, qui ne sont plus pertinents.

    Un rejet ne laisse plus rien en attente de revue pour ce run : la reprise
    de l'etape 6 est declenchee ici meme (`is_run_fully_reviewed`), qui
    termine le run sans rien publier
    (`05-revue-humaine.md#semantique-de-runs-status-completed` : `completed`
    ne signifie pas publie — `orchestration.py` la fixe, ce routeur ne la
    fixe plus lui-meme depuis le jalon 9).
    """
    article = _get_owned_article(session, current_user, article_id)

    if article.status != ContentStatus.DRAFT:
        raise ApiError(
            status_code=409,
            error_code="article_not_reviewable",
            message="Cet article n'est plus en attente de revue.",
        )

    if payload.action == ReviewAction.EDITED:
        # Garanti non None par `ReviewCreate._check_conditional_fields`.
        assert payload.edited_content is not None
        article.body_markdown = payload.edited_content.strip()
        article.status = ContentStatus.APPROVED
    elif payload.action == ReviewAction.APPROVED:
        article.status = ContentStatus.APPROVED
    else:
        article.status = ContentStatus.REJECTED
        session.execute(
            update(SocialPost)
            .where(SocialPost.article_id == article.id)
            .values(status=ContentStatus.REJECTED)
        )

    review = Review(
        user_id=current_user.id,
        target_type=TARGET_TYPE_ARTICLE,
        target_id=article.id,
        action=payload.action.value,
        edited_content=(
            payload.edited_content if payload.action == ReviewAction.EDITED else None
        ),
        comment=payload.comment,
    )
    session.add(review)
    session.flush()

    if payload.correction_type is not None:
        # Garanti non None par le validateur (tout ou rien avec correction_type).
        assert payload.summary is not None
        session.add(
            Correction(
                review_id=review.id,
                correction_type=payload.correction_type,
                summary=payload.summary,
            )
        )
        session.flush()

    response = ReviewResponse(
        id=review.id,
        target_type=review.target_type,
        target_id=review.target_id,
        action=ReviewAction(review.action),
        edited_content=review.edited_content,
        comment=review.comment,
        reviewed_at=review.reviewed_at,
    )

    if orchestration.is_run_fully_reviewed(session, article.run_id):
        # Commit explicite : le dispatcher ouvre sa propre session pour
        # executer le job (`app/services/dispatcher.py`, docstring de
        # `SynchronousJobDispatcher`), elle doit pouvoir lire cette revue.
        session.commit()
        try:
            dispatcher.resume(current_user.id, article.run_id)
        except Exception:
            # La revue est deja committee : un echec de reprise (dispatcher
            # indisponible, panne de plateforme) ne doit jamais faire echouer
            # la revue elle-meme, qui n'a rien a voir avec la publication
            # (audit de securite, jalon 9). Le run reste `waiting_review`
            # jusqu'a une reprise manuelle (`app/cli/resume_run.py`) — limite
            # documentee de ce jalon, cf. `specs/coherence-log.md`.
            logger.exception(
                "Echec de reprise du run %s apres revue de l'article %s.",
                article.run_id,
                article.id,
            )

    return response
