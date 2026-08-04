"""Interface d'abstraction LLM — contrat commun a tous les fournisseurs.

`03-generation-article.md#interface-d-abstraction-llm` fixe le contrat :
entree = liste de messages (system + user) plus des parametres de generation,
sortie = `{content, input_tokens, output_tokens, model_name, provider}`.

Ce module ne contient **aucun appel reseau** et n'importe aucun SDK de
fournisseur : c'est ce qui permet a
`17-pratiques-ingenierie.md#interface-llm-mockable` d'etre tenu sans effort de
la part des appelants. Les adaptateurs reels vivent dans des modules separes
(`llm_anthropic.py`), les doublures dans `llm_doubles.py`.

Trois consommateurs partagent ce contrat — la proposition d'angles
(`02-calendrier-editorial.md`), la generation d'article
(`03-generation-article.md`) et la declinaison sociale
(`04-declinaison-sociale.md`). Il est donc volontairement minimal : tout ce
qu'un seul d'entre eux exigerait finirait par contraindre les deux autres.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.models import LLMProvider

#: Borne appliquee a tout message d'erreur avant journalisation ou remontee.
#: Un audit de securite du jalon 5 a signale qu'une erreur fournisseur peut
#: reechoir des fragments de la requete d'origine — `llm_calls.error_message`
#: est une table de mesure de cout, pas un journal destine a conserver du
#: texte brut non maitrise sans limite.
ERROR_MESSAGE_MAX_LENGTH = 500


def format_error_message(exc: BaseException) -> str:
    """Formate une exception pour journalisation, borne en longueur."""
    return f"{type(exc).__name__}: {exc}"[:ERROR_MESSAGE_MAX_LENGTH]


class MessageRole(StrEnum):
    """Roles admis en entree.

    Volontairement limite a `system` et `user` : la v1 n'a aucun usage
    conversationnel multi-tours, et exposer `assistant` inviterait au prefill
    de reponse — une technique que les modeles Anthropic actuels rejettent par
    une erreur 400.
    """

    SYSTEM = "system"
    USER = "user"


@dataclass(frozen=True)
class LLMMessage:
    """Un message d'entree."""

    role: MessageRole
    content: str


@dataclass(frozen=True)
class GenerationParams:
    """Parametres de generation.

    `temperature` est conserve dans le contrat parce qu'il reste pertinent pour
    les fournisseurs non branches en v1 (OpenAI, DeepSeek, Mistral). Les
    modeles Anthropic actuels le **rejettent** : l'adaptateur correspondant
    echoue explicitement plutot que de l'ignorer en silence (cf.
    `llm_anthropic.py`).
    """

    max_tokens: int
    temperature: float | None = None


@dataclass(frozen=True)
class LLMCompletion:
    """Sortie normalisee d'un appel.

    Champs imposes tels quels par
    `03-generation-article.md#interface-d-abstraction-llm` : ce sont eux que
    `llm_calls` journalise, et les renommer ici desynchroniserait le contrat de
    la table.
    """

    content: str
    input_tokens: int
    output_tokens: int
    model_name: str
    provider: LLMProvider

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class LLMError(RuntimeError):
    """Echec d'un appel LLM, quelle qu'en soit la cause.

    Traduit uniformement les erreurs propres a chaque SDK de fournisseur, pour
    que les appelants n'aient pas a connaitre leurs hierarchies d'exceptions —
    ce qui reintroduirait par la bande le couplage que l'interface supprime.

    Toujours remontee a l'appelant apres journalisation d'un `llm_calls` en
    `status = error` : c'est `10-orchestration-jobs.md` qui decide de la suite
    (retry, passage du run en `failed`), jamais ce module.
    """


class LLMValidationError(LLMError):
    """Echec de validation locale, avant tout appel reseau.

    Distincte de `LLMError` : aucun appel n'a ete emis vers le fournisseur, ce
    qui ne correspond a rien de ce que `llm_calls` doit journaliser (« un
    enregistrement par appel **effectif** », `09-stockage.md`). Un audit de
    securite du jalon 5 a signale que le garde-fou `temperature` de
    `llm_anthropic.py` produisait sinon un enregistrement fantome.
    """


class LLMClient(Protocol):
    """Contrat commun a toutes les implementations de fournisseur.

    `user_id` porte l'identite du credential utilise pour construire ce
    client — resolu une fois, a la creation, jamais recu en parametre libre
    par `call_llm`. Un audit de securite du jalon 5 a signale qu'un `user_id`
    fourni independamment du client (donc de la cle API qu'il porte) ouvrait
    la possibilite qu'un client reutilise ou mis en cache journalise un appel
    sous l'identite d'un autre utilisateur que celui dont la cle a
    effectivement servi.
    """

    #: Fournisseur servi, journalise tel quel dans `llm_calls.provider`.
    provider: LLMProvider

    #: Utilisateur dont le credential a servi a construire ce client.
    user_id: uuid.UUID

    def complete(
        self,
        messages: Sequence[LLMMessage],
        *,
        model_name: str,
        params: GenerationParams,
    ) -> LLMCompletion:
        """Execute un appel. Leve `LLMError` en cas d'echec."""
        ...


def split_system(messages: Sequence[LLMMessage]) -> tuple[str, list[LLMMessage]]:
    """Separe les messages `system` du reste.

    Les API de fournisseurs divergent sur ce point — Anthropic attend un
    parametre `system` distinct, d'autres un message de role `system` dans la
    liste. Faire la separation ici evite que chaque adaptateur la reinvente.
    """
    system_parts = [m.content for m in messages if m.role is MessageRole.SYSTEM]
    others = [m for m in messages if m.role is not MessageRole.SYSTEM]
    return "\n\n".join(system_parts), others
