"""Veille : collecte des signaux qui nourrissent le choix du sujet.

Implemente `01-veille.md`. Premiere etape du pipeline hebdomadaire, elle
produit des `monitoring_signals` rattaches au `run_id` et au `user_id`
courants.

Trois contraintes gouvernent ce module :

1. **Requetes ciblees, jamais generiques.** 3 a 5 requetes construites depuis
   la thematique et les angles en attente — pas un « actualite IA » unique
   (#mecanique-de-collecte-par-run). Le plafond fait aussi office de quota de
   cout (`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
2. **Anti-repetition.** Les URLs deja collectees pour cet utilisateur sur la
   fenetre glissante sont exclues avant enregistrement.
3. **Contenu externe non fiable.** Ce qui revient d'un moteur de recherche est
   du texte non maitrise : il est neutralise a l'ingestion
   (#securite-contenu-externe-non-fiable), puis transmis en aval strictement
   delimite par `03-generation-article.md`.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EditorialTopic, MonitoringSignal, Source, User
from app.services.search import (
    INTENT_BY_CATEGORY,
    SearchIntent,
    SearchResult,
    WebSearchClient,
)
from app.services.search_tavily import WebSearchError

# Caracteres de controle, hors tabulation et saut de ligne. Un titre ou un
# resume qui en contient ne peut venir que d'une source qui cherche a fausser
# la mise en forme du contexte transmis au modele.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Sequences typiques d'une tentative d'injection de prompt via le contenu
# collecte. Leur presence n'est pas bloquante — le rempart principal reste la
# delimitation stricte a l'assemblage du prompt — mais les neutraliser ici
# retire le vecteur le plus grossier (defense en profondeur, cf.
# `16-securite-transverse.md#principes-transverses-ne-se-rattachent-a-aucun`).
_INSTRUCTION_MARKERS = re.compile(
    r"(?i)"
    # « ignore/disregard/forget [all|the] previous/above/prior »
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|the\s+)?(?:previous|above|prior)\b"
    r"|\bsystem\s+prompt\b"
    # Marqueurs de role des formats de chat. Pas de `\b` en tete : `<` n'est pas
    # un caractere de mot, la frontiere ne se declencherait jamais en debut de
    # chaine.
    r"|<\|[^|]*\|>",
)

# Un signal externe qui contient un chevron peut se faire passer pour la
# balise de delimitation du prompt (ex. `</monitoring_signals>`), quel que
# soit le nom exact de cette balise ou le composant qui l'emploie. Un audit
# de securite du jalon 5 a signale qu'aucune neutralisation ne couvrait ce
# cas : la sequence fermante traversait intacte et sortait du bloc delimite.
# Remplacer generiquement les chevrons plutot que de blacklister un nom de
# balise precis, qui suivrait le choix de chaque prompt.
_ANGLE_BRACKETS = str.maketrans({"<": "‹", ">": "›"})


def sanitize_external_text(value: str | None, *, max_length: int) -> str | None:
    """Neutralise un texte issu d'une source externe.

    Ne cherche pas a « detecter une attaque » — approche vouee a l'echec — mais
    a retirer ce qui n'a aucune raison d'etre dans un titre ou un resume :
    caracteres de controle, chevrons, marqueurs d'instruction, longueur
    excessive.
    """
    if value is None:
        return None

    cleaned = unicodedata.normalize("NFKC", value)
    cleaned = _CONTROL_CHARACTERS.sub(" ", cleaned)
    # Marqueurs connus d'abord (motif specifique, remplacement explicite),
    # chevrons residuels ensuite (filet generique) : l'ordre inverse rendrait
    # `_INSTRUCTION_MARKERS` inoperant, ses motifs `<|...|>` ne pouvant plus
    # matcher une fois les chevrons deja neutralises.
    cleaned = _INSTRUCTION_MARKERS.sub("[…]", cleaned)
    cleaned = cleaned.translate(_ANGLE_BRACKETS)
    cleaned = " ".join(cleaned.split())

    if not cleaned:
        return None
    # Troncature : contrainte copyright (« resume court, jamais de citation
    # longue »), et borne la taille du contexte envoye au modele.
    return cleaned[:max_length].rstrip()


# Seuls schemas attendus d'un resultat de recherche web
# (`app/services/search_tavily.py`). Un audit de securite du jalon 6 a
# signale l'absence de controle de schema : une URL `javascript:`/`data:`
# traversait jusqu'au stockage, prete a devenir un vecteur le jour ou un
# frontend rendrait les sources en liens cliquables.
_ALLOWED_URL_SCHEMES = ("http://", "https://")


def sanitize_external_url(value: str) -> str:
    """Neutralise une URL issue d'une source externe.

    Distinct de `sanitize_external_text` sur un point seulement : les
    marqueurs d'instruction n'ont aucune raison de s'appliquer a une URL.
    Caracteres de controle, chevrons, espaces internes et longueur excessive
    sont neutralises de la meme facon — un audit de securite du jalon 6 a
    signale que cette fonction en faisait auparavant moins que sa jumelle
    textuelle, sans que ce soit voulu ni documente. Une URL de schema non
    http(s) est rejetee (chaine vide, filtree par l'appelant comme un titre
    illisible).
    """
    cleaned = unicodedata.normalize("NFKC", value)
    cleaned = _CONTROL_CHARACTERS.sub(" ", cleaned)
    cleaned = cleaned.translate(_ANGLE_BRACKETS)
    cleaned = "".join(cleaned.split())

    if not cleaned.lower().startswith(_ALLOWED_URL_SCHEMES):
        return ""

    return cleaned[: get_settings().monitoring_url_max_chars]


def format_signals_for_prompt(signals: list[MonitoringSignal]) -> str:
    """Formate des signaux de veille en bloc `<monitoring_signals>` delimite.

    Point de passage **unique** pour cette mise en forme — c'est elle qui
    porte la mitigation d'injection de prompt du jalon 3
    (`16-securite-transverse.md#synthese-des-risques-et-mitigations`) — apres
    qu'un audit de securite du jalon 6 a signale deux copies identiques
    (`article_generation.py` et `editorial_calendar.py`), libres de diverger
    silencieusement sur le point le plus sensible du jalon
    (`17-pratiques-ingenierie.md#dry`).
    """
    lines = "\n".join(
        f"- [{signal.url}] {signal.title}"
        + (f" — {signal.summary}" if signal.summary else "")
        for signal in signals
    )
    return f"<monitoring_signals>\n{lines}\n</monitoring_signals>"


def build_queries(session: Session, user: User) -> list[tuple[str, SearchIntent]]:
    """Construit les requetes du run, avec leur intention.

    Chaque requete cible un angle ou une source precise. La thematique seule ne
    donne qu'une requete ; les angles en attente fournissent les suivantes,
    jusqu'au plafond.
    """
    settings = get_settings()
    theme = user.theme_label.strip()

    queries: list[tuple[str, SearchIntent]] = [
        # L'actualite du domaine, en priorite : c'est elle qui date le run.
        (theme, SearchIntent.FRESH_NEWS),
    ]

    pending_angles = session.scalars(
        select(EditorialTopic.angle_label)
        .where(
            EditorialTopic.user_id == user.id,
            EditorialTopic.status == "a_traiter",
        )
        .order_by(EditorialTopic.weight.desc(), EditorialTopic.created_at)
        .limit(settings.search_queries_max - 1)
    ).all()

    for angle in pending_angles:
        # Un angle en attente cherche de la matiere de fond, pas une depeche.
        queries.append((f"{theme} {angle}".strip(), SearchIntent.IN_DEPTH))

    # Sous le plancher, on complete avec les sources actives du catalogue pour
    # atteindre une couverture minimale plutot que de sur-interroger sur la
    # seule thematique.
    if len(queries) < settings.search_queries_min:
        catalogue = session.scalars(
            select(Source)
            .where(Source.is_active.is_(True))
            .order_by(Source.name)
            .limit(settings.search_queries_min - len(queries))
        ).all()
        for source in catalogue:
            intent = INTENT_BY_CATEGORY.get(source.category, SearchIntent.FRESH_NEWS)
            queries.append((f"{theme} {source.name}".strip(), intent))

    return queries[: settings.search_queries_max]


def _recently_collected_urls(
    session: Session, user_id: uuid.UUID, *, now: datetime
) -> set[str]:
    """URLs deja vues pour cet utilisateur sur la fenetre d'anti-repetition."""
    settings = get_settings()
    since = now - timedelta(weeks=settings.monitoring_dedup_weeks)
    return set(
        session.scalars(
            select(MonitoringSignal.url).where(
                MonitoringSignal.user_id == user_id,
                MonitoringSignal.collected_at >= since,
            )
        ).all()
    )


def collect_signals(
    session: Session,
    user: User,
    run_id: uuid.UUID,
    *,
    search_client: WebSearchClient,
    now: datetime | None = None,
) -> list[MonitoringSignal]:
    """Execute la veille d'un run et enregistre les signaux retenus.

    Une requete en echec n'interrompt pas la collecte : les autres peuvent
    encore ramener de la matiere. En revanche, si **aucune** requete n'aboutit,
    l'erreur remonte — un run sans aucun signal produirait un article sans
    sources.
    """
    settings = get_settings()
    now = now or datetime.now(UTC)

    seen_urls = _recently_collected_urls(session, user.id, now=now)
    collected: list[MonitoringSignal] = []
    failures = 0
    queries = build_queries(session, user)

    for query, intent in queries:
        try:
            results = search_client.search(
                query, intent=intent, limit=settings.search_results_per_query
            )
        except WebSearchError:
            failures += 1
            continue

        for result in results:
            signal = _ingest(result, user=user, run_id=run_id, seen_urls=seen_urls)
            if signal is not None:
                session.add(signal)
                collected.append(signal)

    if failures == len(queries) and queries:
        raise WebSearchError("Toutes les requetes de veille ont echoue.")

    session.flush()
    return collected


def _ingest(
    result: SearchResult,
    *,
    user: User,
    run_id: uuid.UUID,
    seen_urls: set[str],
) -> MonitoringSignal | None:
    """Transforme un resultat en signal, ou `None` s'il doit etre ecarte."""
    settings = get_settings()

    url = sanitize_external_url(result.url)
    if not url or url in seen_urls:
        return None

    title = sanitize_external_text(result.title, max_length=300)
    if not title:
        # Un signal sans titre exploitable n'apporte rien au choix du sujet.
        return None

    # Ajout immediat : deduplique aussi **a l'interieur** du run, deux requetes
    # pouvant ramener la meme URL.
    seen_urls.add(url)

    return MonitoringSignal(
        user_id=user.id,
        run_id=run_id,
        title=title,
        url=url,
        summary=sanitize_external_text(
            result.summary, max_length=settings.monitoring_summary_max_chars
        ),
    )
