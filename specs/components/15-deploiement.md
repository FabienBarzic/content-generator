# Composant 15 — Déploiement

## 1. Rôle {#role}

Décrire l'infrastructure Scaleway et le pipeline de mise en production de
l'ensemble du système.

## 2. Composants d'infrastructure Scaleway {#composants-d-infrastructure-scaleway}

| Brique | Service Scaleway | Usage |
|---|---|---|
| Backend (`11-backend-api.md`) | Serverless Containers | API FastAPI, toujours joignable pour le frontend |
| Frontend (`12-frontend-web.md`) | Serverless Containers (build Next.js) | Servi séparément du backend ou via le même container, à trancher à l'implémentation |
| Orchestration hebdomadaire (`10-orchestration-jobs.md`) | Serverless Jobs, déclenché par cron | Exécution du pipeline de génération par utilisateur |
| Collecte de métriques (`07-mesure-performance.md`) | Serverless Jobs, déclenché par cron (cycle séparé) | Collecte différée de l'engagement |
| Base de données | Managed Database for PostgreSQL | Schéma multi-tenant unique (`09-stockage.md`) |
| Secrets applicatifs (par utilisateur) | Secret Manager | Credentials LLM/OAuth (`14-configuration-secrets.md`) |
| Secret d'infrastructure (recherche web) | Secret Manager | Clé de l'API de recherche web tierce (`01-veille.md#integration-technique-de-recherche`) — provisionnée ici, hors du modèle `credential_references` par utilisateur |
| Images Docker | Container Registry | Backend, frontend, job d'orchestration, job de mesure |

## 3. Mécanisme du cron d'orchestration (dispatcher) {#mecanisme-du-cron-d-orchestration-dispatcher}

Un Serverless Job Scaleway ne s'exécute nativement que comme une seule
invocation par déclenchement cron — or `10-orchestration-jobs.md#principes` précise
qu'un run est exécuté **par utilisateur**. Mécanisme retenu :

1. Un job **dispatcher**, léger, déclenché par le cron hebdomadaire principal.
2. Il interroge `users` pour la liste des comptes actifs et éligibles (compte
   avec onboarding complet, cf. `13-auth-multi-tenant.md#inscription-onboarding`).
3. Pour chaque utilisateur éligible, il déclenche une exécution distincte du
   job d'orchestration (`10-orchestration-jobs.md`) via l'API Scaleway
   Serverless Jobs, paramétrée par `user_id` — le même mécanisme que celui
   utilisé par `/runs/trigger` pour un déclenchement manuel
   (`10-orchestration-jobs.md#declenchement-manuel`), pour ne pas dupliquer de logique entre
   déclenchement automatique et manuel.

## 4. CI/CD {#ci-cd}

- Pipeline déclenché sur fusion vers la branche principale — jamais de commit
  direct sur celle-ci, cf.
  `17-pratiques-ingenierie.md#jamais-de-commit-direct-sur-la-branche-principale` :
  build des images Docker (backend, frontend, job d'orchestration, job de
  mesure), push vers Container Registry, déploiement des Serverless
  Containers/Jobs via CLI ou Terraform Scaleway.
- **Gates de qualité avant merge, aucune optionnelle** : lint et formatage
  (ruff/black backend, eslint/prettier frontend), vérification de type
  (mypy strict, TypeScript strict), tests unitaires et d'intégration (sur
  base de données éphémère, migrations Alembic incluses dans la
  vérification). Les tests end-to-end Playwright
  (`17-pratiques-ingenierie.md#tests-end-to-end-playwright`) tournent au
  minimum régulièrement si leur durée ne permet pas de les inclure à chaque
  commit — cf. `17-pratiques-ingenierie.md#qualite-continue-ci` pour le
  principe complet.
- Migrations Alembic exécutées comme étape du déploiement, avant la bascule
  du trafic vers la nouvelle version du backend (cf. `09-stockage.md#migrations`,
  `03-generation-article.md#creation-de-la-premiere-version-v1` et
  `03-generation-article.md#creation-d-une-nouvelle-version` pour les
  migrations de seed de prompts).

## 5. Configuration et variables d'environnement {#configuration-et-variables-d-environnement}

- Chaîne de connexion PostgreSQL, identifiants Secret Manager, et paramètres
  de cron sont injectés par variable d'environnement au niveau du namespace
  Serverless Containers/Jobs — jamais en dur dans les images.
- v1 : un seul environnement de production. Un environnement de
  pré-production (staging) est noté comme évolution future (#evolution-future-hors-v1).

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **Tous les composants applicatifs** : hébergés selon le tableau du #composants-d-infrastructure-scaleway.
- **`14-configuration-secrets.md`** : provisionnement de l'accès IAM du
  backend à Secret Manager.
- **`01-veille.md`** : provisionnement du secret d'infrastructure de
  recherche web (#composants-d-infrastructure-scaleway).
- **`10-orchestration-jobs.md`** : mécanisme de dispatch décrit au #mecanisme-du-cron-d-orchestration-dispatcher.

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Environnement de pré-production (staging) avant mise en production.
- Autoscaling ajusté finement (seuils de montée en charge des Serverless
  Containers).
- Alerting opérationnel (au-delà du logging Cockpit Scaleway par défaut).
