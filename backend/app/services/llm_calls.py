"""Journalisation `llm_calls` — un enregistrement par appel LLM effectif.

`09-stockage.md` (table `llm_calls`) et
`03-generation-article.md#interface-d-abstraction-llm` l'imposent : chaque
appel est journalise individuellement, y compris en echec, pour ne perdre
aucune granularite d'analyse (cout, tokens, par utilisateur/run/composant).

`call_llm` est le point de passage unique entre un `LLMClient` et cette
journalisation — les composants appelants (proposition d'angles, generation
d'article, declinaison sociale) ne doivent jamais appeler `client.complete()`
directement, pour qu'aucun appel ne puisse manquer a `llm_calls`.

**Journalisation sur une session independante de l'appelant.** Un audit de
securite du jalon 5 a signale que le premier jet de ce module committait
l'enregistrement d'echec sur la session **de l'appelant** — correct pour le
verrouillage de connexion (`app/services/auth.py`) ou l'audit de callback
OAuth (`app/services/credentials.py`), qui s'executent en tout debut de
requete sans rien d'autre en attente, mais faux ici : `call_llm` s'invoque au
milieu d'une transaction d'orchestration plus large (signaux de veille,
article en cours, statut du run), et un commit sur cette session rendrait
durable tout cet etat partiel avant meme que l'etape suivante ait pu echouer
et declencher son rollback. Ecrire l'enregistrement sur sa propre session,
liee au meme moteur, decouple entierement la journalisation du sort de la
transaction appelante — dans les deux sens : un rollback de l'appelant
n'efface pas l'enregistrement, et un commit force de la journalisation ne
rend rien d'autre durable. Le chemin succes recoit le meme traitement que le
chemin echec : un appel reellement facture ne doit pas pouvoir disparaitre
parce qu'une etape ulterieure de la meme transaction echoue.

Consequence pour l'appelant : toute valeur passee a `call_llm` qui correspond
a une cle etrangere (`run_id`, `target_id`, `prompt_version_id`, et
`user_id` via le client) doit deja etre committee au moment de l'appel — une
session independante ne peut pas voir l'ecriture non committee d'une autre
session, l'insertion echouerait sur une violation de cle etrangere. Pas une
contrainte nouvelle en pratique : on ne peut de toute facon pas referencer un
`Article`/`SocialPost` qui n'existe pas encore avec un contenu, celui que
l'appel LLM s'apprete justement a produire, et `10-orchestration-jobs.md`
persiste l'etat du run pas a pas plutot que dans une unique transaction
englobante.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal

from app.db import SessionLocal
from app.models import Component, LLMCall
from app.services.llm import (
    GenerationParams,
    LLMClient,
    LLMCompletion,
    LLMError,
    LLMMessage,
    LLMValidationError,
    format_error_message,
)
from app.services.llm_pricing import CURRENCY, estimate_cost


def _persist(call: LLMCall) -> None:
    """Ecrit un `llm_calls` dans sa propre transaction, immediatement."""
    with SessionLocal() as journal_session:
        journal_session.add(call)
        journal_session.commit()


def call_llm(
    client: LLMClient,
    *,
    component: Component,
    messages: Sequence[LLMMessage],
    model_name: str,
    params: GenerationParams,
    run_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    prompt_version_id: uuid.UUID | None = None,
) -> LLMCompletion:
    """Execute un appel LLM et journalise systematiquement le resultat.

    Ne prend pas de `Session` de l'appelant : la journalisation ecrit et
    committe sur sa propre session (voir la note de module), independamment
    de toute transaction en cours chez l'appelant.

    En echec, le module journalise `status = error` puis **remonte
    l'erreur** — c'est `10-orchestration-jobs.md` qui decide de la suite
    (retry, passage du run en `failed`), jamais ce module
    (`03-generation-article.md#interface-d-abstraction-llm`).
    """
    try:
        completion = client.complete(messages, model_name=model_name, params=params)
    except LLMValidationError:
        # Aucun appel n'a ete emis au fournisseur : pas d'enregistrement,
        # `llm_calls` ne doit contenir qu'un enregistrement par appel
        # **effectif** (`09-stockage.md`).
        raise
    except LLMError as exc:
        _persist(
            _build_call(
                client=client,
                component=component,
                run_id=run_id,
                target_type=target_type,
                target_id=target_id,
                model_name=model_name,
                prompt_version_id=prompt_version_id,
                input_tokens=0,
                output_tokens=0,
                cost_estimate=None,
                status="error",
                error_message=str(exc)[:500],
            )
        )
        raise
    except Exception as exc:
        # Journalise aussi les echecs non normalises par l'adaptateur (bug
        # d'implementation, exception SDK hors hierarchie prevue) — un audit
        # de securite du jalon 5 a signale qu'un tel echec, apres un appel
        # reseau eventuellement abouti et facture, ne laissait sinon aucune
        # trace. Non normalise en `LLMError` : la nature exacte de
        # l'exception reste utile a l'appelant.
        _persist(
            _build_call(
                client=client,
                component=component,
                run_id=run_id,
                target_type=target_type,
                target_id=target_id,
                model_name=model_name,
                prompt_version_id=prompt_version_id,
                input_tokens=0,
                output_tokens=0,
                cost_estimate=None,
                status="error",
                error_message=format_error_message(exc),
            )
        )
        raise

    _persist(
        _build_call(
            client=client,
            component=component,
            run_id=run_id,
            target_type=target_type,
            target_id=target_id,
            model_name=completion.model_name,
            prompt_version_id=prompt_version_id,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            cost_estimate=estimate_cost(
                completion.model_name,
                input_tokens=completion.input_tokens,
                output_tokens=completion.output_tokens,
            ),
            status="success",
            error_message=None,
        )
    )
    return completion


def _build_call(
    *,
    client: LLMClient,
    component: Component,
    run_id: uuid.UUID | None,
    target_type: str | None,
    target_id: uuid.UUID | None,
    model_name: str,
    prompt_version_id: uuid.UUID | None,
    input_tokens: int,
    output_tokens: int,
    cost_estimate: Decimal | None,
    status: str,
    error_message: str | None,
) -> LLMCall:
    return LLMCall(
        user_id=client.user_id,
        run_id=run_id,
        component=component.value,
        target_type=target_type,
        target_id=target_id,
        provider=client.provider,
        model_name=model_name,
        prompt_version_id=prompt_version_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        cost_estimate=cost_estimate,
        currency=CURRENCY,
        status=status,
        error_message=error_message,
    )
