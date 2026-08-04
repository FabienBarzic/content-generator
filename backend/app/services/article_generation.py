"""Redaction de l'article hebdomadaire (`03-generation-article.md`).

La recherche web n'est pas a la charge de ce composant (#principes) : il
recoit un contexte deja constitue (angle + signaux de veille deja collectes
par `01-veille.md`) et produit du texte.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    TARGET_TYPE_ARTICLE,
    Article,
    ArticleSource,
    Component,
    EditorialTopic,
    MonitoringSignal,
    PromptVersion,
    Run,
    User,
)
from app.services import llm_calls, prompts
from app.services.llm import GenerationParams, LLMMessage, MessageRole
from app.services.llm_provider import ResolvedLLMProvider

_TITLE_PREFIX = "Titre :"
_SOURCES_PREFIX = "Sources citées :"
_SEPARATOR = "---"


class ArticleParsingError(RuntimeError):
    """La reponse du modele ne respecte pas le format de sortie attendu.

    Distincte d'un echec d'appel : l'appel a reussi (tokens consommes, cout
    engage, deja journalise dans `llm_calls` avec `status = success` au
    moment ou cette exception est levee) — c'est le contenu produit qui ne
    peut pas etre exploite tel quel.
    """


def _format_signals(signals: list[MonitoringSignal]) -> str:
    lines = "\n".join(
        f"- [{signal.url}] {signal.title}"
        + (f" — {signal.summary}" if signal.summary else "")
        for signal in signals
    )
    return f"<monitoring_signals>\n{lines}\n</monitoring_signals>"


def _build_messages(
    prompt_version: PromptVersion,
    topic: EditorialTopic,
    signals: list[MonitoringSignal],
) -> list[LLMMessage]:
    user_content = f"Angle : {topic.angle_label}\n\n{_format_signals(signals)}"
    return [
        LLMMessage(role=MessageRole.SYSTEM, content=prompt_version.content),
        LLMMessage(role=MessageRole.USER, content=user_content),
    ]


def _parse_completion(content: str) -> tuple[str, str, list[str]]:
    """Extrait `(titre, corps, urls_citees)` du format decrit par le prompt.

    `prompts/article_generation/v1.md#format-de-sortie` : une ligne
    `Titre : ...`, le corps, une ligne `---`, une ligne
    `Sources citées : url1, url2`.
    """
    lines = content.splitlines()
    if not lines or not lines[0].strip().startswith(_TITLE_PREFIX):
        raise ArticleParsingError("La reponse ne commence pas par 'Titre : ...'.")

    title = lines[0].strip()[len(_TITLE_PREFIX) :].strip()
    if not title:
        raise ArticleParsingError("Titre vide.")

    remainder = lines[1:]
    # Recherche a partir de la fin : le corps de l'article pourrait
    # legitimement contenir le mot « sources » ailleurs.
    sources_index = next(
        (
            index
            for index in range(len(remainder) - 1, -1, -1)
            if remainder[index].strip().startswith(_SOURCES_PREFIX)
        ),
        None,
    )

    if sources_index is None:
        body = "\n".join(remainder).strip()
        cited_urls: list[str] = []
    else:
        body_lines = remainder[:sources_index]
        if body_lines and body_lines[-1].strip() == _SEPARATOR:
            body_lines = body_lines[:-1]
        body = "\n".join(body_lines).strip()
        raw = remainder[sources_index].strip()[len(_SOURCES_PREFIX) :].strip()
        cited_urls = [url.strip() for url in raw.split(",") if url.strip()]

    if not body:
        raise ArticleParsingError("Corps de l'article vide.")

    return title, body, cited_urls


def generate_article(
    session: Session,
    user: User,
    run: Run,
    topic: EditorialTopic,
    monitoring_signals: list[MonitoringSignal],
    *,
    provider: ResolvedLLMProvider,
) -> Article:
    """Redige l'article et trace ses sources effectivement citees.

    Isolation : `topic` et chaque signal doivent appartenir a `user.id`,
    verifie explicitement en defense en profondeur
    (`16-securite-transverse.md#synthese-des-risques-et-mitigations`) — le
    contexte assemble pour un run ne doit contenir que des donnees de ce
    `user_id`, sans exception (`03-generation-article.md#principes`).
    """
    if topic.user_id != user.id:
        raise ValueError("Angle editorial d'un autre utilisateur.")
    for signal in monitoring_signals:
        if signal.user_id != user.id:
            raise ValueError("Signal de veille d'un autre utilisateur.")

    settings = get_settings()
    prompt_version = prompts.get_active_prompt_version(
        session, Component.ARTICLE_GENERATION
    )

    # Genere avant l'appel : `llm_calls.target_id` doit designer l'article
    # que cet appel s'apprete justement a produire, et `target_id` n'est pas
    # contraint par une FK SQL (FK polymorphe, `app/models/generation.py`) —
    # rien n'empeche de le referencer avant que la ligne `articles` existe.
    article_id = uuid.uuid4()
    completion = llm_calls.call_llm(
        provider.client,
        component=Component.ARTICLE_GENERATION,
        messages=_build_messages(prompt_version, topic, monitoring_signals),
        model_name=provider.model_name,
        params=GenerationParams(max_tokens=settings.article_generation_max_tokens),
        run_id=run.id,
        target_type=TARGET_TYPE_ARTICLE,
        target_id=article_id,
        prompt_version_id=prompt_version.id,
    )

    title, body, cited_urls = _parse_completion(completion.content)

    article = Article(
        id=article_id,
        user_id=user.id,
        run_id=run.id,
        topic_id=topic.id,
        prompt_version_id=prompt_version.id,
        llm_provider_used=completion.provider,
        title=title,
        body_markdown=body,
    )
    session.add(article)

    # Ne relie que les signaux effectivement cites par le modele (matches
    # exacts d'URL, dans la liste **deja scopee au tenant** recue en
    # parametre — jamais une requete large qui pourrait, sur une URL
    # coincidente, referencer le signal d'un autre utilisateur).
    signals_by_url = {signal.url: signal for signal in monitoring_signals}
    for url in cited_urls:
        cited_signal = signals_by_url.get(url)
        if cited_signal is not None:
            session.add(
                ArticleSource(
                    article_id=article_id, monitoring_signal_id=cited_signal.id
                )
            )

    session.flush()
    return article
