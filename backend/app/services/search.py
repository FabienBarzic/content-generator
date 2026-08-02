"""Recherche web — interface d'abstraction routee par intention.

`01-veille.md#integration-technique-de-recherche` impose une integration de
recherche **dediee et independante du fournisseur LLM**, pour que le
comportement soit homogene quel que soit le modele configure par
l'utilisateur.

## Pourquoi une intention, et pas un simple `search(query)`

Deux besoins de veille coexistent et n'appellent pas le meme moteur :

- l'**actualite chaude** demande de la fraicheur — un moteur de news avec
  filtrage temporel ;
- le **signal terrain** demande de la pertinence semantique — retrouver des
  articles de fond sur un sujet, ou la date compte peu.

Un fournisseur unique excelle rarement aux deux. L'intention est donc un
parametre de premier ordre de l'interface, et `RoutingWebSearchClient` permet
de brancher un fournisseur different par intention **sans toucher aux
appelants**. En v1, les deux intentions pointent vers Tavily ; y ajouter un
moteur semantique pour le fond ne demandera qu'une entree de table de routage.

C'est la meme discipline que l'interface LLM multi-fournisseur d'`index.md` :
prevoir le point de variabilite, pas l'implementation.

## Securite

Ce que ces clients retournent est du **contenu externe non maitrise**. Il ne
doit jamais etre transmis en aval comme une instruction de confiance
(`01-veille.md#securite-contenu-externe-non-fiable`). La neutralisation se
fait a l'ingestion, dans `app/services/monitoring.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.models import SourceCategory


class SearchIntent(StrEnum):
    """Nature de la recherche, qui determine le moteur le mieux adapte."""

    #: Actualite recente : annonces, presse specialisee, rapports. La fraicheur
    #: prime sur la profondeur.
    FRESH_NEWS = "fresh_news"

    #: Articles de fond, retours d'experience de praticiens. La pertinence
    #: semantique prime sur la date.
    IN_DEPTH = "in_depth"


#: Correspondance entre les categories de sources de `09-stockage.md` et
#: l'intention de recherche a employer. `base_interne` est absent
#: volontairement : cette categorie se lit dans nos propres donnees, elle ne
#: donne jamais lieu a une recherche web (`01-veille.md`, section 3).
INTENT_BY_CATEGORY: dict[SourceCategory, SearchIntent] = {
    SourceCategory.ACTUALITE_CHAUDE: SearchIntent.FRESH_NEWS,
    SourceCategory.SIGNAL_TERRAIN: SearchIntent.IN_DEPTH,
}


@dataclass(frozen=True)
class SearchResult:
    """Resultat brut d'une recherche.

    Structure calquee sur les champs de `monitoring_signals` pour que
    l'ingestion n'ait aucune transformation a inventer. `summary` est optionnel
    : tous les moteurs n'en fournissent pas, et le champ est nullable en base.
    """

    title: str
    url: str
    summary: str | None = None
    published_at: str | None = None


class WebSearchClient(Protocol):
    """Contrat commun a toutes les integrations de recherche.

    Concu pour etre substitue en test : aucun test unitaire ou d'integration ne
    doit joindre un moteur reel, au meme titre que l'interface LLM
    (`17-pratiques-ingenierie.md#interface-llm-mockable`).
    """

    def search(
        self, query: str, *, intent: SearchIntent, limit: int
    ) -> list[SearchResult]: ...


class RoutingWebSearchClient:
    """Aiguille chaque recherche vers le fournisseur choisi pour son intention.

    Le routage vit ici et nulle part ailleurs : les appelants expriment une
    intention, jamais un fournisseur.
    """

    def __init__(
        self,
        by_intent: dict[SearchIntent, WebSearchClient],
        *,
        default: WebSearchClient,
    ) -> None:
        self._by_intent = by_intent
        self._default = default

    def search(
        self, query: str, *, intent: SearchIntent, limit: int
    ) -> list[SearchResult]:
        client = self._by_intent.get(intent, self._default)
        return client.search(query, intent=intent, limit=limit)
