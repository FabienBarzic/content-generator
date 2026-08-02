"""CRUD du calendrier editorial (`11-backend-api.md#calendrier-editorial`).

**Ce fichier sert de modele de reference** pour les routeurs a ecrire ensuite :
il montre le filtrage systematique par `current_user.id`, la resolution d'une
ressource par identifiant avec 404 (et non 403) pour un autre tenant, et les
conflits d'etat en 409.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.errors import ApiError
from app.models import EditorialTopic
from app.schemas.editorial import (
    ALLOWED_TRANSITIONS,
    TopicCreate,
    TopicResponse,
    TopicStatus,
    TopicUpdate,
)

router = APIRouter(prefix="/editorial-topics", tags=["calendrier editorial"])

SessionDep = Annotated[Session, Depends(get_session)]


def _to_response(topic: EditorialTopic) -> TopicResponse:
    return TopicResponse(
        id=topic.id,
        angle_label=topic.angle_label,
        status=TopicStatus(topic.status),
        weight=topic.weight,
        last_used_at=topic.last_used_at,
        created_at=topic.created_at,
    )


def _get_owned_topic(
    session: Session, user: CurrentUser, topic_id: uuid.UUID
) -> EditorialTopic:
    """Resout un sujet appartenant a l'utilisateur courant.

    Renvoie 404 — et non 403 — si le sujet existe mais appartient a un autre
    tenant : repondre 403 confirmerait son existence a un tiers
    (`11-backend-api.md#application-de-la-dependance-d-authentification`).
    """
    topic = session.scalar(
        select(EditorialTopic).where(
            EditorialTopic.id == topic_id,
            EditorialTopic.user_id == user.id,
        )
    )
    if topic is None:
        raise ApiError(
            status_code=404,
            error_code="not_found",
            message="Sujet introuvable.",
        )
    return topic


def _apply_status(topic: EditorialTopic, target: TopicStatus) -> None:
    """Applique un changement de statut, si la transition est autorisee.

    Valider la transition et non le seul etat de depart : sans cela, un sujet
    `planifie` pouvait revenir a `a_traiter` puis etre supprime, contournant la
    garde de suppression en deux appels.
    """
    current = TopicStatus(topic.status)
    if target == current:
        return

    if target not in ALLOWED_TRANSITIONS[current]:
        raise ApiError(
            status_code=409,
            error_code="invalid_status_transition",
            message=f"Transition {current.value} vers {target.value} interdite.",
        )
    topic.status = target.value


@router.get("")
def list_topics(
    session: SessionDep,
    current_user: CurrentUser,
    topic_status: Annotated[TopicStatus | None, Query(alias="status")] = None,
) -> list[TopicResponse]:
    query = select(EditorialTopic).where(EditorialTopic.user_id == current_user.id)
    if topic_status is not None:
        query = query.where(EditorialTopic.status == topic_status.value)

    topics = session.scalars(
        query.order_by(EditorialTopic.weight.desc(), EditorialTopic.created_at)
    ).all()
    return [_to_response(topic) for topic in topics]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_topic(
    payload: TopicCreate, session: SessionDep, current_user: CurrentUser
) -> TopicResponse:
    topic = EditorialTopic(
        user_id=current_user.id,
        angle_label=payload.angle_label.strip(),
        weight=payload.weight,
    )
    session.add(topic)
    session.flush()
    return _to_response(topic)


@router.patch("/{topic_id}")
def update_topic(
    topic_id: uuid.UUID,
    payload: TopicUpdate,
    session: SessionDep,
    current_user: CurrentUser,
) -> TopicResponse:
    topic = _get_owned_topic(session, current_user, topic_id)

    if topic.status == TopicStatus.TRAITE.value:
        # Conflit d'etat explicitement liste par
        # `11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat` : un sujet
        # deja traite a servi a produire un article, le modifier fausserait la
        # tracabilite de cette generation.
        raise ApiError(
            status_code=409,
            error_code="topic_already_processed",
            message="Un sujet deja traite n'est plus modifiable.",
        )

    if payload.angle_label is not None:
        topic.angle_label = payload.angle_label.strip()
    if payload.weight is not None:
        topic.weight = payload.weight
    if payload.status is not None:
        _apply_status(topic, payload.status)

    session.flush()
    return _to_response(topic)


@router.delete("/{topic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_topic(
    topic_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> None:
    topic = _get_owned_topic(session, current_user, topic_id)

    if topic.status != TopicStatus.A_TRAITER.value:
        # `11-backend-api.md#calendrier-editorial` : suppression uniquement si
        # `status = a_traiter`. Un sujet `planifie` est rattache a un run en
        # cours, un sujet `traite` a un article existant.
        raise ApiError(
            status_code=409,
            error_code="topic_not_deletable",
            message="Seul un sujet a traiter peut etre supprime.",
        )

    session.delete(topic)
    session.flush()
