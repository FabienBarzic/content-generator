"""Declenchement du job d'orchestration
(`10-orchestration-jobs.md#declenchement-manuel`).

`JobDispatcher` est le seul point que `app/routers/runs.py` et les endpoints
de revue (`app/routers/articles.py`, `app/routers/social_posts.py`) doivent
appeler pour declencher une execution — jamais `orchestration.run_weekly_job`
ou `orchestration.resume_after_review` directement, pour que ces points
d'entree partagent la meme voie que le futur cron Scaleway
(`#declenchement-manuel` : « le meme job et les memes parametres que le cron
hebdomadaire — pas de code duplique »).

**Deux methodes distinctes, jamais une seule** (audit de securite, jalon 9) :
`dispatch(user_id)` demarre/poursuit la generation (etapes 1 a 4) pour le run
actif de l'utilisateur ; `resume(user_id, run_id)` reprend precisement le
`run_id` donne apres sa derniere revue (etape 6). Les fusionner en un seul
`dispatch(user_id)` permettait a la reprise de revue de creer et executer un
tout nouveau run — hors du quota de declenchement manuel — des qu'aucun run
`waiting_review` n'etait trouve (bug corrige dans ce jalon, voir
`app/services/orchestration.py`).

**`SynchronousJobDispatcher` est un pis-aller assume, pas l'implementation
cible.** `10-orchestration-jobs.md` prevoit l'API Scaleway Serverless Jobs ;
le client reel arrive au jalon de deploiement, une fois le compte Scaleway
disponible pour le tester. En attendant, cette implementation execute le job
en process, dans le thread de la requete HTTP qui l'a declenche — ce qui la
bloque jusqu'a la fin du job (potentiellement plusieurs appels LLM et de
recherche). Assume comme un compromis de developpement documente, pas corrige
dans ce jalon (voir `specs/coherence-log.md`, entree du jalon 9).

Les dependances specifiques a la publication (`publisher`) ne sont construites
qu'a l'interieur de `resume()`, jamais a la resolution de la dependance
FastAPI elle-meme : un audit de securite (jalon 9) a signale qu'un
`get_social_publisher_client()` *fail closed* invoque a chaque requete des
endpoints de revue rendait ces endpoints entierement indisponibles en
production, alors que la grande majorite des revues ne declenchent jamais
`resume()` (un contenu reste `draft` la plupart du temps).
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Protocol

from fastapi import Depends

from app.config import get_settings
from app.db import SessionLocal
from app.models import Run, User
from app.services import orchestration
from app.services.llm_provider import resolve_llm_provider
from app.services.providers import OAuthClient, get_oauth_client
from app.services.publication_doubles import get_social_publisher_client
from app.services.search_tavily import TavilyWebSearchClient
from app.services.secrets import SecretStore, get_secret_store

logger = logging.getLogger(__name__)


class JobDispatcher(Protocol):
    def dispatch(self, user_id: uuid.UUID) -> None:
        """Demarre ou poursuit la generation (etapes 1 a 4) pour le run actif
        de cet utilisateur. Ne touche jamais un run `waiting_review`."""
        ...

    def resume(self, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
        """Reprend l'etape 6 (publication) pour ce run precis, apres que
        l'appelant a confirme qu'il est entierement revu."""
        ...


@dataclass
class SynchronousJobDispatcher:
    """Execute le job en process, immediatement.

    Ouvre sa **propre** session (`SessionLocal`) a chaque appel, independante
    de celle de l'appelant — meme raisonnement que
    `app/services/llm_calls.py:_persist` : le job doit survivre a un rollback
    ulterieur de la requete HTTP qui l'a declenche (ex. une erreur non liee,
    apres coup), et inversement un echec du job ne doit pas annuler ce que la
    requete HTTP a deja fait.
    """

    secret_store: SecretStore
    oauth_client: OAuthClient
    sleep: Callable[[float], None] = time.sleep

    def dispatch(self, user_id: uuid.UUID) -> None:
        session = SessionLocal()
        try:
            user = session.get(User, user_id)
            if user is None:
                logger.warning("dispatch: utilisateur %s introuvable.", user_id)
                return
            settings = get_settings()
            orchestration.run_weekly_job(
                session,
                user,
                search_client=TavilyWebSearchClient(
                    api_key=settings.web_search_api_key
                ),
                resolve_provider=partial(
                    resolve_llm_provider, secret_store=self.secret_store
                ),
            )
        finally:
            session.close()

    def resume(self, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
        session = SessionLocal()
        try:
            user = session.get(User, user_id)
            run = session.get(Run, run_id)
            if user is None or run is None:
                logger.warning(
                    "resume: utilisateur %s ou run %s introuvable.", user_id, run_id
                )
                return
            orchestration.resume_after_review(
                session,
                user,
                run,
                publisher=get_social_publisher_client(),
                secret_store=self.secret_store,
                oauth_client=self.oauth_client,
                sleep=self.sleep,
            )
        finally:
            session.close()


def get_job_dispatcher(
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
    oauth_client: Annotated[OAuthClient, Depends(get_oauth_client)],
) -> JobDispatcher:
    """Dependance FastAPI fournissant le dispatcher.

    Construction volontairement legere (aucun appel a
    `get_social_publisher_client`, resolu seulement dans `resume()`) — voir
    la docstring de module. Point de substitution unique pour le jalon de
    deploiement : brancher `ScalewayJobDispatcher` ici suffira, sans toucher
    aux appelants (`app/routers/runs.py`, `app/routers/articles.py`,
    `app/routers/social_posts.py`).
    """
    return SynchronousJobDispatcher(
        secret_store=secret_store, oauth_client=oauth_client
    )
