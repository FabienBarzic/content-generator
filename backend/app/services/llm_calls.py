"""Journalisation `llm_calls` — un enregistrement par appel LLM effectif.

`09-stockage.md` (table `llm_calls`) et
`03-generation-article.md#interface-d-abstraction-llm` l'imposent : chaque
appel est journalise individuellement, y compris en echec, pour ne perdre
aucune granularite d'analyse (cout, tokens, par utilisateur/run/composant).

`call_llm` est le point de passage unique entre un `LLMClient` et cette
journalisation — les composants appelants (proposition d'angles, generation
d'article, declinaison sociale) ne doivent jamais appeler `client.complete()`
directement, pour qu'aucun appel ne puisse manquer a `llm_calls`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models import Component, LLMCall
from app.services.llm import (
    GenerationParams,
    LLMClient,
    LLMCompletion,
    LLMError,
    LLMMessage,
)
from app.services.llm_pricing import CURRENCY, estimate_cost


def call_llm(
    session: Session,
    client: LLMClient,
    *,
    user_id: uuid.UUID,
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

    En echec, le module journalise `status = error` puis **remonte
    l'erreur** — c'est `10-orchestration-jobs.md` qui decide de la suite
    (retry, passage du run en `failed`), jamais ce module
    (`03-generation-article.md#interface-d-abstraction-llm`).
    """
    try:
        completion = client.complete(messages, model_name=model_name, params=params)
    except LLMError as exc:
        session.add(
            LLMCall(
                user_id=user_id,
                run_id=run_id,
                component=component.value,
                target_type=target_type,
                target_id=target_id,
                provider=client.provider,
                model_name=model_name,
                prompt_version_id=prompt_version_id,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                cost_estimate=None,
                currency=CURRENCY,
                status="error",
                error_message=str(exc),
            )
        )
        # Doit survivre au rollback que declenchera la propagation de
        # `LLMError` a travers `get_session` — meme piege deja rencontre pour
        # le verrouillage de connexion (`app/services/auth.py`) et l'audit de
        # callback OAuth (`app/services/credentials.py`) : sans ce commit
        # explicite, l'enregistrement d'echec n'existerait jamais en base.
        session.commit()
        raise

    session.add(
        LLMCall(
            user_id=user_id,
            run_id=run_id,
            component=component.value,
            target_type=target_type,
            target_id=target_id,
            provider=completion.provider,
            model_name=completion.model_name,
            prompt_version_id=prompt_version_id,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            total_tokens=completion.total_tokens,
            cost_estimate=estimate_cost(
                completion.model_name,
                input_tokens=completion.input_tokens,
                output_tokens=completion.output_tokens,
            ),
            currency=CURRENCY,
            status="success",
        )
    )
    session.flush()
    return completion
