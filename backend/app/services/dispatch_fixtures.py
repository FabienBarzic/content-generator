"""Donnees et dependances de substitution pour `SynchronousJobDispatcher.dispatch()`.

`dispatch()` executait jusqu'ici la recherche web (`TavilyWebSearchClient`) et
la resolution LLM (`resolve_llm_provider` -> `AnthropicLLMClient`) sans aucun
point de substitution — contrairement au reste des dependances externes du
projet (`get_social_publisher_client`, `get_llm_key_validator`,
`get_secret_store`, `get_oauth_client`), qui basculent toutes automatiquement
sur une doublure des que `Settings.allows_test_doubles` est vrai, sans jamais
l'exposer en production. Consequence concrete du manque : meme un
developpeur en `APP_ENV=local` ne pouvait pas declencher un run sans detenir
une vraie cle Tavily et une vraie cle Anthropic.

Ce module comble cet ecart en suivant exactement le meme patron que
`app/services/publication_doubles.py`. Il sert aussi de socle aux tests E2E
Playwright (`frontend/e2e/`) : un backend demarre en `APP_ENV=local` y
declenche un run reel de bout en bout, sans jamais joindre Anthropic ni
Tavily, `17-pratiques-ingenierie.md#interface-llm-mockable` restant tenu meme
la ou aucun test pytest ne passe.

Les completions LLM sont pre-chargees **dans l'ordre exact** des appels de
`app/services/orchestration.py:_run_generation_steps` pour un run neuf (aucun
sujet en reserve) : proposition d'angles, redaction de l'article, puis un
appel de declinaison sociale par plateforme (LinkedIn, Twitter). L'URL citee
par l'article correspond volontairement au premier resultat de recherche
canonique, pour que `article_sources` soit peuplee comme en production.

`Settings.force_real_llm` / `force_real_search` (`app/config.py`) permettent
de forcer ponctuellement le vrai fournisseur en `local`, independamment l'un
de l'autre — le LLM facture la cle personnelle de l'utilisateur a un cout par
appel nettement superieur a celui d'une requete de recherche, les deux flags
n'ont donc pas vocation a etre bascules ensemble par defaut.
"""

from __future__ import annotations

from functools import partial
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LLMProvider, User
from app.services.llm import LLMCompletion
from app.services.llm_doubles import RecordingLLMClient
from app.services.llm_provider import ResolvedLLMProvider, resolve_llm_provider
from app.services.orchestration import LLMProviderResolver
from app.services.search import SearchResult, WebSearchClient
from app.services.search_doubles import RecordingWebSearchClient
from app.services.search_tavily import TavilyWebSearchClient
from app.services.secrets import SecretStore, get_secret_store

_CANNED_ARTICLE_URL = "https://e2e.example.test/articles/agents-ia-entreprise"

CANNED_SEARCH_RESULTS: tuple[SearchResult, ...] = (
    SearchResult(
        title="L'essor des agents IA en entreprise",
        url=_CANNED_ARTICLE_URL,
        summary=(
            "Etude de cas sur l'adoption des agents IA autonomes dans les "
            "equipes techniques."
        ),
        published_at="2026-07-15",
    ),
    SearchResult(
        title="Securiser les pipelines CI/CD en 2026",
        url="https://e2e.example.test/articles/securite-cicd-2026",
        summary=(
            "Panorama des bonnes pratiques de securisation des chaines de "
            "livraison continue."
        ),
        published_at="2026-07-20",
    ),
    SearchResult(
        title="Le edge computing gagne du terrain",
        url="https://e2e.example.test/articles/edge-computing-2026",
        summary=(
            "Pourquoi de plus en plus d'entreprises tech deportent leurs "
            "calculs en peripherie."
        ),
        published_at="2026-07-22",
    ),
)

_CANNED_ANGLE_PROPOSALS = (
    "- Comment les agents IA transforment le quotidien des équipes tech\n"
    "- Sécuriser sa chaîne CI/CD face aux nouvelles menaces\n"
    "- Edge computing : la prochaine vague d'infrastructure"
)

_CANNED_ARTICLE_BODY = (
    "Titre : Comment les agents IA transforment le quotidien des équipes tech\n\n"
    "## Introduction\n\n"
    "Les agents IA autonomes s'imposent progressivement dans les équipes "
    "techniques, automatisant des tâches jusqu'ici manuelles : revue de "
    "code, triage d'incidents, rédaction de documentation.\n\n"
    "## Ce que change concrètement l'agent IA\n\n"
    "Ces agents ne se contentent plus de suggérer du texte : ils exécutent "
    "des actions, enchaînent des étapes et rendent compte de leur travail. "
    "Cette évolution redistribue le temps des équipes vers des tâches à "
    "plus forte valeur ajoutée, tout en posant de nouvelles questions de "
    "gouvernance et de contrôle qualité.\n\n"
    "## Les points de vigilance pour les équipes techniques\n\n"
    "Adopter ces outils suppose de cadrer clairement leur périmètre "
    "d'action, de garder une supervision humaine sur les décisions "
    "sensibles, et de mesurer leur impact réel plutôt que de se fier aux "
    "promesses des éditeurs.\n\n"
    "## Conclusion\n\n"
    "L'essor des agents IA en entreprise est amorcé, mais sa réussite "
    "dépendra de la capacité des équipes à l'encadrer plutôt qu'à le "
    "subir.\n\n"
    "---\n"
    f"Sources citées : {_CANNED_ARTICLE_URL}"
)

_CANNED_LINKEDIN_POST = (
    "Les agents IA autonomes changent la donne pour les équipes techniques. "
    "Revue de code, triage d'incidents, documentation : autant de tâches "
    "désormais assistées, pour libérer du temps sur l'essentiel.\n\n"
    "Et vous, où en est votre équipe sur le sujet ?"
)

_CANNED_TWITTER_POST = (
    "Les agents IA autonomes s'invitent dans le quotidien des équipes "
    "techniques : revue de code, triage d'incidents, documentation. Le temps "
    "gagné se réinvestit sur l'essentiel."
)


def _canned_completions() -> list[LLMCompletion]:
    """Reconstruite a chaque appel : `RecordingLLMClient` consomme sa liste
    par index, une instance partagee entre deux runs desynchroniserait leurs
    appels respectifs."""
    return [
        LLMCompletion(
            content=_CANNED_ANGLE_PROPOSALS,
            input_tokens=0,
            output_tokens=0,
            model_name="e2e-double",
            provider=LLMProvider.ANTHROPIC,
        ),
        LLMCompletion(
            content=_CANNED_ARTICLE_BODY,
            input_tokens=0,
            output_tokens=0,
            model_name="e2e-double",
            provider=LLMProvider.ANTHROPIC,
        ),
        LLMCompletion(
            content=_CANNED_LINKEDIN_POST,
            input_tokens=0,
            output_tokens=0,
            model_name="e2e-double",
            provider=LLMProvider.ANTHROPIC,
        ),
        LLMCompletion(
            content=_CANNED_TWITTER_POST,
            input_tokens=0,
            output_tokens=0,
            model_name="e2e-double",
            provider=LLMProvider.ANTHROPIC,
        ),
    ]


def _resolve_double_provider(session: Session, user: User) -> ResolvedLLMProvider:
    del session  # Non utilise : la doublure ne lit rien en base.
    client = RecordingLLMClient(user_id=user.id, completions=_canned_completions())
    return ResolvedLLMProvider(client=client, model_name="e2e-double")


def get_run_search_client() -> WebSearchClient:
    """Client de recherche pour `dispatch()` — doublure hors production.

    Meme discipline que `get_social_publisher_client` : jamais un choix
    explicite a l'appelant, la bascule est entierement pilotee par
    `allows_test_doubles`, pour qu'aucun environnement de production ne
    puisse se retrouver a servir des resultats factices. `use_real_search_in_dispatch`
    (`Settings.force_real_search`, `local` uniquement) permet d'en sortir
    ponctuellement pour juger de la pertinence reelle de la veille.
    """
    settings = get_settings()
    if settings.allows_test_doubles and not settings.use_real_search_in_dispatch:
        return RecordingWebSearchClient(results=list(CANNED_SEARCH_RESULTS))
    return TavilyWebSearchClient(api_key=settings.web_search_api_key)


def get_run_provider_resolver(
    secret_store: Annotated[SecretStore, Depends(get_secret_store)],
) -> LLMProviderResolver:
    """Resolveur LLM pour `dispatch()` — doublure hors production.

    Le resolveur reel (`resolve_llm_provider`) reste le comportement par
    defaut dans tout environnement ou `allows_test_doubles` est faux : cette
    fonction ne change rien a la production, elle ouvre seulement le point de
    substitution qui manquait en developpement et pour les tests E2E.
    `use_real_llm_in_dispatch` (`Settings.force_real_llm`, `local`
    uniquement) permet d'appeler le vrai fournisseur ponctuellement, avec la
    vraie cle de l'utilisateur — donc a son cout reel.
    """
    settings = get_settings()
    if settings.allows_test_doubles and not settings.use_real_llm_in_dispatch:
        return _resolve_double_provider
    return partial(resolve_llm_provider, secret_store=secret_store)
