# Composant 11 — Backend API

## 1. Rôle {#role}

Exposer, via FastAPI, l'ensemble des endpoints consommés par `12-frontend-web.md`.
Le backend porte la logique métier de lecture/écriture sur `09-stockage.md`, mais
**ne réalise jamais lui-même d'appel LLM ni de publication sur les réseaux
sociaux** — ces actions relèvent de `10-orchestration-jobs.md`, déclenché par
cron (et, en v1, optionnellement par un déclenchement manuel exposé ici). Le
backend est le point d'entrée unique et le point d'application systématique de
l'isolation multi-tenant définie dans `13-auth-multi-tenant.md`.

## 2. Principes {#principes}

- **Toute route (hors inscription/connexion) est protégée** par la dépendance
  d'authentification `get_current_user` (cf. `13-auth-multi-tenant.md#isolation-multi-tenant`) :
  chaque endpoint reçoit l'utilisateur courant injecté par FastAPI, jamais un
  `user_id` fourni par le client.
- **Filtrage systématique par `user_id`** sur toute requête vers `stockage`, sans
  exception, y compris pour des routes de diagnostic.
- **Validation stricte des entrées/sorties via Pydantic**, avec des schémas
  distincts des modèles SQLAlchemy (pas d'exposition directe du modèle ORM en
  réponse d'API).
- **Le backend est un lecteur/écrivain d'état, pas un exécuteur de logique
  d'IA.** Toute action qui implique un appel LLM ou une publication externe
  passe par la table `runs` (création d'un run, changement de statut suivi par
  `orchestration-jobs`), jamais par un appel direct depuis un endpoint.
- **Format d'erreur homogène** : toute erreur HTTP renvoie un corps
  `{ "error_code": str, "message": str }`, avec des codes HTTP cohérents
  (400 validation, 401 non authentifié, 403 accès refusé, 404 non trouvé, 409
  conflit d'état — ex. tentative de publication d'un contenu non `approved`,
  429 quota dépassé).
- **Rate limiting général** par utilisateur authentifié sur l'ensemble des
  endpoints (pas seulement `/auth/*`, cf. `13-auth-multi-tenant.md#securite-complementaire`) —
  cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse).
- **Journal d'audit** : les événements sensibles (création/révocation de
  credential, échec d'authentification, etc.) sont écrits dans `audit_log`
  (`09-stockage.md`, table `audit_log`) — cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse).
- **Le schéma OpenAPI généré par FastAPI est le contrat de référence**
  consommé par le frontend pour générer ses types TypeScript (jamais retapés
  manuellement) — cf. `17-pratiques-ingenierie.md#dry`.

## 3. Organisation des endpoints par domaine {#organisation-des-endpoints-par-domaine}

### 3.1 Auth (mécanisme défini dans `13-auth-multi-tenant.md`, exposé ici) {#auth-mecanisme-defini-dans-13-auth-multi}

| Méthode | Route | Description | Protégée |
|---|---|---|---|
| POST | `/auth/register` | Création de compte (email, mot de passe) | Non |
| POST | `/auth/login` | Connexion, émission access + refresh token | Non |
| POST | `/auth/refresh` | Renouvellement d'access token | Non (refresh token requis) |
| POST | `/auth/logout` | Révocation de la session courante | Oui |
| POST | `/auth/password-reset/request` | Demande de réinitialisation | Non |
| POST | `/auth/password-reset/confirm` | Confirmation avec nouveau mot de passe | Non |

### 3.2 Onboarding / profil utilisateur {#onboarding-profil-utilisateur}

| Méthode | Route | Description |
|---|---|---|
| GET | `/me` | Profil utilisateur courant (thématique, fournisseur LLM par défaut, statut d'onboarding) |
| PATCH | `/me/theme` | Définir/modifier `theme_label` (v1 : `theme_scope` reste fixé à `tech_numerique`, non modifiable par ce endpoint) |
| PATCH | `/me/default-llm-provider` | Définir le fournisseur LLM par défaut (référence un `user_llm_configs` existant) |

### 3.3 Credentials (délègue la logique à `14-configuration-secrets.md`) {#credentials-delegue-la-logique-a-14-configuration}

| Méthode | Route | Description |
|---|---|---|
| GET | `/credentials` | Liste des credentials de l'utilisateur (purpose, status — jamais la valeur) |
| POST | `/credentials/llm` | Ajout/mise à jour d'une clé API LLM (déclenche l'appel de validation décrit en `14-configuration-secrets.md#cles-api-llm-anthropic-openai-deepseek-mistral`) |
| POST | `/credentials/oauth/{platform}/start` | Initie le flow OAuth (LinkedIn/Twitter), renvoie l'URL de redirection |
| GET | `/credentials/oauth/{platform}/callback` | Callback OAuth, échange le code contre les tokens |
| DELETE | `/credentials/{credential_id}` | Révocation (`status = revoked`) |

### 3.4 Calendrier éditorial {#calendrier-editorial}

| Méthode | Route | Description |
|---|---|---|
| GET | `/editorial-topics` | Liste des sujets (`a_traiter`, `planifie`, `traite`), filtrable par statut |
| POST | `/editorial-topics` | Création manuelle d'un sujet (angle proposé par l'utilisateur) |
| PATCH | `/editorial-topics/{id}` | Modifier l'angle, le poids (`weight`), ou le statut |
| DELETE | `/editorial-topics/{id}` | Suppression (uniquement si `status = a_traiter`) |

### 3.5 Runs (orchestration) {#runs-orchestration}

| Méthode | Route | Description |
|---|---|---|
| GET | `/runs` | Historique des runs de l'utilisateur (pagination) |
| GET | `/runs/{id}` | Détail d'un run : `status`, `current_step`, horodatages, erreur éventuelle |
| POST | `/runs/trigger` | **v1 optionnel** — déclenchement manuel d'un run hors cron (utile pour test/démo), appelle l'API Scaleway Serverless Jobs pour lancer une exécution immédiate. **Quota** : limité par utilisateur et par période (cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse)), 429 si dépassé |

**Valeur du quota** : 3 déclenchements manuels par période de 7 jours
glissants, paramétrable en configuration. Ce chiffre n'était pas fixé par les
specs ; il a été arrêté à l'implémentation pour laisser de quoi tester et
rattraper un run raté sans ouvrir un abus de coût, le cycle nominal restant
hebdomadaire.

### 3.6 Articles {#articles}

| Méthode | Route | Description |
|---|---|---|
| GET | `/articles` | Liste des articles de l'utilisateur, filtrable par `status` |
| GET | `/articles/{id}` | Détail d'un article : contenu, sources (`article_sources` → `monitoring_signals`), version de prompt, fournisseur LLM utilisé |
| PATCH | `/articles/{id}` | Édition manuelle du contenu (utilisée par `05-revue-humaine.md` pour l'action `edited`) |

### 3.7 Posts sociaux {#posts-sociaux}

| Méthode | Route | Description |
|---|---|---|
| GET | `/articles/{article_id}/social-posts` | Posts LinkedIn/Twitter générés pour cet article |
| GET | `/social-posts/{id}` | Détail d'un post |
| PATCH | `/social-posts/{id}` | Édition manuelle du contenu |

### 3.8 Revue humaine (gate — détail du comportement dans `05-revue-humaine.md`) {#revue-humaine-gate-detail-du-comportement-dans}

| Méthode | Route | Description |
|---|---|---|
| POST | `/articles/{id}/review` | Action de revue (`approved` / `rejected` / `edited`), crée un enregistrement `reviews` et met à jour `articles.status`. Si `action` est `rejected` ou `edited`, accepte optionnellement `correction_type` et `summary` : si fournis, un enregistrement `corrections` est créé automatiquement, rattaché à la `review` (cf. `08-post-mortem.md`) |
| POST | `/social-posts/{id}/review` | Idem pour un post social |

### 3.9 Publication {#publication}

| Méthode | Route | Description |
|---|---|---|
| GET | `/social-posts/{id}/publication` | Statut de publication (`pending`/`published`/`failed`) |
| POST | `/social-posts/{id}/publish` | Déclenche la publication — **uniquement si `content_status = approved`** (409 sinon), délègue l'appel réel à `06-publication-api.md` via le mécanisme d'orchestration |

### 3.10 Mesure de performance et coûts {#mesure-de-performance-et-couts}

| Méthode | Route | Description |
|---|---|---|
| GET | `/metrics/summary` | Agrégats d'engagement sur une période (filtrable par date, plateforme) |
| GET | `/social-posts/{id}/metrics` | Historique des métriques d'un post donné |

**Absence volontaire d'un endpoint `/articles/{id}/metrics`** : en v1, aucune
métrique de performance n'est collectée pour l'article lui-même (temps de
lecture, taux de scroll, backlinks) — seuls les posts sociaux publiés via API
ont un mécanisme de mesure. Voir #evolution-future-hors-v1 (évolution future) et
`09-stockage.md`, table `metrics`.
| GET | `/llm-usage/summary` | Agrégats de consommation/coût LLM (`llm_calls`) par période, par composant, par fournisseur |

### 3.11 Post-mortem {#post-mortem}

| Méthode | Route | Description |
|---|---|---|
| GET | `/corrections` | Liste des corrections journalisées, filtrable par `correction_type` |

## 4. Application de la dépendance d'authentification {#application-de-la-dependance-d-authentification}

Chaque endpoint listé ci-dessus (hors #auth-mecanisme-defini-dans-13-auth-multi non protégée) déclare
`current_user: User = Depends(get_current_user)` et toute requête SQLAlchemy sous-
jacente filtre explicitement sur `current_user.id`. Cette règle est non
négociable et s'applique même aux endpoints en lecture seule (ex. `/metrics/summary`).

Pour les routes qui manipulent une ressource par identifiant (`/articles/{id}`,
`/social-posts/{id}`, etc.), le backend doit vérifier que la ressource appartient
bien à `current_user` avant de la renvoyer ou de la modifier — retourner `404`
(et non `403`) si la ressource existe mais appartient à un autre utilisateur, pour
ne pas confirmer son existence à un tiers.

## 5. Gestion des erreurs et conflits d'état {#gestion-des-erreurs-et-conflits-d-etat}

Exemples de conflits d'état à couvrir explicitement (409) :
- Publier un post dont le `content_status` n'est pas `approved`.
- Déclencher un run manuel alors qu'un run est déjà `running` pour cet
  utilisateur.
- Modifier un `editorial_topic` dont le statut est `traite`.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`13-auth-multi-tenant.md`** : fournit le mécanisme `get_current_user` et la
  logique de session sous-jacente aux routes `/auth/*`.
- **`14-configuration-secrets.md`** : logique métier derrière `/credentials/*`.
- **`09-stockage.md`** : toutes les tables, via SQLAlchemy.
- **`10-orchestration-jobs.md`** : déclenché par `/runs/trigger` et par le cron
  Scaleway Serverless Jobs (hors backend) ; le backend lit le résultat des runs
  mais ne les exécute pas.
- **`05-revue-humaine.md`** : logique métier derrière `/articles/{id}/review` et
  `/social-posts/{id}/review`.
- **`06-publication-api.md`** : logique métier derrière
  `/social-posts/{id}/publish` (le backend valide l'état et enqueue l'action,
  l'appel réel à l'API LinkedIn/Twitter est réalisé par le composant
  d'orchestration, pas par le endpoint lui-même, pour ne pas bloquer une requête
  HTTP sur un appel externe potentiellement long).
- **`12-frontend-web.md`** : consommateur de l'ensemble de ces endpoints.

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Métriques de performance de l'article lui-même (temps de lecture, taux de
  scroll, backlinks/partages) — nécessite au préalable de définir où et comment
  l'article est diffusé (blog propre, CMS, plateforme tierce) et d'intégrer une
  source de données adaptée (ex. Google Analytics, API de la plateforme
  d'hébergement). Sans cette intégration, aucune collecte automatique n'est
  possible ; une saisie manuelle par l'utilisateur serait une alternative
  minimale à considérer en premier, avant une intégration complète.
- Pagination avancée / filtrage combiné sur plusieurs critères.
- Webhooks sortants (notifier un système tiers à chaque publication).
- Endpoints d'administration (rôle `admin`, cf. `13-auth-multi-tenant.md#evolution-future-hors-v1`).
