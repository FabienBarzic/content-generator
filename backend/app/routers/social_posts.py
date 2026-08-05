"""Lecture, edition, revue et publication des posts sociaux (`11-backend-api.md`).

`04-declinaison-sociale.md#contrat-de-sortie`,
`05-revue-humaine.md#revue-des-posts-sociaux-apres-approbation-de`,
`06-publication-api.md`.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.errors import ApiError
from app.models import (
    TARGET_TYPE_SOCIAL_POST,
    Article,
    ContentStatus,
    Correction,
    Metric,
    Publication,
    Review,
    SocialPost,
)
from app.schemas.generation import (
    ContentStatusOut,
    SocialPostResponse,
    SocialPostUpdate,
)
from app.schemas.metrics import MetricResponse
from app.schemas.publication import PublicationResponse
from app.schemas.review import ReviewAction, ReviewCreate, ReviewResponse
from app.services import orchestration
from app.services import publication as publication_service
from app.services.dispatcher import JobDispatcher, get_job_dispatcher

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/social-posts", tags=["posts sociaux"])

SessionDep = Annotated[Session, Depends(get_session)]
DispatcherDep = Annotated[JobDispatcher, Depends(get_job_dispatcher)]


def _to_response(post: SocialPost) -> SocialPostResponse:
    return SocialPostResponse(
        id=post.id,
        article_id=post.article_id,
        platform=post.platform,
        prompt_version_id=post.prompt_version_id,
        content=post.content,
        status=ContentStatusOut(post.status.value),
        created_at=post.created_at,
    )


def _publication_to_response(pub: Publication) -> PublicationResponse:
    return PublicationResponse(
        id=pub.id,
        social_post_id=pub.social_post_id,
        platform=pub.platform,
        status=pub.status,
        external_post_id=pub.external_post_id,
        published_at=pub.published_at,
        error_message=pub.error_message,
    )


def _get_owned_social_post(
    session: Session, user: CurrentUser, post_id: uuid.UUID
) -> SocialPost:
    """Isolation par jointure : `social_posts` ne porte pas de `user_id`
    propre (`app/models/generation.py`, docstring de module).
    """
    post = session.scalar(
        select(SocialPost)
        .join(Article, Article.id == SocialPost.article_id)
        .where(SocialPost.id == post_id, Article.user_id == user.id)
    )
    if post is None:
        raise ApiError(
            status_code=404, error_code="not_found", message="Post introuvable."
        )
    return post


@router.get("/{social_post_id}")
def read_social_post(
    social_post_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> SocialPostResponse:
    return _to_response(_get_owned_social_post(session, current_user, social_post_id))


@router.patch("/{social_post_id}")
def update_social_post(
    social_post_id: uuid.UUID,
    payload: SocialPostUpdate,
    session: SessionDep,
    current_user: CurrentUser,
) -> SocialPostResponse:
    post = _get_owned_social_post(session, current_user, social_post_id)

    if payload.content is not None:
        post.content = payload.content.strip()

    session.flush()
    return _to_response(post)


@router.post("/{social_post_id}/review", status_code=status.HTTP_201_CREATED)
def review_social_post(
    social_post_id: uuid.UUID,
    payload: ReviewCreate,
    session: SessionDep,
    current_user: CurrentUser,
    dispatcher: DispatcherDep,
) -> ReviewResponse:
    """`05-revue-humaine.md#revue-des-posts-sociaux-apres-approbation-de`.

    La revue d'un post n'a de sens qu'apres approbation de l'article dont il
    derive — un article rejete a deja fait passer ses posts a `rejected` en
    cascade (`app/routers/articles.py`), donc ce garde-fou couvre surtout le
    cas d'un article encore en attente de sa propre revue.
    """
    post = _get_owned_social_post(session, current_user, social_post_id)

    article = session.get(Article, post.article_id)
    if article is None or article.status != ContentStatus.APPROVED:
        raise ApiError(
            status_code=409,
            error_code="article_not_approved",
            message="L'article associe doit etre approuve avant de revoir ses posts.",
        )

    if post.status != ContentStatus.DRAFT:
        raise ApiError(
            status_code=409,
            error_code="social_post_not_reviewable",
            message="Ce post n'est plus en attente de revue.",
        )

    if payload.action == ReviewAction.EDITED:
        assert payload.edited_content is not None
        post.content = payload.edited_content.strip()
        post.status = ContentStatus.APPROVED
    elif payload.action == ReviewAction.APPROVED:
        post.status = ContentStatus.APPROVED
    else:
        post.status = ContentStatus.REJECTED

    review = Review(
        user_id=current_user.id,
        target_type=TARGET_TYPE_SOCIAL_POST,
        target_id=post.id,
        action=payload.action.value,
        edited_content=(
            payload.edited_content if payload.action == ReviewAction.EDITED else None
        ),
        comment=payload.comment,
    )
    session.add(review)
    session.flush()

    if payload.correction_type is not None:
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
            # Meme raisonnement que `app/routers/articles.py:review_article` :
            # la revue est deja committee, un echec de reprise ne doit pas lui
            # etre impute (audit de securite, jalon 9).
            logger.exception(
                "Echec de reprise du run %s apres revue du post %s.",
                article.run_id,
                post.id,
            )

    return response


@router.get("/{social_post_id}/publication")
def read_publication(
    social_post_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> PublicationResponse:
    post = _get_owned_social_post(session, current_user, social_post_id)
    pub = session.scalar(
        select(Publication).where(Publication.social_post_id == post.id)
    )
    if pub is None:
        raise ApiError(
            status_code=404,
            error_code="not_found",
            message="Aucune publication pour ce post.",
        )
    return _publication_to_response(pub)


@router.get("/{social_post_id}/metrics")
def read_social_post_metrics(
    social_post_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> list[MetricResponse]:
    """`07-mesure-performance.md#utilisation-des-metriques-collectees`.

    Historique complet, pas seulement le dernier releve : plusieurs
    enregistrements `metrics` par post, distingues par `collected_at`
    (`#principes`, collecte differee et repetee, pas figee).
    """
    post = _get_owned_social_post(session, current_user, social_post_id)
    metrics = session.scalars(
        select(Metric)
        .join(Publication, Publication.id == Metric.publication_id)
        .where(Publication.social_post_id == post.id)
        .order_by(Metric.collected_at)
    ).all()
    return [
        MetricResponse(
            id=metric.id,
            publication_id=metric.publication_id,
            collected_at=metric.collected_at,
            impressions=metric.impressions,
            likes=metric.likes,
            comments=metric.comments,
            shares=metric.shares,
            clicks=metric.clicks,
            engagement_rate=metric.engagement_rate,
        )
        for metric in metrics
    ]


@router.post("/{social_post_id}/publish", status_code=status.HTTP_202_ACCEPTED)
def publish_social_post(
    social_post_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> PublicationResponse:
    """`06-publication-api.md#sequencement-par-post-social-approuve`, etapes 1-3.

    Valide l'etat et cree la publication en `pending` ; l'appel reel a l'API
    de la plateforme est delegue a l'orchestration, jamais realise depuis cet
    endpoint (`11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat`).
    """
    post = _get_owned_social_post(session, current_user, social_post_id)
    pub = publication_service.create_pending_publication(session, post)
    return _publication_to_response(pub)
