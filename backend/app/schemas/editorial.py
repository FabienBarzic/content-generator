"""Schemas du calendrier editorial (`11-backend-api.md#calendrier-editorial`)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TopicStatus(StrEnum):
    """Statuts de `editorial_topics` (`09-stockage.md`, table `editorial_topics`).

    Valeurs en francais : ce sont des valeurs metier, conformement a la
    convention de langue de `meta.md`. Elles sont reprises telles quelles de la
    spec, sans enum divergent
    (`09-stockage.md#points-de-vigilance-pour-les-composants-consommateurs`).
    """

    A_TRAITER = "a_traiter"
    PLANIFIE = "planifie"
    TRAITE = "traite"


# Transitions autorisees depuis chaque statut.
#
# Valider l'etat de depart ne suffisait pas : un sujet `planifie` — donc
# rattache a un run en cours — pouvait etre repasse a `a_traiter` puis
# supprime, contournant en deux appels la garde de suppression. Et un sujet
# pouvait etre place directement en `traite` sans article, le rendant
# definitivement ni modifiable ni supprimable.
ALLOWED_TRANSITIONS: dict[TopicStatus, frozenset[TopicStatus]] = {
    TopicStatus.A_TRAITER: frozenset({TopicStatus.PLANIFIE}),
    # Retour a `a_traiter` autorise : un run echoue doit rendre son sujet a la
    # reserve.
    TopicStatus.PLANIFIE: frozenset({TopicStatus.A_TRAITER, TopicStatus.TRAITE}),
    # Terminal — un sujet traite a produit un article, cf. la garde de
    # modification.
    TopicStatus.TRAITE: frozenset(),
}


# Borne haute du poids. Sans elle, le parseur JSON accepte le litteral
# `Infinity` — qui satisfait `ge=0`, se stocke dans une colonne `Numeric` non
# contrainte, et casse ensuite l'ordonnancement de la liste comme la selection
# ponderee du calendrier editorial.
MAX_TOPIC_WEIGHT = Decimal("1000")


class TopicCreate(BaseModel):
    # `extra="forbid"` : un champ inconnu est refuse plutot qu'ignore
    # silencieusement. Ignorer laisse le client croire, sur un 200, qu'il a
    # modifie une valeur en lecture seule.
    model_config = ConfigDict(extra="forbid")

    angle_label: str = Field(min_length=1, max_length=500)
    weight: Decimal = Field(default=Decimal("1.0"), ge=0, le=MAX_TOPIC_WEIGHT)


class TopicUpdate(BaseModel):
    """Champs modifiables. Tous optionnels : mise a jour partielle."""

    model_config = ConfigDict(extra="forbid")

    angle_label: str | None = Field(default=None, min_length=1, max_length=500)
    weight: Decimal | None = Field(default=None, ge=0, le=MAX_TOPIC_WEIGHT)
    status: TopicStatus | None = None


class TopicResponse(BaseModel):
    id: uuid.UUID
    angle_label: str
    status: TopicStatus
    weight: Decimal
    last_used_at: datetime | None
    created_at: datetime
