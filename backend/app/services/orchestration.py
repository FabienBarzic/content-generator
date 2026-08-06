"""Sequencement du run hebdomadaire (`10-orchestration-jobs.md`).

Deux points d'entree distincts, jamais confondus (audit de securite,
jalon 9 : les confondre permettait de contourner le quota de declenchement
manuel et de clore un run jamais revu — voir plus bas) :

- `run_weekly_job(session, user, ...)` — etapes 1 a 4
  (#sequencement-du-run-hebdomadaire), jusqu'a `waiting_review`. Reprend ou
  cree le run **actif** de l'utilisateur, mais ne touche **jamais** un run
  deja `waiting_review` : cette transition ne lui appartient pas. Point
  d'entree de `POST /runs/trigger` et du futur cron hebdomadaire
  (#declenchement-manuel).
- `resume_after_review(session, user, run, ...)` — etape 6 uniquement, pour
  un `run` **precis**, deja verifie `waiting_review` par l'appelant. Point
  d'entree de la reprise apres la derniere action de revue
  (#reprise-apres-revue-humaine) : l'appelant (`app/routers/articles.py`,
  `app/routers/social_posts.py`) connait exactement quel run vient d'etre
  entierement revu (`is_run_fully_reviewed`) et le transmet explicitement —
  jamais un `user_id` seul, qui laisserait cette fonction devoir « deviner »
  quel run traiter.

Le job est stateless : toute sa progression est persistee dans
`runs.current_step`/`runs.status`, jamais gardee en memoire entre deux
invocations — pour qu'une invocation interrompue puisse reprendre a partir de
l'etat en base plutot que de repartir de zero.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TypeAlias

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import ApiError
from app.models import (
    Article,
    Component,
    ContentStatus,
    CredentialReference,
    MonitoringSignal,
    Publication,
    PublicationStatus,
    Run,
    RunStatus,
    SocialPlatform,
    SocialPost,
    User,
)
from app.services import (
    article_generation,
    credentials,
    editorial_calendar,
    monitoring,
    social_repurposing,
)
from app.services import (
    publication as publication_service,
)
from app.services.llm import format_error_message
from app.services.llm_provider import ResolvedLLMProvider
from app.services.providers import OAuthClient
from app.services.publication import SocialPublisherClient
from app.services.search import WebSearchClient
from app.services.secrets import SecretStore

logger = logging.getLogger(__name__)

# Un run est considere actif tant qu'il n'est ni termine ni en echec —
# `waiting_review` inclus, puisqu'il reprendra apres action de revue
# (#principes). Definie ici plutot que dans `app/routers/runs.py` : c'est
# l'orchestration qui possede la regle metier, le routeur ne fait que la
# reutiliser pour son propre garde-fou de declenchement manuel.
ACTIVE_RUN_STATUSES = (RunStatus.PENDING, RunStatus.RUNNING, RunStatus.WAITING_REVIEW)

LLMProviderResolver: TypeAlias = Callable[[Session, User], ResolvedLLMProvider]


def _get_or_create_active_run(session: Session, user: User) -> Run:
    """Reutilise le run actif existant, ou en cree un nouveau.

    Verrouille la ligne trouvee (`FOR UPDATE`) jusqu'a la fin de la
    transaction appelante, et protege la creation contre une course par
    `uq_runs_one_active_per_user` (index unique partiel, `app/models/pipeline.py`) :
    deux invocations concurrentes pour le meme utilisateur (ex. un
    declenchement manuel et le cron hebdomadaire qui se chevauchent) ne
    doivent ni executer le meme run en parallele, ni en creer deux (audit de
    securite, jalon 9).

    Committe immediatement le run nouvellement cree : `run_weekly_job` doit
    pouvoir marquer ce run `failed` de facon durable meme si l'echec survient
    avant le premier commit de `#sequencement-du-run-hebdomadaire`, sans quoi
    un rollback effacerait le run cree en meme temps que l'echec qui l'a
    interrompu.
    """
    existing = session.scalar(
        select(Run)
        .where(Run.user_id == user.id, Run.status.in_(ACTIVE_RUN_STATUSES))
        .with_for_update()
    )
    if existing is not None:
        return existing

    run = Run(user_id=user.id, status=RunStatus.PENDING, started_at=datetime.now(UTC))
    session.add(run)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(Run)
            .where(Run.user_id == user.id, Run.status.in_(ACTIVE_RUN_STATUSES))
            .with_for_update()
        )
        if existing is None:
            raise
        return existing
    return run


def is_run_fully_reviewed(session: Session, run_id: uuid.UUID) -> bool:
    """Teste si plus aucun contenu du run n'attend de decision de revue.

    `#reprise-apres-revue-humaine` : la reprise de l'etape 6 est declenchee
    « quand tous les contenus lies au run sont `approved` ou `rejected`, plus
    aucun en `in_review`/`draft` sans decision ». Un article `rejected` a deja
    fait passer tous ses posts a `rejected` en cascade
    (`app/routers/articles.py`), donc plus rien n'y reste en attente.
    """
    article = session.scalar(select(Article).where(Article.run_id == run_id))
    if article is None or article.status == ContentStatus.DRAFT:
        return False
    if article.status == ContentStatus.REJECTED:
        return True

    pending_posts = (
        session.scalar(
            select(func.count())
            .select_from(SocialPost)
            .where(
                SocialPost.article_id == article.id,
                SocialPost.status == ContentStatus.DRAFT,
            )
        )
        or 0
    )
    return pending_posts == 0


def _run_generation_steps(
    session: Session,
    user: User,
    run: Run,
    *,
    search_client: WebSearchClient,
    resolve_provider: LLMProviderResolver,
) -> Run:
    """Etapes 1 a 4 de `#sequencement-du-run-hebdomadaire`, jusqu'a
    `waiting_review`.

    Reprise par existence d'artefact, pas par confiance aveugle dans
    `current_step` : un `run.current_step` deja ecrit avant un crash ne
    prouve pas que l'etape a fini, l'existence de la ligne qu'elle produit
    (`monitoring_signals`, `articles`, `social_posts`), si — c'est la colonne
    « se termine par » de la table de #sequencement-du-run-hebdomadaire prise
    au pied de la lettre. Exception : l'etape 2 (selection de sujet) n'a pas
    de moyen d'etre verifiee ainsi (`editorial_topics` ne porte pas de
    `run_id`) — si elle est atteinte de nouveau apres une reprise, elle est
    simplement rejouee, quitte a selectionner un autre sujet que la tentative
    interrompue. Assume comme « recommencer proprement » plutot que reprendre
    a l'identique (#principes, deuxieme puce).

    Le fournisseur LLM n'est resolu que si une etape va reellement l'utiliser
    (moindre privilege : une reprise qui n'a plus qu'a decliner en posts
    sociaux n'a pas besoin de relire la cle API une seconde fois si elle
    avait deja ete lue pour l'article — audit de securite, jalon 9).
    """
    provider: ResolvedLLMProvider | None = None

    def _resolved_provider() -> ResolvedLLMProvider:
        nonlocal provider
        if provider is None:
            provider = resolve_provider(session, user)
        return provider

    try:
        run.status = RunStatus.RUNNING
        if run.started_at is None:
            run.started_at = datetime.now(UTC)
        session.flush()

        signals = list(
            session.scalars(
                select(MonitoringSignal).where(MonitoringSignal.run_id == run.id)
            ).all()
        )
        if not signals:
            run.current_step = Component.MONITORING.value
            session.commit()
            signals = monitoring.collect_signals(
                session, user, run.id, search_client=search_client
            )
            session.commit()

        article = session.scalar(select(Article).where(Article.run_id == run.id))
        if article is None:
            run.current_step = Component.EDITORIAL_CALENDAR.value
            session.commit()
            topic = editorial_calendar.select_topic(
                session,
                user,
                run=run,
                monitoring_signals=signals,
                provider=_resolved_provider(),
            )
            session.commit()

            run.current_step = Component.ARTICLE_GENERATION.value
            session.commit()
            article = article_generation.generate_article(
                session, user, run, topic, signals, provider=_resolved_provider()
            )
            session.commit()

        existing_posts = (
            session.scalar(
                select(func.count())
                .select_from(SocialPost)
                .where(SocialPost.article_id == article.id)
            )
            or 0
        )
        if existing_posts == 0:
            run.current_step = Component.SOCIAL_REPURPOSING.value
            session.commit()
            social_repurposing.generate_social_posts(
                session, user, run, article, provider=_resolved_provider()
            )
            session.commit()

        run.current_step = Component.HUMAN_REVIEW.value
        run.status = RunStatus.WAITING_REVIEW
        session.commit()
    except Exception as exc:
        # Filet de securite au sens de `#gestion-des-erreurs-par-etape` :
        # « en cas d'echec, journalise `runs.error_message`, passe
        # `runs.status = failed`, et s'arrete — pas de retry automatique
        # cross-etape en v1 ».
        session.rollback()
        run.status = RunStatus.FAILED
        run.error_message = format_error_message(exc)
        run.finished_at = datetime.now(UTC)
        session.commit()
    return run


def run_weekly_job(
    session: Session,
    user: User,
    *,
    search_client: WebSearchClient,
    resolve_provider: LLMProviderResolver,
) -> Run:
    """Etapes 1 a 4 uniquement — voir la docstring de module.

    Si le run actif de l'utilisateur est deja `waiting_review`, le retourne
    tel quel sans y toucher : le faire progresser depuis ce seul `user_id`
    reviendrait a decider a l'aveugle qu'un contenu jamais revu peut passer
    en publication — c'est exactement le defaut qu'un audit de securite
    (jalon 9) a signale, corrige en scindant ce point d'entree de
    `resume_after_review`.
    """
    run = _get_or_create_active_run(session, user)

    if run.status == RunStatus.WAITING_REVIEW:
        return run

    return _run_generation_steps(
        session,
        user,
        run,
        search_client=search_client,
        resolve_provider=resolve_provider,
    )


def _credential_still_valid(
    session: Session, user: User, platform: SocialPlatform
) -> bool:
    """Indique si le credential OAuth de cette plateforme est encore `valid`.

    Utilise par `_publish_post_with_retries` pour arreter les tentatives des
    qu'une premiere authentification a echoue plutot que de rejouer des
    tentatives dont l'issue est deja connue (audit de securite, jalon 9) :
    une fois le credential `expired` par `credentials.call_platform_with_refresh`,
    les tentatives suivantes echoueraient de toute facon sur
    `CredentialUnavailableError` sans jamais rappeler la plateforme — mais
    autant s'arreter explicitement que de le decouvrir a chaque iteration.
    """
    reference = session.scalar(
        select(CredentialReference).where(
            CredentialReference.user_id == user.id,
            CredentialReference.purpose == credentials.oauth_purpose(platform),
        )
    )
    return reference is not None and reference.status == credentials.STATUS_VALID


def _publish_post_with_retries(
    session: Session,
    user: User,
    post: SocialPost,
    *,
    publisher: SocialPublisherClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
    sleep: Callable[[float], None],
) -> None:
    """Un post a la fois, dans sa propre transaction.

    `#gestion-des-erreurs-par-etape` : « l'echec d'un post social sur une
    plateforme ne bloque pas la publication des autres posts du meme run » —
    un commit par post, pas un seul commit final, pour que l'echec (et le
    `rollback` qu'il declenche) d'un post n'entraine jamais celui deja publie
    du post precedent dans la meme boucle.

    N'insiste pas au-dela de la premiere authentification en echec : au-dela
    de la garantie deja portee par `credentials.call_platform_with_refresh`
    (jamais retenter un rejet d'authentification), rejouer une publication
    dont le credential vient d'etre marque `expired` n'a aucune chance
    d'aboutir et gaspille des tentatives — corrige suite a un audit de
    securite (jalon 9) qui a signale que la boucle rejouait sans distinction
    tout type d'echec.
    """
    settings = get_settings()
    try:
        publication = session.scalar(
            select(Publication).where(Publication.social_post_id == post.id)
        )
        if publication is None:
            publication = publication_service.create_pending_publication(session, post)

        if publication.status != PublicationStatus.PUBLISHED:
            for attempt in range(1, settings.publication_retry_max_attempts + 1):
                publication_service.attempt_publication(
                    session,
                    user,
                    post,
                    publication,
                    publisher=publisher,
                    secret_store=secret_store,
                    oauth_client=oauth_client,
                )
                # `attempt_publication` mute `publication.status` en place ;
                # mypy ne le deduit pas d'un appel de fonction et retient le
                # retrecissement de type de la condition ci-dessus, d'ou le
                # `type: ignore` — le comportement runtime est correct.
                if publication.status == PublicationStatus.PUBLISHED:  # type: ignore[comparison-overlap]
                    break
                if attempt >= settings.publication_retry_max_attempts:
                    break
                if not _credential_still_valid(session, user, post.platform):
                    logger.warning(
                        "Credential expire pendant la publication du post %s : "
                        "arret des tentatives.",
                        post.id,
                    )
                    break
                sleep(settings.publication_retry_backoff_seconds * attempt)
        session.commit()
    except ApiError:
        # `create_pending_publication` : course improbable (deux invocations
        # du job pour le meme run) plutot qu'une erreur reelle — la publication
        # existe deja, rien a faire de plus pour ce post.
        session.rollback()
        logger.warning(
            "Publication deja existante pour le post %s, aucune action.", post.id
        )
    except Exception:
        # Filet generique : un echec inattendu ici (bug d'assemblage, erreur
        # de commit) ne doit jamais faire remonter une exception depuis
        # l'etape 6 tout entiere — audit de securite (jalon 9), meme
        # raisonnement que le filet de `_run_generation_steps`.
        session.rollback()
        logger.exception("Echec inattendu en publiant le post %s.", post.id)


def _run_publication_step(
    session: Session,
    user: User,
    run: Run,
    *,
    publisher: SocialPublisherClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
    sleep: Callable[[float], None],
) -> Run:
    """Etape 6 de `#sequencement-du-run-hebdomadaire`.

    Invoquee uniquement par `resume_after_review`, jamais directement : la
    decision « tous les contenus sont decides » a deja ete prise par
    l'appelant HTTP (`is_run_fully_reviewed`) pour ce `run` precis.
    """
    article = session.scalar(select(Article).where(Article.run_id == run.id))
    if article is not None:
        approved_posts = session.scalars(
            select(SocialPost).where(
                SocialPost.article_id == article.id,
                SocialPost.status == ContentStatus.APPROVED,
            )
        ).all()
        for post in approved_posts:
            _publish_post_with_retries(
                session,
                user,
                post,
                publisher=publisher,
                secret_store=secret_store,
                oauth_client=oauth_client,
                sleep=sleep,
            )

    run.status = RunStatus.COMPLETED
    run.finished_at = datetime.now(UTC)
    session.commit()
    return run


def resume_after_review(
    session: Session,
    user: User,
    run: Run,
    *,
    publisher: SocialPublisherClient,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
    sleep: Callable[[float], None] = time.sleep,
) -> Run:
    """Etape 6 uniquement, pour un `run` precis — voir la docstring de module.

    `run` doit appartenir a `user` (defense en profondeur, meme convention
    que `app/services/publication.py:attempt_publication` — un audit de
    securite du jalon 9 a signale que `orchestration.py` etait le seul
    service du projet a prendre un `user` sans jamais revalider l'appartenance
    des objets qu'il manipule). Si `run` n'est plus `waiting_review` (deja
    repris par une invocation concurrente, ou jamais atteint cet etat), ne
    fait rien et le retourne tel quel plutot que de forcer une transition
    incoherente.
    """
    if run.user_id != user.id:
        raise ValueError("Run d'un autre utilisateur.")
    if run.status != RunStatus.WAITING_REVIEW:
        return run

    return _run_publication_step(
        session,
        user,
        run,
        publisher=publisher,
        secret_store=secret_store,
        oauth_client=oauth_client,
        sleep=sleep,
    )
