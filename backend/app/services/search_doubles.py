"""Doubles de `WebSearchClient` pour le developpement et les tests.

Aucun test ne joint un moteur de recherche reel
(`17-pratiques-ingenierie.md#interface-llm-mockable`, meme discipline pour la
recherche que pour le LLM) : rapide, deterministe, sans cout ni dependance
reseau.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.services.search import SearchIntent, SearchResult


@dataclass
class RecordingWebSearchClient:
    """Retourne des resultats programmes et enregistre les appels recus.

    Enregistrer les appels permet d'asserter sur ce que la veille **demande**
    au moteur — nombre de requetes, intention employee — et pas seulement sur
    ce qu'elle en fait.
    """

    results: list[SearchResult] = field(default_factory=list)
    calls: list[tuple[str, SearchIntent, int]] = field(default_factory=list)

    def search(
        self, query: str, *, intent: SearchIntent, limit: int
    ) -> list[SearchResult]:
        self.calls.append((query, intent, limit))
        return self.results[:limit]


@dataclass
class SequencedWebSearchClient:
    """Sert une reponse differente par appel, dans l'ordre.

    Utile pour simuler des requetes qui ne ramenent pas les memes resultats,
    et donc exercer la deduplication.
    """

    responses: list[list[SearchResult]] = field(default_factory=list)
    calls: list[tuple[str, SearchIntent, int]] = field(default_factory=list)

    def search(
        self, query: str, *, intent: SearchIntent, limit: int
    ) -> list[SearchResult]:
        index = len(self.calls)
        self.calls.append((query, intent, limit))
        if index < len(self.responses):
            return self.responses[index][:limit]
        return []


_empty = RecordingWebSearchClient()


def get_web_search_client() -> RecordingWebSearchClient:
    """Client par defaut hors production.

    Le client Tavily reel est construit par le composant d'orchestration, qui
    dispose du secret d'infrastructure ; l'API HTTP n'a jamais besoin de
    joindre un moteur de recherche.
    """
    return _empty
