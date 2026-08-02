"""Adaptateur Tavily de `WebSearchClient`.

Fournisseur retenu apres comparaison (voir `coherence-log.md`, entree du
jalon `veille`). Deux raisons : un mode `news` avec filtrage temporel, qui
correspond directement a la categorie `actualite_chaude` ; et un resume fourni
avec chaque resultat, ce qui evite d'aller chercher les pages nous-memes — et
donc de rouvrir le risque SSRF que
`16-securite-transverse.md#points-sans-proprietaire-naturel-unique` signale
precisement pour ce cas.

**Clé d'API : secret d'infrastructure, pas credential utilisateur.**
`01-veille.md#integration-technique-de-recherche` est explicite — cette cle est
globale au systeme et ne doit pas etre modelisee dans
`credential_references`, table strictement scopee par `user_id` qui ne doit
porter aucune exception a cette regle.
"""

from __future__ import annotations

import logging
from typing import Any

# `httpx2` et non `httpx` : starlette deprecie httpx 1.x, le projet a bascule
# des le jalon 0 et le module `httpx` n'est plus installe.
import httpx2

from app.config import get_settings
from app.services.search import SearchIntent, SearchResult

logger = logging.getLogger(__name__)

TAVILY_ENDPOINT = "https://api.tavily.com/search"

# Profondeur de recherche par intention. `advanced` coute deux credits au lieu
# d'un : reserve au fond, ou la pertinence justifie la depense.
_SEARCH_DEPTH = {
    SearchIntent.FRESH_NEWS: "basic",
    SearchIntent.IN_DEPTH: "advanced",
}


class WebSearchError(RuntimeError):
    """Echec de la recherche web.

    Remontee explicitement plutot qu'avalee : une veille silencieusement vide
    produirait un article sans sources, ce que
    `03-generation-article.md#principes` interdit.
    """


class TavilyWebSearchClient:
    """Client HTTP Tavily.

    Aucun test ne doit instancier cette classe avec une vraie cle : les tests
    utilisent le double de `app/services/search_doubles.py`.
    """

    def __init__(self, api_key: str, *, timeout_seconds: float = 20.0) -> None:
        self._api_key = api_key
        self._timeout = timeout_seconds

    def search(
        self, query: str, *, intent: SearchIntent, limit: int
    ) -> list[SearchResult]:
        payload: dict[str, Any] = {
            "query": query,
            "max_results": limit,
            "search_depth": _SEARCH_DEPTH[intent],
            # Le resume est ce qui alimente `monitoring_signals.summary` et
            # evite un fetch de page cote systeme.
            "include_answer": False,
            "include_raw_content": False,
        }
        if intent is SearchIntent.FRESH_NEWS:
            payload["topic"] = "news"
            payload["days"] = get_settings().search_freshness_days

        try:
            response = httpx2.post(
                TAVILY_ENDPOINT,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout,
            )
            response.raise_for_status()
            body = response.json()
        except httpx2.HTTPError as exc:
            # Le message d'erreur est journalise sans la cle ni le corps de la
            # reponse, qui pourraient la contenir en echo.
            logger.warning("Recherche web en echec (%s)", type(exc).__name__)
            raise WebSearchError("La recherche web a echoue.") from exc

        return [_to_result(item) for item in body.get("results", [])]


def _to_result(item: dict[str, Any]) -> SearchResult:
    return SearchResult(
        title=str(item.get("title") or "").strip(),
        url=str(item.get("url") or "").strip(),
        summary=(str(item["content"]).strip() if item.get("content") else None),
        published_at=item.get("published_date"),
    )
