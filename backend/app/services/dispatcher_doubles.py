"""Double de `JobDispatcher` pour le developpement et les tests.

**Critique pour la securite des tests** : `SynchronousJobDispatcher` execute
le job d'orchestration reel des son invocation — recherche web, appels LLM,
publication compris. Tout test HTTP qui declenche un `POST /runs/trigger` ou
la derniere action de revue d'un run doit donc systematiquement passer par ce
double (branche par defaut dans `tests/conftest.py`), jamais par le
dispatcher reel — sans quoi la regle « aucun appel LLM/reseau reel dans les
tests » (`17-pratiques-ingenierie.md#interface-llm-mockable`) serait violee a
chaque test qui touche ces endpoints, pas seulement ceux qui testent
l'orchestration elle-meme.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass
class RecordingJobDispatcher:
    """Enregistre les invocations sans jamais executer le job."""

    dispatched: list[uuid.UUID] = field(default_factory=list)
    resumed: list[tuple[uuid.UUID, uuid.UUID]] = field(default_factory=list)

    def dispatch(self, user_id: uuid.UUID) -> None:
        self.dispatched.append(user_id)

    def resume(self, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
        self.resumed.append((user_id, run_id))
