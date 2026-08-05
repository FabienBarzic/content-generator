"""Adaptateurs vers les fournisseurs externes, tous mockables.

Ce module ne contient **aucun appel reseau reel** a ce stade. Il definit les
contrats et fournit des implementations de developpement ; les vrais clients
HTTP arrivent avec les composants qui les consomment — appels LLM au jalon des
generations, publication et revocation OAuth au jalon de publication.

Cette separation est ce qui permet a
`17-pratiques-ingenierie.md#interface-llm-mockable` d'etre tenu : aucun test
unitaire ou d'integration ne joint un fournisseur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.config import get_settings
from app.models import LLMProvider, SocialPlatform


class LLMKeyValidator(Protocol):
    """Validation minimale d'une cle API avant enregistrement.

    `14-configuration-secrets.md#cles-api-llm-anthropic-openai-deepseek-mistral`
    impose une requete legere au fournisseur **avant** sauvegarde, pour detecter
    une cle invalide immediatement plutot qu'a la premiere generation
    hebdomadaire — c'est-a-dire une semaine plus tard, sur un run echoue.
    """

    def validate(self, provider: LLMProvider, api_key: str) -> bool: ...


@dataclass(frozen=True)
class OAuthTokens:
    """Jetons issus d'un echange OAuth2.

    Regroupes en un seul objet parce qu'ils sont ecrits dans **une seule**
    entree Secret Manager : la rotation du refresh met les deux valeurs a jour
    atomiquement, alors que deux entrees separees pourraient se desynchroniser
    si l'ecriture echouait entre les deux.
    """

    access_token: str
    refresh_token: str | None = None


class OAuthClient(Protocol):
    """Flow OAuth2 d'une plateforme sociale."""

    def authorization_url(
        self, platform: SocialPlatform, *, state: str, redirect_uri: str
    ) -> str: ...

    def exchange_code(
        self, platform: SocialPlatform, *, code: str, redirect_uri: str
    ) -> OAuthTokens: ...

    def refresh(self, platform: SocialPlatform, tokens: OAuthTokens) -> OAuthTokens:
        """Echange un refresh token contre un nouvel access token.

        `14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` (§4.2.5)
        impose de rafraichir avant de considerer un credential expire — un
        access token de courte duree de vie (Twitter/X) ne doit pas forcer une
        reconnexion complete a chaque publication
        (`06-publication-api.md#gestion-des-erreurs-et-retry`,
        `app/services/credentials.py:call_platform_with_refresh`).

        **Contrat d'exception** (audit de securite, jalon 8) : si le refresh
        token lui-meme est rejete par la plateforme, lever
        `app.services.credentials.PlatformAuthenticationError` — c'est ce cas-la,
        et uniquement celui-la, que `#gestion-des-erreurs-et-retry` §7 destine
        au statut `expired`. Toute autre exception (reseau, timeout, 5xx) doit
        se propager telle quelle : `call_platform_with_refresh` ne l'interprete
        pas comme un rejet et n'expire pas le credential dessus — un
        `except Exception` non discriminant a cet endroit a ete l'objet d'un
        constat d'audit precedent (confondre panne transitoire et rejet reel).
        """
        ...

    def revoke(self, platform: SocialPlatform, tokens: OAuthTokens) -> None:
        """Revoque cote plateforme.

        `14-configuration-secrets.md#revocation-manuelle` : sans cet appel, le
        jeton reste valide chez le fournisseur malgre la revocation apparente
        cote application.
        """
        ...


class AcceptingLLMKeyValidator:
    """Validateur de developpement : accepte toute cle non vide.

    Volontairement permissif et non silencieux sur son role — il n'existe que
    pour que le flux complet soit exercable en local sans cle reelle.
    """

    def validate(self, provider: LLMProvider, api_key: str) -> bool:
        return bool(api_key.strip())


@dataclass
class StubOAuthClient:
    """Client OAuth de developpement, sans appel reseau.

    Conserve les revocations demandees, ce qui permet de verifier en test que
    l'appel de revocation cote plateforme a bien ete emis — la mitigation la
    plus facile a oublier du cycle de vie d'un credential.
    """

    revoked: list[tuple[SocialPlatform, OAuthTokens]] = field(default_factory=list)
    # Permet aux tests de simuler un echec de `refresh` — qu'il s'agisse d'un
    # vrai rejet (`credentials.PlatformAuthenticationError`, construite par
    # l'appelant pour eviter un import circulaire de ce module vers
    # `credentials.py`) ou d'une panne transitoire (n'importe quelle autre
    # exception) — sans coder en dur un type d'exception ici.
    refresh_error: Exception | None = None

    def authorization_url(
        self, platform: SocialPlatform, *, state: str, redirect_uri: str
    ) -> str:
        return (
            f"https://oauth.{platform.value}.invalid/authorize"
            f"?state={state}&redirect_uri={redirect_uri}"
        )

    def exchange_code(
        self, platform: SocialPlatform, *, code: str, redirect_uri: str
    ) -> OAuthTokens:
        return OAuthTokens(
            access_token=f"access-{platform.value}-{code}",
            refresh_token=f"refresh-{platform.value}-{code}",
        )

    def refresh(self, platform: SocialPlatform, tokens: OAuthTokens) -> OAuthTokens:
        if self.refresh_error is not None:
            raise self.refresh_error
        if tokens.refresh_token is None:
            raise ValueError("Aucun refresh token a echanger.")
        return OAuthTokens(
            access_token=f"refreshed-{platform.value}-{tokens.refresh_token}",
            refresh_token=tokens.refresh_token,
        )

    def revoke(self, platform: SocialPlatform, tokens: OAuthTokens) -> None:
        self.revoked.append((platform, tokens))


_llm_key_validator = AcceptingLLMKeyValidator()
_oauth_client = StubOAuthClient()


def _reject_double(name: str) -> RuntimeError:
    settings = get_settings()
    return RuntimeError(
        f"{name} est interdit en environnement '{settings.app_env}' : "
        "brancher l'implementation reelle du fournisseur."
    )


def get_llm_key_validator() -> LLMKeyValidator:
    """*Fail closed* : accepter toute cle contournerait la validation exigee
    par `14-configuration-secrets.md#cles-api-llm-anthropic-openai-deepseek-mistral`
    avant sauvegarde.
    """
    if not get_settings().allows_test_doubles:
        raise _reject_double("AcceptingLLMKeyValidator")
    return _llm_key_validator


def get_oauth_client() -> OAuthClient:
    """*Fail closed* : le stub ne revoque rien cote plateforme, ce que
    `14-configuration-secrets.md#revocation-manuelle` decrit precisement comme
    insuffisant.
    """
    if not get_settings().allows_test_doubles:
        raise _reject_double("StubOAuthClient")
    return _oauth_client
