# Composant 9 — Stockage

## 1. Rôle {#role}

Schéma de données unique PostgreSQL, multi-tenant (`user_id` sur toutes les tables
qui en dépendent), servant de source de vérité pour l'ensemble des composants.
Aucun composant ne doit stocker de données en dehors de ce schéma (pas de fichiers
épars, pas d'état applicatif caché).

Ce fichier est la **référence de nommage** pour tous les autres composants : tout
fichier composant qui mentionne une table ou un champ doit utiliser exactement les
noms définis ici (voir `coherence-log.md`, point de vigilance "nom des
tables/entités").

## 2. Principes de conception {#principes-de-conception}

- **Multi-tenant par colonne** (`user_id`), pas par base séparée — cf. arbitrage
  acté avec l'utilisateur (option base unique + migration facilitée, plutôt qu'une
  base SQLite par utilisateur).
- **Une thématique par utilisateur en v1** (voir `index.md`, section "Thématique
  utilisateur") : la thématique est un attribut de `users`, pas une entité à part
  multipliable. Ce choix devra être révisé explicitement si l'évolution future
  "plusieurs thématiques par utilisateur" est décidée.
- **Traçabilité systématique** : toute génération (article, post social) référence
  la version de prompt utilisée, le fournisseur LLM utilisé, et les signaux de
  veille mobilisés — condition nécessaire pour `mesure-performance` et
  `post-mortem`.
- **Enums centralisés ici** : les statuts utilisés par plusieurs composants
  (`revue-humaine`, `orchestration-jobs`, `publication-api`) sont définis une seule
  fois dans ce fichier (section 4) et réutilisés à l'identique ailleurs.
- **Pas de secret en base** : les tables de credentials ne stockent qu'une
  référence vers Scaleway Secret Manager, jamais la valeur du secret elle-même
  (détail dans `14-configuration-secrets.md`).

## 3. Vue d'ensemble des domaines de tables {#vue-d-ensemble-des-domaines-de-tables}

1. Identité & configuration : `users`, `auth_sessions`, `user_llm_configs`, `credential_references`, `audit_log`, `one_time_tokens`, `rate_limit_counters`
2. Veille : `sources`, `monitoring_signals`
3. Calendrier éditorial : `editorial_topics`
4. Orchestration : `runs`
5. Génération : `prompt_versions`, `articles`, `article_sources`, `social_posts`, `llm_calls`
6. Revue & publication : `reviews`, `publications`
7. Mesure & amélioration continue : `metrics`, `corrections`

## 4. Enums centralisés {#enums-centralises}

**Correspondance fichier composant ↔ valeur technique `component`/`current_step`** :
les fichiers de specs et les liens dans `index.md` gardent des noms de composants
en français, cohérents avec les noms de fichiers (`01-veille.md`,
`04-declinaison-sociale.md`, ...). Les valeurs techniques stockées en base
(`component`, `current_step`) sont en anglais, par cohérence avec le reste des
identifiants du schéma. Cette table fait le lien entre les deux :

| Fichier composant | Valeur `component` / `current_step` |
|---|---|
| `01-veille.md` | `monitoring` |
| `02-calendrier-editorial.md` | `editorial_calendar` |
| `03-generation-article.md` | `article_generation` |
| `04-declinaison-sociale.md` | `social_repurposing` |
| `05-revue-humaine.md` | `human_review` |
| `06-publication-api.md` | `publication` |
| `07-mesure-performance.md` | `performance_measurement` |
| `08-post-mortem.md` | `post_mortem` |
| `10-orchestration-jobs.md` | `orchestration` |

| Enum | Valeurs | Utilisé par |
|---|---|---|
| `run_status` | `pending`, `running`, `waiting_review`, `completed`, `failed` | `runs`, `orchestration-jobs` |
| `content_status` | `draft`, `in_review`, `approved`, `rejected` | `articles`, `social_posts`, `revue-humaine` |
| `publication_status` | `pending`, `published`, `failed` | `publications`, `publication-api` |
| `llm_provider` | `anthropic`, `openai`, `deepseek`, `mistral` (extensible) | `user_llm_configs`, `articles`, `social_posts` |
| `social_platform` | `linkedin`, `twitter` | `social_posts`, `publications`, `metrics` |
| `source_category` | `actualite_chaude`, `signal_terrain`, `base_interne` | `sources` (cf. `01-veille.md`) |
| `correction_type` | `ton`, `fait_errone`, `structure`, `accroche`, `sourcing`, `autre` | `corrections`, `post-mortem` |

## 5. Détail des tables {#detail-des-tables}

### 5.1 `users`

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | Identifiant utilisateur |
| `email` | TEXT | UNIQUE, NOT NULL | Identifiant de connexion |
| `password_hash` | TEXT | NOT NULL | Hash du mot de passe (détail auth dans `13-auth-multi-tenant.md`) |
| `theme_label` | TEXT | NOT NULL | Thématique en langage naturel (ex. "IA et adoption en entreprise") |
| `theme_scope` | TEXT | NOT NULL, valeur v1 fixe `tech_numerique` | Périmètre validé à l'onboarding (cf. restriction v1, `index.md#objectif-du-systeme`) |
| `default_llm_provider` | `llm_provider` | NOT NULL | Fournisseur LLM par défaut de l'utilisateur |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.2 `auth_sessions`

Sessions de connexion, matérialisées par un refresh token (jamais stocké en clair).

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `refresh_token_hash` | TEXT | NOT NULL | Hash du refresh token, jamais la valeur en clair |
| `user_agent` | TEXT | NULLABLE | |
| `ip_address` | TEXT | NULLABLE | |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |
| `expires_at` | TIMESTAMPTZ | NOT NULL | |
| `revoked_at` | TIMESTAMPTZ | NULLABLE | Renseigné en cas de déconnexion explicite ou révocation |

### 5.3 `user_llm_configs`

Permet à un utilisateur de configurer plusieurs fournisseurs LLM (un actif par
défaut, d'autres disponibles).

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `provider` | `llm_provider` | NOT NULL | |
| `model_name` | TEXT | NOT NULL | Nom du modèle chez ce fournisseur |
| `credential_reference_id` | UUID | FK → `credential_references.id`, NOT NULL | |
| `is_active` | BOOLEAN | NOT NULL, default true | |
| UNIQUE(`user_id`, `provider`, `model_name`) | | | |

### 5.4 `credential_references`

Référence vers un secret stocké dans Scaleway Secret Manager — jamais la valeur.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `purpose` | TEXT | NOT NULL | ex. `llm_anthropic`, `linkedin_oauth`, `twitter_oauth` |
| `secret_manager_ref` | TEXT | NOT NULL | Identifiant du secret côté Scaleway Secret Manager |
| `status` | TEXT | NOT NULL, default `valid` | `valid`, `expired`, `revoked` |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.5 `audit_log`

Journal des actions sensibles à but sécurité (distinct de `corrections`, qui
journalise la qualité du contenu généré, et de `reviews`, qui journalise les
décisions métier). Détail des événements couverts dans
`16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse).

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NULLABLE | Nullable pour les événements pré-authentification (ex. tentative de connexion avec un email inconnu) |
| `event_type` | TEXT | NOT NULL | ex. `login_success`, `login_failure`, `credential_created`, `credential_revoked`, `password_reset_requested`, `oauth_callback_rejected` |
| `ip_address` | TEXT | NULLABLE | |
| `user_agent` | TEXT | NULLABLE | |
| `metadata` | TEXT | NULLABLE | Détail contextuel structuré (JSON), jamais de secret en clair |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.6 `sources`

Catalogue des sources de veille, restreint au périmètre tech/numérique en v1
(catalogue partagé entre utilisateurs, pas de duplication par tenant).

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `name` | TEXT | NOT NULL | |
| `url_or_feed` | TEXT | NOT NULL | |
| `category` | `source_category` | NOT NULL | |
| `is_active` | BOOLEAN | NOT NULL, default true | |

### 5.7 `monitoring_signals`

Signaux collectés lors d'un run, rattachés à un utilisateur (résultat de recherche
contextualisé à sa thématique).

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `run_id` | UUID | FK → `runs.id`, NOT NULL | |
| `source_id` | UUID | FK → `sources.id`, NULLABLE | Nullable si résultat de recherche web libre non rattaché à une source cataloguée |
| `title` | TEXT | NOT NULL | |
| `url` | TEXT | NOT NULL | |
| `summary` | TEXT | | Résumé court, jamais de citation longue (contrainte copyright) |
| `collected_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.8 `editorial_topics`

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `angle_label` | TEXT | NOT NULL | ex. "ROI de l'adoption IA" |
| `status` | TEXT | NOT NULL, default `a_traiter` | `a_traiter`, `planifie`, `traite` |
| `weight` | NUMERIC | NOT NULL, default 1.0 | Pondération pour la sélection (cf. `02-calendrier-editorial.md`) |
| `last_used_at` | TIMESTAMPTZ | NULLABLE | |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.9 `runs`

Un run = une exécution hebdomadaire complète du pipeline pour un utilisateur.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `status` | `run_status` | NOT NULL, default `pending` | |
| `current_step` | TEXT | NULLABLE | Étape en cours, cf. table de correspondance #enums-centralises (`monitoring`, `article_generation`, ...) |
| `started_at` | TIMESTAMPTZ | NULLABLE | |
| `finished_at` | TIMESTAMPTZ | NULLABLE | |
| `error_message` | TEXT | NULLABLE | Renseigné si `status = failed` |

### 5.10 `prompt_versions`

Versionning des prompts, partagé entre utilisateurs (amélioration continue
globale), pas de duplication par tenant en v1.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `component` | TEXT | NOT NULL | `article_generation` ou `social_repurposing`, cf. table de correspondance #enums-centralises |
| `version_label` | TEXT | NOT NULL | ex. `v3` |
| `content` | TEXT | NOT NULL | Corps du prompt |
| `changelog` | TEXT | NULLABLE | Ce qui a changé vs la version précédente et pourquoi |
| `is_active` | BOOLEAN | NOT NULL, default false | Une seule version active par `component` |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.11 `articles`

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `run_id` | UUID | FK → `runs.id`, NOT NULL | |
| `topic_id` | UUID | FK → `editorial_topics.id`, NOT NULL | |
| `prompt_version_id` | UUID | FK → `prompt_versions.id`, NOT NULL | |
| `llm_provider_used` | `llm_provider` | NOT NULL | Fournisseur réellement utilisé pour ce run (peut différer du défaut) |
| `title` | TEXT | NOT NULL | |
| `body_markdown` | TEXT | NOT NULL | |
| `status` | `content_status` | NOT NULL, default `draft` | |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.12 `article_sources` (table de jointure)

Trace les signaux de veille effectivement utilisés pour un article donné.

| Champ | Type | Contraintes |
|---|---|---|
| `article_id` | UUID | FK → `articles.id`, NOT NULL |
| `monitoring_signal_id` | UUID | FK → `monitoring_signals.id`, NOT NULL |
| PRIMARY KEY(`article_id`, `monitoring_signal_id`) | | |

### 5.13 `social_posts`

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `article_id` | UUID | FK → `articles.id`, NOT NULL | |
| `platform` | `social_platform` | NOT NULL | |
| `prompt_version_id` | UUID | FK → `prompt_versions.id`, NOT NULL | |
| `content` | TEXT | NOT NULL | |
| `status` | `content_status` | NOT NULL, default `draft` | |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.14 `llm_calls`

Trace **chaque appel** au LLM (quel que soit le composant appelant), pour permettre
le suivi de consommation et de coût par utilisateur, par run, par composant et par
fournisseur. Un article ou un post social peut résulter de plusieurs appels (ex.
retry, itération suite à une revue rejetée) — chaque appel est journalisé
individuellement plutôt qu'agrégé, pour ne perdre aucune granularité d'analyse.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | |
| `run_id` | UUID | FK → `runs.id`, NULLABLE | Nullable pour couvrir des appels hors run (ex. test manuel) |
| `component` | TEXT | NOT NULL | `monitoring`, `article_generation`, `social_repurposing`, ... cf. table de correspondance #enums-centralises |
| `target_type` | TEXT | NULLABLE | `article` ou `social_post`, si applicable |
| `target_id` | UUID | NULLABLE | FK polymorphe vers `articles.id` ou `social_posts.id` |
| `provider` | `llm_provider` | NOT NULL | Fournisseur effectivement appelé |
| `model_name` | TEXT | NOT NULL | |
| `prompt_version_id` | UUID | FK → `prompt_versions.id`, NULLABLE | |
| `input_tokens` | INTEGER | NOT NULL | |
| `output_tokens` | INTEGER | NOT NULL | |
| `total_tokens` | INTEGER | NOT NULL | `input_tokens + output_tokens`, dénormalisé pour faciliter les agrégations |
| `cost_estimate` | NUMERIC(10,6) | NULLABLE | Coût estimé de l'appel, si le fournisseur expose une grille tarifaire exploitable |
| `currency` | TEXT | NOT NULL, default `USD` | |
| `called_at` | TIMESTAMPTZ | NOT NULL, default now() | |
| `status` | TEXT | NOT NULL, default `success` | `success`, `error` |
| `error_message` | TEXT | NULLABLE | |

**Note de conception** : `cost_estimate` est calculé côté application (interface
d'abstraction LLM, cf. `03-generation-article.md`) à partir d'une grille tarifaire
maintenue en configuration, pas récupéré depuis une API de facturation en temps réel
— tous les fournisseurs n'exposent pas ce niveau de détail. Ce point est donc une
**estimation**, à documenter comme telle dans les dashboards (`frontend-web`).

### 5.15 `reviews`

Trace chaque action de revue humaine, sur un article ou un post social.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NOT NULL | Utilisateur qui effectue la revue |
| `target_type` | TEXT | NOT NULL | `article` ou `social_post` |
| `target_id` | UUID | NOT NULL | FK polymorphe vers `articles.id` ou `social_posts.id` |
| `action` | TEXT | NOT NULL | `approved`, `rejected`, `edited` |
| `edited_content` | TEXT | NULLABLE | Contenu après édition humaine, si `action = edited` |
| `comment` | TEXT | NULLABLE | |
| `reviewed_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.16 `publications`

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `social_post_id` | UUID | FK → `social_posts.id`, NOT NULL | |
| `platform` | `social_platform` | NOT NULL | |
| `status` | `publication_status` | NOT NULL, default `pending` | |
| `external_post_id` | TEXT | NULLABLE | Identifiant du post côté LinkedIn/Twitter une fois publié |
| `published_at` | TIMESTAMPTZ | NULLABLE | |
| `error_message` | TEXT | NULLABLE | |

### 5.17 `metrics`

**Périmètre v1** : cette table ne couvre que les métriques d'engagement des
**posts sociaux publiés via API** (LinkedIn/Twitter), rattachées via
`publication_id`. Elle ne couvre **pas** les métriques de performance de
l'article lui-même (temps de lecture, taux de scroll, backlinks) : l'article
n'a pas de mécanisme de publication/diffusion intégré au système (pas de
plateforme de blog/CMS connue ni d'intégration Analytics), donc pas de source
technique pour collecter ces métriques automatiquement. Ce point est acté comme
hors scope v1 — voir `11-backend-api.md#evolution-future-hors-v1` (évolution future) et
`coherence-log.md` (entrée du 2026-07-31, "métriques article").

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `publication_id` | UUID | FK → `publications.id`, NOT NULL | |
| `collected_at` | TIMESTAMPTZ | NOT NULL, default now() | |
| `impressions` | INTEGER | NULLABLE | |
| `likes` | INTEGER | NULLABLE | |
| `comments` | INTEGER | NULLABLE | |
| `shares` | INTEGER | NULLABLE | |
| `clicks` | INTEGER | NULLABLE | |
| `engagement_rate` | NUMERIC | NULLABLE | Calculé à la collecte |

### 5.18 `corrections`

Journal de post-mortem : ce qui a été corrigé manuellement, rattaché aux
ingrédients de génération pour la boucle de feedback.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `review_id` | UUID | FK → `reviews.id`, NOT NULL | Revue à l'origine de la correction |
| `correction_type` | `correction_type` | NOT NULL | |
| `summary` | TEXT | NOT NULL | Résumé de la correction et de sa cause probable |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.19 `one_time_tokens`

Jetons à usage unique : lien de réinitialisation de mot de passe
(`13-auth-multi-tenant.md#reinitialisation-de-mot-de-passe`) et paramètre
`state` des flows OAuth (`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x`).

Ces deux mécanismes exigent un jeton « à usage unique », ce qu'un jeton signé
sans stockage ne peut pas garantir : il reste rejouable jusqu'à son expiration.
La consommation doit donc être **constatable en base**, d'où cette table.
Comme pour `auth_sessions`, seul le hash du jeton est stocké, jamais sa valeur.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `id` | UUID | PK | |
| `user_id` | UUID | FK → `users.id`, NULLABLE | Nullable : un `state` OAuth peut précéder la résolution de l'utilisateur, et une demande de réinitialisation pour un email inconnu ne doit pas trahir l'existence du compte |
| `purpose` | TEXT | NOT NULL | `password_reset`, `oauth_state` |
| `token_hash` | TEXT | NOT NULL, UNIQUE | Hash du jeton, jamais la valeur en clair |
| `metadata` | TEXT | NULLABLE | Contexte structuré (JSON), ex. la plateforme visée pour un `state` — jamais de secret en clair |
| `expires_at` | TIMESTAMPTZ | NOT NULL | |
| `used_at` | TIMESTAMPTZ | NULLABLE | Renseigné à la consommation — c'est ce champ qui rend le rejeu détectable |
| `created_at` | TIMESTAMPTZ | NOT NULL, default now() | |

### 5.20 `rate_limit_counters`

Compteurs à fenêtre glissante, support du rate limiting généralisé exigé par
`11-backend-api.md#principes` et du verrouillage progressif après échecs de
connexion (`13-auth-multi-tenant.md#securite-complementaire`).

Le backend s'exécute sur Serverless Containers, donc sur **plusieurs instances
simultanées** (`15-deploiement.md#composants-d-infrastructure-scaleway`) : un
compteur en mémoire de process ne protège rien, puisque la limite effective
serait multipliée par le nombre d'instances et remise à zéro à chaque
démarrage à froid. Le compteur est donc porté par PostgreSQL, en
`INSERT ... ON CONFLICT DO UPDATE` (atomique), plutôt que par une brique
d'infrastructure supplémentaire absente du tableau de `15-deploiement.md`.

| Champ | Type | Contraintes | Description |
|---|---|---|---|
| `key` | TEXT | PK (composite) | Sujet limité : `user:<id>`, `ip:<addr>`, `login:<email>` |
| `window_start` | TIMESTAMPTZ | PK (composite) | Début de la fenêtre courante |
| `count` | INTEGER | NOT NULL, default 0 | |

## 6. Schéma relationnel (vue simplifiée) {#schema-relationnel-vue-simplifiee}

```
users ──┬── auth_sessions
        ├── audit_log
        ├── user_llm_configs ── credential_references
        ├── credential_references
        ├── editorial_topics
        ├── runs ── monitoring_signals ── sources
        │       └── articles ──┬── article_sources ── monitoring_signals
        │                      ├── social_posts
        │                      └── (via topic_id) editorial_topics
        ├── llm_calls (→ run, → article ou social_post, → prompt_version)
        └── reviews (polymorphe → articles / social_posts)

articles / social_posts ── prompt_versions

reviews ── corrections

social_posts ── publications ── metrics
```

## 7. Index recommandés {#index-recommandes}

- `monitoring_signals(user_id, run_id)`
- `articles(user_id, status)`
- `social_posts(article_id, status)`
- `editorial_topics(user_id, status, weight)`
- `metrics(publication_id, collected_at)`
- `runs(user_id, status)`
- `llm_calls(user_id, called_at)`
- `llm_calls(run_id)`
- `audit_log(user_id, created_at)`
- `audit_log(event_type, created_at)`
- `one_time_tokens(token_hash)` — UNIQUE, seul chemin d'accès à un jeton
- `one_time_tokens(expires_at)` — purge périodique
- `rate_limit_counters(window_start)` — purge périodique

Un index **unique partiel** est également requis sur `prompt_versions` :
`UNIQUE (component) WHERE is_active`. C'est lui qui garantit la règle « un seul
prompt actif par composant » de
`03-generation-article.md#un-seul-prompt-actif-a-la-fois` au niveau du schéma —
une garantie applicative seule ne résisterait ni à une écriture concurrente ni
à un script de maintenance.

## 8. Migrations {#migrations}

Alembic dès la première migration. Chaque évolution de schéma (ajout de fournisseur
LLM, extension de la thématique à d'autres périmètres, etc.) passe par une migration
versionnée — pas d'altération manuelle du schéma en production.

## 9. Points de vigilance pour les composants consommateurs {#points-de-vigilance-pour-les-composants-consommateurs}

- `01-veille.md` doit utiliser exactement `sources` / `monitoring_signals` (pas
  "signaux" seul, pas "veille_items").
- `02-calendrier-editorial.md` doit utiliser `editorial_topics`, avec le statut
  restreint à `a_traiter` / `planifie` / `traite` (pas d'enum divergent).
- `03-generation-article.md` doit produire un objet correspondant exactement aux
  champs de `articles` (notamment `llm_provider_used`, `prompt_version_id`,
  `article_sources`), pour que le contrat avec `04-declinaison-sociale.md` (qui
  consomme `articles`) soit stable.
- `05-revue-humaine.md`, `06-publication-api.md` et `10-orchestration-jobs.md`
  doivent réutiliser `content_status`, `publication_status` et `run_status` tels
  que définis en section 4, sans redéfinir de statuts locaux.
- `08-post-mortem.md` doit s'appuyer sur `corrections` et `reviews`, pas créer de
  nouvelle table de journalisation parallèle.
- `03-generation-article.md` et `04-declinaison-sociale.md` doivent chacun
  journaliser **un enregistrement `llm_calls` par appel effectif au LLM** (y
  compris en cas de retry ou d'échec), pas un enregistrement agrégé par article.
  C'est cette granularité qui permet ensuite à `07-mesure-performance.md` et au
  dashboard (`12-frontend-web.md`) de calculer un coût par contenu, par semaine ou
  par utilisateur.
