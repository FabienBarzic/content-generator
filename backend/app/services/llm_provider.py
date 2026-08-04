"""Resolution du client LLM effectif pour un utilisateur.

`03-generation-article.md#gestion-multi-fournisseur` : en v1, un run utilise
le `default_llm_provider` de l'utilisateur, resolu via son `user_llm_configs`
actif puis le `credential_references` associe — **jamais de fallback
automatique** vers un autre fournisseur si le credential n'est pas valide, le
run doit echouer explicitement.

Point de passage unique : `article_generation.py` et `social_repurposing.py`
doivent partager le **meme** `ResolvedLLMProvider` au sein d'un run — jamais
resoudre a nouveau independamment — pour respecter la contrainte de
`04-declinaison-sociale.md#interfaces-avec-les-autres-composants` : « meme
fournisseur que celui utilise pour l'article, pas de melange de fournisseurs
au sein d'un meme run ».
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CredentialReference, LLMProvider, User, UserLLMConfig
from app.services import credentials
from app.services.llm import LLMClient
from app.services.llm_anthropic import AnthropicLLMClient
from app.services.secrets import SecretStore


class LLMProviderUnavailableError(RuntimeError):
    """Aucun credential valide pour le fournisseur par defaut de l'utilisateur.

    A charge de l'appelant — l'orchestration, `10-orchestration-jobs.md`, pas
    encore implementee — de faire passer le run en `failed` avec un message
    explicite. Ce module ne fait jamais basculer vers un autre fournisseur.
    """


@dataclass(frozen=True)
class ResolvedLLMProvider:
    """Client pret a l'emploi et modele a utiliser pour tous les appels du run."""

    client: LLMClient
    model_name: str


def resolve_llm_provider(
    session: Session, user: User, *, secret_store: SecretStore
) -> ResolvedLLMProvider:
    """Resout `default_llm_provider` en client appelable.

    Chemin de resolution litteral de la spec : `user_llm_configs` (qui porte
    aussi `model_name`, necessaire a l'appel) -> `credential_reference_id` ->
    valeur en Secret Manager. Lit la reference directement plutot que de
    repasser par `credentials.resolve_secret` (qui refait une recherche
    independante par `purpose`) : `UserLLMConfig.credential_reference_id` la
    designe deja sans ambiguite.
    """
    provider = user.default_llm_provider

    config = session.scalar(
        select(UserLLMConfig).where(
            UserLLMConfig.user_id == user.id,
            UserLLMConfig.provider == provider,
            UserLLMConfig.is_active.is_(True),
        )
    )
    if config is None:
        raise LLMProviderUnavailableError(
            f"Aucune configuration active pour le fournisseur {provider.value}."
        )

    reference = session.get(CredentialReference, config.credential_reference_id)
    if reference is None or reference.status != credentials.STATUS_VALID:
        raise LLMProviderUnavailableError(
            f"Le credential du fournisseur {provider.value} n'est pas valide."
        )

    # Seul fournisseur reellement branche en v1
    # (`03-generation-article.md#gestion-multi-fournisseur`) — verifie ici,
    # apres la validation du credential, pour que le message d'erreur le plus
    # specifique (credential invalide vs fournisseur non branche) l'emporte.
    if provider is not LLMProvider.ANTHROPIC:
        raise LLMProviderUnavailableError(
            f"Le fournisseur {provider.value} n'est pas encore branche "
            "derriere l'interface LLM."
        )

    api_key = secret_store.read(reference.secret_manager_ref)
    client = AnthropicLLMClient(api_key=api_key, user_id=user.id)
    return ResolvedLLMProvider(client=client, model_name=config.model_name)
