"""Doubles de `SocialPublisherClient` pour le developpement et les tests.

Aucun test ne joint une plateforme sociale reelle
(`17-pratiques-ingenierie.md#interface-llm-mockable`, meme discipline que pour
le LLM et la recherche web) : rapide, deterministe, sans cout ni dependance
reseau. Meme structure que `app/services/llm_doubles.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count

from app.config import get_settings
from app.models import SocialPlatform
from app.services.publication import (
    AuthenticationError,
    PublishError,
    SocialPublisherClient,
)

_external_ids = count(1)


@dataclass
class RecordingSocialPublisherClient:
    """Retourne un identifiant externe programme, enregistre les appels recus."""

    calls: list[tuple[SocialPlatform, str, str]] = field(default_factory=list)

    def publish(
        self, platform: SocialPlatform, *, content: str, access_token: str
    ) -> str:
        self.calls.append((platform, content, access_token))
        return f"ext-{next(_external_ids)}"


@dataclass
class FailingSocialPublisherClient:
    """Echoue systematiquement — verifie le chemin `status = failed`."""

    message: str = "La plateforme a refuse la publication."
    authentication_error: bool = False

    def publish(
        self, platform: SocialPlatform, *, content: str, access_token: str
    ) -> str:
        if self.authentication_error:
            raise AuthenticationError(self.message)
        raise PublishError(self.message)


@dataclass
class TokenExpiringSocialPublisherClient:
    """Refuse tout jeton different de `valid_token`.

    Modelise un access token expire (401) qui redevient utilisable apres
    rafraichissement — verifie que `attempt_publication` retente bien avec le
    nouveau jeton plutot que d'expirer le credential des le premier echec
    (`06-publication-api.md#gestion-des-erreurs-et-retry`,
    `14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` §4.2.5).
    """

    valid_token: str
    calls: list[tuple[SocialPlatform, str, str]] = field(default_factory=list)

    def publish(
        self, platform: SocialPlatform, *, content: str, access_token: str
    ) -> str:
        self.calls.append((platform, content, access_token))
        if access_token != self.valid_token:
            raise AuthenticationError("Jeton expire.")
        return f"ext-{next(_external_ids)}"


_social_publisher_client = RecordingSocialPublisherClient()


def get_social_publisher_client() -> SocialPublisherClient:
    """Dependance FastAPI/orchestration fournissant le client de publication.

    *Fail closed* : aucun adaptateur reel n'existe encore pour LinkedIn/Twitter
    (`app/services/publication.py`, docstring de `SocialPublisherClient`) —
    servir une doublure hors developpement publierait silencieusement du
    contenu factice a la place d'un vrai post, ou pire, echouerait de facon
    non evidente. Point de substitution unique pour le jalon de deploiement :
    brancher l'adaptateur reel ici suffira.
    """
    settings = get_settings()
    if not settings.allows_test_doubles:
        raise RuntimeError(
            "RecordingSocialPublisherClient est interdit en environnement "
            f"'{settings.app_env}' : aucun adaptateur reel n'existe encore "
            "pour LinkedIn/Twitter, brancher l'implementation reelle du "
            "fournisseur (jalon de deploiement)."
        )
    return _social_publisher_client
