"""Journal des corrections (`11-backend-api.md#post-mortem`).

Lecture seule : les `corrections` sont creees par les endpoints de revue
(`08-post-mortem.md#mecanique`), jamais directement.

`corrections` ne porte pas de `user_id` — son isolation passe par une jointure
vers `reviews.user_id`. C'est le type de chemin sur lequel une fuite
cross-tenant est la plus facile a introduire par omission.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.dependencies import CurrentUser
from app.models import Correction, CorrectionType, Review

router = APIRouter(prefix="/corrections", tags=["post-mortem"])

SessionDep = Annotated[Session, Depends(get_session)]


class CorrectionResponse(BaseModel):
    id: uuid.UUID
    review_id: uuid.UUID
    correction_type: CorrectionType
    summary: str
    created_at: datetime


@router.get("")
def list_corrections(
    session: SessionDep,
    current_user: CurrentUser,
    correction_type: Annotated[CorrectionType | None, Query()] = None,
) -> list[CorrectionResponse]:
    query = (
        select(Correction)
        .join(Review, Review.id == Correction.review_id)
        # L'isolation tient entierement a cette clause : `corrections` n'a pas
        # de `user_id` propre.
        .where(Review.user_id == current_user.id)
    )
    if correction_type is not None:
        query = query.where(Correction.correction_type == correction_type)

    corrections = session.scalars(query.order_by(Correction.created_at.desc())).all()

    return [
        CorrectionResponse(
            id=correction.id,
            review_id=correction.review_id,
            correction_type=correction.correction_type,
            summary=correction.summary,
            created_at=correction.created_at,
        )
        for correction in corrections
    ]
