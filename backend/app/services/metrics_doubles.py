"""Doubles de `EngagementMetricsClient` pour le developpement et les tests.

Aucun test ne joint une plateforme sociale reelle
(`17-pratiques-ingenierie.md#interface-llm-mockable`, meme discipline que pour
le LLM, la recherche web et la publication) : rapide, deterministe, sans cout
ni dependance reseau. Meme structure que `app/services/publication_doubles.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.config import get_settings
from app.models import SocialPlatform
from app.services.metrics_collection import (
    AuthenticationError,
    EngagementMetricsClient,
    EngagementSnapshot,
    MetricsCollectionError,
)

_DEFAULT_SNAPSHOT = EngagementSnapshot(
    impressions=1000, likes=50, comments=5, shares=2, clicks=20
)


@dataclass
class RecordingEngagementMetricsClient:
    """Retourne un instantane programme, enregistre les appels recus."""

    snapshot: EngagementSnapshot = _DEFAULT_SNAPSHOT
    calls: list[tuple[SocialPlatform, str, str]] = field(default_factory=list)

    def fetch_engagement(
        self, platform: SocialPlatform, *, external_post_id: str, access_token: str
    ) -> EngagementSnapshot:
        self.calls.append((platform, external_post_id, access_token))
        return self.snapshot


@dataclass
class FailingEngagementMetricsClient:
    """Echoue systematiquement — verifie que l'echec est bien propage."""

    message: str = "La plateforme a refuse la requete de metriques."
    authentication_error: bool = False

    def fetch_engagement(
        self, platform: SocialPlatform, *, external_post_id: str, access_token: str
    ) -> EngagementSnapshot:
        if self.authentication_error:
            raise AuthenticationError(self.message)
        raise MetricsCollectionError(self.message)


@dataclass
class TokenExpiringEngagementMetricsClient:
    """Refuse tout jeton different de `valid_token`.

    Meme raisonnement que
    `app/services/publication_doubles.py:TokenExpiringSocialPublisherClient` :
    verifie que `collect_metrics` retente bien avec le jeton rafraichi plutot
    que d'expirer le credential des le premier echec.
    """

    valid_token: str
    snapshot: EngagementSnapshot = _DEFAULT_SNAPSHOT
    calls: list[tuple[SocialPlatform, str, str]] = field(default_factory=list)

    def fetch_engagement(
        self, platform: SocialPlatform, *, external_post_id: str, access_token: str
    ) -> EngagementSnapshot:
        self.calls.append((platform, external_post_id, access_token))
        if access_token != self.valid_token:
            raise AuthenticationError("Jeton expire.")
        return self.snapshot


_engagement_metrics_client = RecordingEngagementMetricsClient()


def get_engagement_metrics_client() -> EngagementMetricsClient:
    """Dependance fournissant le client de collecte de metriques.

    *Fail closed*, meme raisonnement que
    `app/services/publication_doubles.py:get_social_publisher_client` : aucun
    adaptateur reel n'existe encore pour les API d'engagement LinkedIn/Twitter.
    """
    settings = get_settings()
    if not settings.allows_test_doubles:
        raise RuntimeError(
            "RecordingEngagementMetricsClient est interdit en environnement "
            f"'{settings.app_env}' : aucun adaptateur reel n'existe encore "
            "pour les API d'engagement LinkedIn/Twitter, brancher "
            "l'implementation reelle du fournisseur (jalon de deploiement)."
        )
    return _engagement_metrics_client
