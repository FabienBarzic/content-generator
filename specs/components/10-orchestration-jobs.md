# Composant 10 — Orchestration des jobs

## 1. Rôle {#role}

Séquencer l'exécution des composants 1 à 8 pour un utilisateur donné, dans le
cadre d'un run hebdomadaire, et faire vivre le cycle de vie de l'entité `runs`
(`09-stockage.md`, table `runs`) du début à la fin. Exécuté par **Scaleway Serverless
Jobs**, déclenché par cron.

## 2. Principes {#principes}

- **Un job = un run = un utilisateur.** Le job reçoit un `user_id` en
  paramètre et exécute la séquence pour cet utilisateur uniquement — pas de
  traitement batch multi-utilisateurs dans une seule exécution, pour isoler
  les échecs et permettre un parallélisme naturel (un job Scaleway par
  utilisateur, déclenchés par le même cron).
- **Le job est stateless** : toute son information de progression est
  persistée dans `runs.current_step` et `runs.status`
  (`09-stockage.md`, table `runs`) — si le job est interrompu et relancé, il doit
  pouvoir reprendre (ou à défaut recommencer proprement) à partir de l'état en
  base, pas d'un état en mémoire perdu.
- **Un seul run actif à la fois par utilisateur.** Avant de démarrer, le job
  vérifie qu'aucun `runs.status` de cet utilisateur n'est `pending`,
  `running` ou `waiting_review` — sinon il s'arrête immédiatement sans créer
  de nouveau run (protection déjà partiellement portée côté
  `11-backend-api.md` pour le déclenchement manuel, 409 si un run est déjà en
  cours — le job applique la même règle côté exécution, défense en
  profondeur cohérente avec le principe déjà appliqué dans
  `06-publication-api.md#defense-en-profondeur`).

## 3. Séquencement du run hebdomadaire {#sequencement-du-run-hebdomadaire}

| Étape | `current_step` | Composant | Se termine par |
|---|---|---|---|
| 1 | `monitoring` | `01-veille.md` | `monitoring_signals` créés |
| 2 | `editorial_calendar` | `02-calendrier-editorial.md` | `editorial_topics` sélectionné (`status = planifie`) |
| 3 | `article_generation` | `03-generation-article.md` | `articles.status = draft` |
| 4 | `social_repurposing` | `04-declinaison-sociale.md` | `social_posts.status = draft` (par plateforme) |
| 5 | `human_review` | `05-revue-humaine.md` | attente (`runs.status = waiting_review`), reprise sur action utilisateur |
| 6 | `publication` | `06-publication-api.md` | `publications.status = published` (ou `failed`) pour chaque post `approved` |

Cette table reprend exactement les valeurs de la table de correspondance
définie dans `09-stockage.md#enums-centralises` — aucune nouvelle valeur ne doit être
introduite ici.

`runs.status` transitions : `pending` → `running` (démarrage) → 
`waiting_review` (fin de l'étape 4, attente) → `running` (reprise après
action de revue) → `completed` (fin de l'étape 6, quel que soit le résultat
métier — cf. `05-revue-humaine.md#semantique-de-runs-status-completed` sur la sémantique de `completed`) ou
`failed` (erreur technique bloquante à n'importe quelle étape).

## 4. Reprise après revue humaine {#reprise-apres-revue-humaine}

L'étape 5 (`human_review`) n'est pas un traitement continu : le job s'arrête
après avoir mis `runs.status = waiting_review`. La reprise du run (passage à
l'étape 6) est déclenchée par un événement applicatif — quand
`11-backend-api.md` reçoit la dernière action de revue nécessaire (tous les
contenus liés au run sont `approved` ou `rejected`, plus aucun en
`in_review`/`draft` sans décision) — qui invoque à son tour un nouveau job
Scaleway Serverless Jobs pour exécuter l'étape 6, plutôt que de faire attendre
un job en cours d'exécution indéfiniment (les Serverless Jobs sont pensés pour
des exécutions bornées, pas pour un job qui reste ouvert en attente d'un
événement humain sur une durée indéterminée).

## 5. Gestion des erreurs par étape {#gestion-des-erreurs-par-etape}

- **Étapes 1 à 4 (génération)** : en cas d'échec (ex. credential LLM invalide,
  erreur du fournisseur de recherche), le job journalise `runs.error_message`,
  passe `runs.status = failed`, et s'arrête — pas de retry automatique
  cross-étape en v1 (l'utilisateur doit relancer manuellement via
  `/runs/trigger` une fois le problème corrigé, ex. credential reconnecté).
- **Étape 6 (publication)** : erreurs transitoires retentées automatiquement
  (cf. `06-publication-api.md#gestion-des-erreurs-et-retry`, jusqu'à 3 tentatives avec backoff) ; erreurs
  d'authentification jamais retentées automatiquement.
- Dans tous les cas, l'échec d'un post social sur une plateforme ne bloque pas
  la publication des autres posts du même run (traitement indépendant par
  `social_posts`/`publications`).

## 6. Déclenchement manuel {#declenchement-manuel}

`POST /runs/trigger` (`11-backend-api.md#runs-orchestration`) appelle l'API Scaleway
Serverless Jobs pour démarrer une exécution immédiate, avec le même job et les
mêmes paramètres que le cron hebdomadaire — pas de code dupliqué entre
déclenchement manuel et automatique.

## 7. Job de collecte de métriques (cycle séparé) {#job-de-collecte-de-metriques-cycle-separe}

La collecte de métriques (`07-mesure-performance.md`) est déclenchée par un
**cron distinct**, non rattaché au cycle hebdomadaire de génération (points de
collecte à J+1/J+7 après publication, cf. `07-mesure-performance.md#mecanique-de-collecte`). Ce
job agit sur des `publications` déjà existantes, indépendamment de tout run de
génération en cours — pas de conflit de concurrence avec la règle "un run
actif par utilisateur" du #principes, qui ne s'applique qu'aux runs de génération.

## 8. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `runs`, et l'ensemble des tables manipulées par les
  composants séquencés.
- **`01-veille.md`** à **`06-publication-api.md`** : exécutés dans l'ordre du
  #sequencement-du-run-hebdomadaire.
- **`07-mesure-performance.md`** : cycle de cron séparé (#job-de-collecte-de-metriques-cycle-separe).
- **`11-backend-api.md`** : point de déclenchement manuel (#declenchement-manuel) et point de
  reprise après revue humaine (#reprise-apres-revue-humaine).
- **`15-deploiement.md`** : configuration du cron Scaleway Serverless Jobs
  (fréquence, région, ressources allouées).

## 9. Évolution future (hors v1) {#evolution-future-hors-v1}

- Retry automatique cross-étape configurable (ex. relancer automatiquement
  l'étape `article_generation` en cas d'échec transitoire du fournisseur LLM,
  pas seulement à l'étape publication).
- Alerting proactif (notification à l'équipe produit, pas seulement à
  l'utilisateur) en cas de taux d'échec anormal sur plusieurs utilisateurs.
- Parallélisation explicite des étapes indépendantes (ex. génération des posts
  LinkedIn et Twitter en parallèle plutôt que séquentielle) si la latence du
  run devient un problème.
