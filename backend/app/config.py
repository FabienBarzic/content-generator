"""Configuration applicative, lue exclusivement depuis l'environnement.

Aucune valeur de secret n'est stockee ici ni en base applicative : en
production les secrets viennent de Scaleway Secret Manager
(specs/components/14-configuration-secrets.md), en local du fichier `.env`
place a la racine du depot et exclu du versionnement.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# app/config.py -> app -> backend -> racine du depot
REPO_ROOT = Path(__file__).resolve().parents[2]

# Longueur minimale de la cle de signature JWT (RFC 7518 §3.2 pour HS256).
MIN_JWT_SECRET_BYTES = 32

# Environnements ou les doublures de developpement sont tolerees. Partout
# ailleurs, selectionner une doublure doit faire echouer explicitement plutot
# que degrader silencieusement la securite.
ENVIRONMENTS_ALLOWING_TEST_DOUBLES = frozenset({"local", "ci", "test"})

# Valeurs de `.env.example` : elles satisfont le controle de longueur mais sont
# publiquement connues, donc equivalentes a une absence de secret. Un
# deploiement qui copie `.env.example` sans le remplacer permettrait de forger
# un JWT pour n'importe quel `user_id`.
FORBIDDEN_JWT_SECRETS = frozenset(
    {
        "remplacer-par-une-valeur-aleatoire-de-32-octets-minimum",
        "change-me-in-local-dev-only",
        # `.github/workflows/ci.yml`, job `backend` — publiquement connue au
        # meme titre que les deux precedentes (audit de securite, jalon 10).
        "ci-only-not-a-real-secret-at-least-32-bytes-long",
    }
)


class Settings(BaseSettings):
    """Parametres d'execution du backend."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        # `.env` porte aussi les cles consommees par les jalons ulterieurs
        # (LLM, OAuth, recherche web) : les ignorer plutot que d'echouer.
        extra="ignore",
    )

    # Aucun defaut : un audit de securite du jalon 10 a signale qu'un defaut
    # `"local"` faisait echouer *ouvert* toutes les doublures de
    # developpement (`allows_test_doubles`) des que la variable est absente,
    # y compris pour le nouveau point de substitution de `dispatch()`
    # (`app/services/dispatch_fixtures.py`) — un deploiement qui oublie cette
    # variable servirait alors silencieusement des articles entierement
    # fictifs a la place de vrais appels LLM, sans aucune erreur visible.
    app_env: str
    database_url: str

    # --- Frontend (`12-frontend-web.md`) ---
    # Cible de redirection du callback OAuth (`app/routers/credentials.py`) une
    # fois l'echange termine : ce endpoint est atteint par une redirection du
    # navigateur depuis la plateforme sociale, jamais par un appel `fetch` du
    # frontend, il doit donc renvoyer une redirection HTML vers un ecran
    # utilisable plutot qu'un corps JSON brut. Necessite de connaitre
    # l'origine du frontend, absente avant ce jalon (aucun frontend n'existait
    # pour la recevoir).
    frontend_base_url: str = "http://localhost:3000"

    # --- Authentification (`13-auth-multi-tenant.md#connexion`) ---
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    # Access token court, refresh token long : un vol d'access token expire
    # vite, et le refresh est revocable via `auth_sessions`.
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30

    # --- Reinitialisation de mot de passe (#reinitialisation-de-mot-de-passe) ---
    password_reset_ttl_minutes: int = 60
    # `state` OAuth : duree volontairement courte, le flow est immediat.
    oauth_state_ttl_minutes: int = 10

    # --- Protection brute force (#securite-complementaire) ---
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15
    # Rate limiting general sur l'ensemble de l'API
    # (`11-backend-api.md#principes`).
    rate_limit_window_seconds: int = 60
    rate_limit_max_requests: int = 120

    # --- Veille (`01-veille.md`) ---
    # Secret d'infrastructure, global au systeme : cette cle n'est pas modelisee
    # dans `credential_references`, table strictement scopee par `user_id`
    # (#integration-technique-de-recherche).
    web_search_api_key: str = ""
    # Fenetre de fraicheur pour la recherche d'actualite chaude.
    search_freshness_days: int = 14
    # 3 a 5 requetes ciblees par run, jamais une requete generique unique
    # (#mecanique-de-collecte-par-run). Le plafond borne aussi le cout : c'est
    # le quota de requetes de recherche par run de
    # `16-securite-transverse.md#synthese-des-risques-et-mitigations`.
    search_queries_min: int = 3
    search_queries_max: int = 5
    search_results_per_query: int = 5
    # Fenetre d'anti-repetition sur les URLs deja collectees.
    monitoring_dedup_weeks: int = 8
    # Longueur maximale du resume conserve — « resume court, jamais de citation
    # longue » (contrainte copyright de `09-stockage.md`, table
    # `monitoring_signals`).
    monitoring_summary_max_chars: int = 500
    # Borne de longueur d'URL — constat mineur de l'audit de securite du
    # jalon 6 : `sanitize_external_url` etait moins stricte que
    # `sanitize_external_text` (pas de troncature).
    monitoring_url_max_chars: int = 2048

    # --- Quota de declenchement manuel de run ---
    # `11-backend-api.md#runs-orchestration` impose un quota « par utilisateur
    # et par periode » sans le chiffrer, et la synthese securite non plus.
    # Valeur retenue : de quoi tester et rattraper un run rate sans ouvrir un
    # abus de cout, le cycle nominal restant hebdomadaire.
    manual_run_quota: int = 3
    manual_run_quota_window_days: int = 7

    # --- Calendrier editorial (`02-calendrier-editorial.md`) ---
    # Seuil de reserve sous lequel de nouvelles propositions d'angle sont
    # generees (#mecanique-de-selection-par-run, exemple donne par la spec).
    editorial_topics_min_reserve: int = 2
    editorial_topics_proposals_min: int = 1
    editorial_topics_proposals_max: int = 3
    # Fenetre pendant laquelle un sujet recemment selectionne recoit un poids
    # effectif reduit ("penalite temporaire", #mecanique-de-selection-par-run) ;
    # au-dela, son poids configure s'applique de nouveau sans restriction.
    # Trois semaines : au-dela d'un mois de cycle hebdomadaire, un sujet a
    # poids eleve ne devrait plus etre penalise pour un usage ancien.
    editorial_topic_cooldown_days: int = 21
    editorial_topic_recency_penalty: float = 0.1
    # Appel LLM "leger" de proposition d'angle
    # (#mecanique-de-selection-par-run) : pas de `prompt_versions` dedie
    # (seuls `article_generation` et `social_repurposing` sont semes, cf.
    # `03-generation-article.md#creation-de-la-premiere-version-v1`).
    editorial_topic_proposal_max_tokens: int = 512

    # --- Generation d'article (`03-generation-article.md`) ---
    article_generation_max_tokens: int = 4096

    # --- Echappement explicite vers les vrais fournisseurs en local ---
    # `dispatch_fixtures.py` bascule tout `dispatch()` sur des doublures des
    # que `allows_test_doubles` est vrai — y compris en `local`, ou un
    # developpeur peut vouloir declencher un vrai appel pour juger de la
    # qualite reelle d'un article ou d'une recherche. Deux flags independants
    # (pas un seul global) : le LLM engage un cout par appel nettement plus
    # eleve que la recherche web et facture la cle personnelle de
    # l'utilisateur, alors que la recherche utilise une cle d'infrastructure
    # quasi gratuite — les deux n'ont pas a etre forces ensemble. Desactives
    # par defaut (fail-closed, meme discipline que `allows_test_doubles`).
    force_real_llm: bool = False
    force_real_search: bool = False

    # --- Declinaison sociale (`04-declinaison-sociale.md`) ---
    social_post_max_tokens: int = 1024

    # --- Orchestration (`10-orchestration-jobs.md`) ---
    # Etape 6 (publication) : erreurs transitoires retentees automatiquement,
    # jusqu'a 3 tentatives avec un backoff croissant
    # (`#gestion-des-erreurs-par-etape`,
    # `06-publication-api.md#gestion-des-erreurs-et-retry`). Valeurs non
    # chiffrees par la spec, retenues a l'implementation.
    publication_retry_max_attempts: int = 3
    publication_retry_backoff_seconds: float = 1.0

    # --- Mesure de performance (`07-mesure-performance.md`) ---
    # Points de collecte J+1 et J+7 apres publication
    # (`#mecanique-de-collecte`, exemple donne par la spec).
    metrics_collection_day_1: int = 1
    metrics_collection_day_2: int = 7

    @property
    def cookies_require_https(self) -> bool:
        """Positionne l'attribut `Secure` des cookies de session.

        `13-auth-multi-tenant.md#connexion` impose `Secure` ; en developpement
        local le navigateur rejetterait alors le cookie sur `http://localhost`.
        Seul l'environnement local deroge — jamais la production.
        """
        return self.app_env != "local"

    @field_validator("jwt_secret")
    @classmethod
    def _reject_weak_jwt_secret(cls, value: str) -> str:
        """Impose une cle de signature d'au moins 32 octets.

        HS256 derive une cle HMAC-SHA256 : en dessous de 32 octets, la cle est
        plus courte que la sortie du hash et affaiblit la signature (RFC 7518
        §3.2). Echouer au demarrage plutot que d'emettre un avertissement — un
        warning dans les logs ne serait jamais lu, et le systeme tournerait en
        production avec des jetons faiblement signes.
        """
        if len(value.encode()) < MIN_JWT_SECRET_BYTES:
            raise ValueError(
                f"JWT_SECRET doit faire au moins {MIN_JWT_SECRET_BYTES} octets "
                f"(actuellement {len(value.encode())})."
            )
        if value in FORBIDDEN_JWT_SECRETS:
            raise ValueError(
                "JWT_SECRET est encore la valeur d'exemple, publiquement "
                "connue. Generer une vraie valeur : "
                'python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return value

    @property
    def allows_test_doubles(self) -> bool:
        """Autorise les implementations de developpement.

        Faux en production : y selectionner une doublure signifierait secrets en
        memoire de process, emails non envoyes, revocation OAuth inoperante et
        validation de cle API contournee — quatre degradations silencieuses.
        """
        return self.app_env in ENVIRONMENTS_ALLOWING_TEST_DOUBLES

    @property
    def use_real_llm_in_dispatch(self) -> bool:
        """Echappement vers le vrai LLM pour `dispatch()`, `local` uniquement.

        Restreint a `app_env == "local"` et non a `allows_test_doubles` au
        sens large : si la variable etait positionnee par erreur en `ci` ou
        `test`, aucun appel reel ne doit s'y produire — c'est la contrainte
        non negociable de
        `17-pratiques-ingenierie.md#interface-llm-mockable`, qui doit tenir
        meme sous une mauvaise configuration.
        """
        return self.app_env == "local" and self.force_real_llm

    @property
    def use_real_search_in_dispatch(self) -> bool:
        """Echappement vers la vraie recherche web pour `dispatch()`, `local`
        uniquement — meme restriction que `use_real_llm_in_dispatch`."""
        return self.app_env == "local" and self.force_real_search

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        """Force le driver psycopg3 attendu par SQLAlchemy.

        `.env.example` documente une URL PostgreSQL standard
        (`postgresql://...`), directement utilisable par `psql` ou un client
        tiers. SQLAlchemy, lui, resoudrait ce prefixe vers psycopg2 qui n'est
        pas une dependance du projet.
        """
        prefix = "postgresql://"
        if value.startswith(prefix):
            return f"postgresql+psycopg://{value[len(prefix) :]}"
        return value


@lru_cache
def get_settings() -> Settings:
    """Retourne les parametres, instancies une seule fois par process."""
    return Settings()
