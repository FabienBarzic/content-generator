"""Endpoint de sante, non authentifie.

Seule route publique hors `/auth/*` : elle ne lit aucune donnee applicative,
donc n'a pas de `user_id` a isoler.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    database: str


@router.get("/health", response_model=HealthResponse)
def health(session: Annotated[Session, Depends(get_session)]) -> HealthResponse:
    """Verifie que le process repond et que PostgreSQL est joignable."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise ApiError(
            status_code=503,
            error_code="database_unavailable",
            message="Base de donnees injoignable.",
        ) from exc

    return HealthResponse(status="ok", database="ok")
