"""Cycle de vie des versions de prompt.

`03-generation-article.md#cycle-de-vie-des-versions-de-prompt` : ressource
partagee entre tous les utilisateurs, geree par l'equipe produit — sans role
`admin` expose via `13-auth-multi-tenant.md` en v1, l'activation ne passe donc
**pas** par un endpoint HTTP mais par la commande CLI
`app.cli.activate_prompt_version` (#creation-d-une-nouvelle-version).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Component, PromptVersion


class PromptVersionNotFoundError(LookupError):
    """Aucune version portant ce libelle n'existe pour ce composant."""


class NoActivePromptVersionError(LookupError):
    """Aucune version active pour ce composant.

    Ne devrait jamais se produire en fonctionnement normal — la migration de
    seed (`0006_seed_versions_de_prompt.py`) active `v1` au premier
    deploiement — mais un composant qui assemble un prompt doit echouer
    explicitement plutot que d'envoyer un `system` vide au fournisseur.
    """


def get_active_prompt_version(session: Session, component: Component) -> PromptVersion:
    """Version active du prompt pour ce composant.

    Consomme par `article_generation.py` et `social_repurposing.py` — jamais
    d'assemblage de prompt sans passer par cette resolution, pour que la
    version effectivement utilisee soit toujours celle enregistree comme
    active (`03-generation-article.md#un-seul-prompt-actif-a-la-fois`).
    """
    version = session.scalar(
        select(PromptVersion).where(
            PromptVersion.component == component.value,
            PromptVersion.is_active.is_(True),
        )
    )
    if version is None:
        raise NoActivePromptVersionError(
            f"Aucune version active pour le composant '{component.value}'."
        )
    return version


def activate_prompt_version(
    session: Session, *, component: str, version_label: str
) -> PromptVersion:
    """Active `version_label` pour `component`, desactive l'ancienne active.

    Desactivation puis activation en deux `flush` distincts au sein de la
    **meme transaction** (#creation-d-une-nouvelle-version) : l'index unique
    partiel `uq_prompt_versions_active_per_component` interdit deux versions
    actives simultanement, et l'ordre d'ecriture ne doit pas dependre de
    l'ordre non garanti dans lequel SQLAlchemy flush deux lignes independantes
    d'une meme table — d'ou les deux etapes separees plutot qu'un flush
    unique, qui violerait transitoirement la contrainte si l'activation
    s'executait avant la desactivation.
    """
    target = session.scalar(
        select(PromptVersion).where(
            PromptVersion.component == component,
            PromptVersion.version_label == version_label,
        )
    )
    if target is None:
        raise PromptVersionNotFoundError(
            f"Aucune version '{version_label}' pour le composant '{component}'."
        )

    currently_active = session.scalars(
        select(PromptVersion).where(
            PromptVersion.component == component,
            PromptVersion.is_active.is_(True),
        )
    ).all()
    for version in currently_active:
        if version.id != target.id:
            version.is_active = False
    session.flush()

    target.is_active = True
    session.flush()
    return target
