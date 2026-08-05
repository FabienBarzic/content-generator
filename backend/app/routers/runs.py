"""Endpoints des runs (`11-backend-api.md#runs-orchestration`).

Le backend **lit** l'etat des runs mais ne les execute pas : toute action
impliquant un appel LLM ou une publication passe par la table `runs`, jamais
par un appel direct depuis un endpoint (`11-backend-api.md#principes`).
`POST /runs/trigger` valide donc l'etat et le quota, puis delegue au
composant d'orchestration.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.dependencies import CurrentUser
from app.errors import ApiError
from app.models import Run, RunStatus
from app.schemas.runs import RunListResponse, RunResponse
from app.services import auth
from app.services.dispatcher import JobDispatcher, get_job_dispatcher

router = APIRouter(prefix="/runs", tags=["runs"])

SessionDep = Annotated[Session, Depends(get_session)]
DispatcherDep = Annotated[JobDispatcher, Depends(get_job_dispatcher)]


def _to_response(run: Run) -> RunResponse:
    return RunResponse(
        id=run.id,
        status=run.status,
        current_step=run.current_step,
        started_at=run.started_at,
        finished_at=run.finished_at,
        error_message=run.error_message,
    )


@router.get("")
def list_runs(
    session: SessionDep,
    current_user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RunListResponse:
    owned = Run.user_id == current_user.id

    total = session.scalar(select(func.count()).select_from(Run).where(owned)) or 0
    runs = session.scalars(
        select(Run)
        .where(owned)
        .order_by(Run.started_at.desc().nullslast(), Run.id)
        .limit(limit)
        .offset(offset)
    ).all()

    return RunListResponse(
        items=[_to_response(run) for run in runs],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{run_id}")
def read_run(
    run_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> RunResponse:
    run = session.scalar(
        select(Run).where(Run.id == run_id, Run.user_id == current_user.id)
    )
    if run is None:
        # 404 et non 403 pour un run d'un autre tenant.
        raise ApiError(
            status_code=404, error_code="not_found", message="Run introuvable."
        )
    return _to_response(run)


@router.post("/trigger", status_code=status.HTTP_202_ACCEPTED)
def trigger_run(
    session: SessionDep, current_user: CurrentUser, dispatcher: DispatcherDep
) -> RunResponse:
    """Declenche un run hors cron.

    Deux gardes, toutes deux exigees par les specs :

    - **Un seul run actif par utilisateur**
      (`11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat`). La meme
      regle est reappliquee cote job (`10-orchestration-jobs.md#principes`) :
      defense en profondeur assumee, ne pas la retirer ici au pretexte qu'elle
      existe la-bas.
    - **Quota par periode**, contre l'abus de cout LLM
      (`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
    """
    settings = get_settings()

    if not auth.is_onboarding_complete(session, current_user):
        # Sans thematique ni credential valide, le run echouerait a la premiere
        # etape apres avoir consomme un creneau de quota
        # (`13-auth-multi-tenant.md#inscription-onboarding`).
        raise ApiError(
            status_code=409,
            error_code="onboarding_incomplete",
            message=(
                "Definissez votre thematique et configurez un fournisseur LLM "
                "avant de lancer un run."
            ),
        )

    since = datetime.now(UTC) - timedelta(days=settings.manual_run_quota_window_days)
    recent = (
        session.scalar(
            select(func.count())
            .select_from(Run)
            .where(Run.user_id == current_user.id, Run.started_at >= since)
        )
        or 0
    )
    if recent >= settings.manual_run_quota:
        raise ApiError(
            status_code=429,
            error_code="run_quota_exceeded",
            message=(
                f"Quota de {settings.manual_run_quota} declenchements manuels "
                f"par {settings.manual_run_quota_window_days} jours atteint."
            ),
        )

    run = Run(
        user_id=current_user.id,
        status=RunStatus.PENDING,
        started_at=datetime.now(UTC),
    )
    session.add(run)
    try:
        session.flush()
    except IntegrityError as exc:
        # « Un seul run actif par utilisateur », garanti par l'index unique
        # partiel `uq_runs_one_active_per_user` plutot que par une lecture
        # prealable : deux requetes concurrentes liraient toutes deux l'absence
        # de run actif et en creeraient chacune un.
        session.rollback()
        raise ApiError(
            status_code=409,
            error_code="run_already_active",
            message="Un run est deja en cours pour ce compte.",
        ) from exc

    # Commit explicite : le dispatcher (`SynchronousJobDispatcher` en v1)
    # ouvre sa propre session pour executer le job — une session distincte ne
    # verrait pas cette ecriture tant qu'elle n'est pas committee (meme
    # raisonnement que `app/services/llm_calls.py`, docstring de module).
    session.commit()

    # Reponse construite **avant** l'appel au dispatcher, jamais apres : ce
    # dernier bloque en v1 (`app/services/dispatcher.py`, docstring de
    # `SynchronousJobDispatcher`) mais le contrat `202 Accepted` ne doit pas en
    # dependre — la reponse doit rester la meme le jour ou le dispatcher
    # devient reellement asynchrone (jalon de deploiement).
    response = _to_response(run)
    dispatcher.dispatch(current_user.id)
    return response
