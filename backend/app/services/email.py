"""Envoi d'emails transactionnels.

`12-frontend-web.md#notifications` laisse explicitement le canal « a preciser
lors de l'implementation ». Cette abstraction permet de le trancher au jalon de
deploiement sans bloquer les jalons intermediaires, et garantit qu'aucun test
n'envoie d'email reel.

Usages prevus : lien de reinitialisation de mot de passe (jalon 2), puis
notification de passage en `waiting_review` (`05-revue-humaine.md#declenchement`).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    """Contrat commun a toutes les implementations d'envoi."""

    def send(self, to: str, subject: str, body: str) -> None: ...


class LogEmailSender:
    """Ecrit l'email dans les logs au lieu de l'envoyer.

    Utilise en developpement local. Le corps est journalise en clair : c'est
    acceptable ici parce qu'il ne contient qu'un lien a usage unique et de
    courte duree, mais l'implementation reelle ne devra rien journaliser.
    """

    def send(self, to: str, subject: str, body: str) -> None:
        logger.info("Email a %s — %s\n%s", to, subject, body)


@dataclass
class RecordingEmailSender:
    """Double de test : conserve les envois au lieu de les emettre.

    Permet d'asserter qu'un email a bien ete declenche, sans dependance reseau
    (`17-pratiques-ingenierie.md#strategie-de-tests`).
    """

    sent: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


_log_sender = LogEmailSender()


def get_email_sender() -> EmailSender:
    """Dependance FastAPI fournissant l'expediteur d'emails.

    *Fail closed* : `LogEmailSender` journalise le jeton de reinitialisation en
    clair et n'envoie rien. Hors developpement, c'est a la fois une fuite de
    secret dans les logs applicatifs et une fonctionnalite muette.
    """
    settings = get_settings()
    if not settings.allows_test_doubles:
        raise RuntimeError(
            f"LogEmailSender est interdit en environnement '{settings.app_env}' : "
            "brancher un fournisseur d'envoi reel."
        )
    return _log_sender
