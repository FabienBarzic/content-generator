# Index — Système de génération de contenu marketing IA

## 1. Objectif du système {#objectif-du-systeme}

Générer, chaque semaine et pour chaque utilisateur, un article de fond sur **la
thématique que cet utilisateur a définie**, accompagné de ses déclinaisons LinkedIn
et Twitter/X, avec :

- une veille automatisée pour nourrir le choix du sujet,
- une génération assistée par un LLM (article puis déclinaisons), via une interface
  multi-fournisseur — Anthropic par défaut en v1,
- un point de contrôle humain obligatoire avant toute publication,
- une publication automatisée via API après validation,
- une collecte automatique des métriques d'engagement,
- une boucle de post-mortem qui alimente l'amélioration continue des prompts.

Le système est multi-tenant dès l'origine : plusieurs utilisateurs indépendants
partagent la même infrastructure, chacun avec sa propre thématique, ses propres
sujets, credentials, runs et métriques.

### Thématique utilisateur

Chaque utilisateur configure sa thématique lors de l'onboarding (ex. « l'IA et son
adoption en entreprise »). Cette thématique pilote le composant `veille` (sources et
requêtes de recherche) et le composant `calendrier-editorial` (angles proposés).

**Périmètre v1** : pour simplifier la sélection des sources de veille, les thématiques
sont restreintes aux **sujets technologiques** — développement applicatif, numérique,
IA, outils et pratiques du secteur tech. Cette restriction est portée par le composant
`veille` (catalogue de sources pré-qualifiées sur ce périmètre) et par
`configuration-secrets`/`backend-api` (validation de la thématique saisie à l'onboarding).

**Évolution future (hors v1)** : extension à d'autres contextes thématiques
(marketing, RH, finance, secteurs non-tech...), qui nécessitera d'élargir le
catalogue de sources de veille et probablement d'introduire une notion de
« profil de veille » réutilisable par thématique. Ce point est noté comme
évolution future dans `components/01-veille.md`.

## 2. Principes directeurs {#principes-directeurs}

- **Un humain reste toujours le dernier filtre avant publication** (composant `revue-humaine`).
  Aucune publication n'est déclenchée automatiquement sans validation explicite.
- **Chaque génération est traçable** : sources utilisées, version de prompt, angle choisi
  sont enregistrés pour permettre le post-mortem et l'amélioration continue.
- **Le schéma de données est pensé multi-tenant dès le départ** (`user_id` sur toutes
  les tables pertinentes), pour éviter une réécriture lors de la montée en charge.
- **Claude Code est l'outil de développement, pas le runtime de production.**
  L'orchestration en production repose sur un appel LLM effectué depuis le backend
  applicatif, exécutée par Scaleway Serverless Jobs.
- **Le fournisseur de modèle LLM est paramétrable, par utilisateur.** Le système
  démarre avec l'API Anthropic comme fournisseur par défaut, mais l'architecture doit
  permettre d'ajouter d'autres fournisseurs (OpenAI/ChatGPT, DeepSeek, Mistral...) sans
  réécrire les composants de génération. Ce point est encore à un stade de principe
  (v1 peut se limiter à Anthropic en dur), mais il conditionne la conception de
  `generation-article`, `declinaison-sociale` et `configuration-secrets` : l'appel au
  modèle doit passer par une interface d'abstraction dès le départ, même si un seul
  fournisseur est branché initialement.

## 3. Vue d'ensemble du flux (run hebdomadaire, par utilisateur) {#vue-d-ensemble-du-flux-run-hebdomadaire-par-utilisateur}

```
[Scaleway Serverless Jobs — cron hebdomadaire]
        │
        ▼
1. veille ──────────────► recherche web + catalogage des signaux
        │
        ▼
2. calendrier-editorial ─► sélection du sujet/angle de la semaine
        │
        ▼
3. generation-article ───► appel LLM (fournisseur configuré), rédaction sourcée
        │
        ▼
4. declinaison-sociale ──► génération LinkedIn + Twitter depuis l'article
        │
        ▼
5. revue-humaine ────────► GATE : notification utilisateur, validation/édition
        │
        ├── rejeté / à corriger ──► retour à l'étape 3 ou 4
        │
        ▼ (validé)
6. publication-api ──────► publication LinkedIn/Twitter via API
        │
        ▼
7. mesure-performance ───► collecte différée des métriques d'engagement
        │
        ▼
8. post-mortem ──────────► journal des corrections, diff, feedback vers les prompts
```

Composants transverses (utilisés à chaque étape, non séquentiels) :
`stockage`, `backend-api`, `frontend-web`, `auth-multi-tenant`,
`configuration-secrets`, `orchestration-jobs`, `deploiement`,
`securite-transverse`, `pratiques-ingenierie`.

## 4. Stack technique cible {#stack-technique-cible}

| Brique | Choix |
|---|---|
| Backend | Python / FastAPI |
| ORM / migrations | SQLAlchemy + Alembic |
| Validation de données | Pydantic |
| Frontend | Next.js (React) |
| Base de données | PostgreSQL managé (Scaleway) |
| Orchestration des runs | Scaleway Serverless Jobs (cron) |
| Exécution backend/frontend | Scaleway Serverless Containers |
| Secrets | Scaleway Secret Manager |
| Registre d'images | Scaleway Container Registry |
| LLM | Interface d'abstraction multi-fournisseur ; API Anthropic (SDK Python) comme fournisseur par défaut en v1, avec recherche web |

## 5. Liste des composants {#liste-des-composants}

| # | Composant | Fichier | Rôle en une phrase |
|---|---|---|---|
| 1 | Veille | [`components/01-veille.md`](components/01-veille.md) | Collecter les signaux (actualité, terrain, base interne) qui nourrissent le choix du sujet hebdomadaire |
| 2 | Calendrier éditorial | [`components/02-calendrier-editorial.md`](components/02-calendrier-editorial.md) | Planifier et pondérer les angles éditoriaux, décider du sujet de la semaine |
| 3 | Génération d'article | [`components/03-generation-article.md`](components/03-generation-article.md) | Rédiger l'article via une interface LLM abstraite (multi-fournisseur, Anthropic par défaut) à partir d'un prompt versionné et des sources de veille |
| 4 | Déclinaison sociale | [`components/04-declinaison-sociale.md`](components/04-declinaison-sociale.md) | Générer les posts LinkedIn et Twitter/X à partir de l'article validé |
| 5 | Revue humaine | [`components/05-revue-humaine.md`](components/05-revue-humaine.md) | Gate de validation obligatoire avant toute publication |
| 6 | Publication API | [`components/06-publication-api.md`](components/06-publication-api.md) | Publier sur LinkedIn/Twitter via API après validation humaine |
| 7 | Mesure de performance | [`components/07-mesure-performance.md`](components/07-mesure-performance.md) | Collecter automatiquement les métriques d'engagement et les rattacher aux ingrédients de génération |
| 8 | Post-mortem | [`components/08-post-mortem.md`](components/08-post-mortem.md) | Journaliser les corrections humaines et nourrir la boucle d'amélioration continue des prompts |
| 9 | Stockage | [`components/09-stockage.md`](components/09-stockage.md) | Schéma PostgreSQL multi-tenant complet |
| 10 | Orchestration des jobs | [`components/10-orchestration-jobs.md`](components/10-orchestration-jobs.md) | Séquencer les étapes 1 à 8 via Scaleway Serverless Jobs, gérer les erreurs et reprises |
| 11 | Backend API | [`components/11-backend-api.md`](components/11-backend-api.md) | Endpoints FastAPI exposés au frontend, logique métier |
| 12 | Frontend web | [`components/12-frontend-web.md`](components/12-frontend-web.md) | Interface Next.js : calendrier, revue humaine, dashboard |
| 13 | Auth multi-tenant | [`components/13-auth-multi-tenant.md`](components/13-auth-multi-tenant.md) | Comptes, sessions, isolation des données par utilisateur |
| 14 | Configuration & secrets | [`components/14-configuration-secrets.md`](components/14-configuration-secrets.md) | Gestion des credentials (fournisseur(s) LLM, LinkedIn, Twitter) par utilisateur via Secret Manager |
| 15 | Déploiement | [`components/15-deploiement.md`](components/15-deploiement.md) | Container Registry, Serverless Containers/Jobs, CI/CD |
| 16 | Sécurité transverse | [`components/16-securite-transverse.md`](components/16-securite-transverse.md) | Injection de prompt, abus/fraude LLM, intégrité OAuth, RGPD, audit — principes transverses à tous les composants |
| 17 | Pratiques d'ingénierie | [`components/17-pratiques-ingenierie.md`](components/17-pratiques-ingenierie.md) | DRY, stratégie de tests (TDD nuancé, E2E Playwright), architecture frontend (CSS centralisé, composants, wrapping) |

## 6. Ordre de lecture / d'implémentation recommandé {#ordre-de-lecture-d-implementation-recommande}

1. `stockage` (schéma de données — conditionne tout le reste)
2. `auth-multi-tenant` + `configuration-secrets` (fondations transverses)
3. `backend-api` (squelette d'endpoints)
4. `veille` → `calendrier-editorial` → `generation-article` → `declinaison-sociale` (chaîne de génération)
5. `revue-humaine` → `publication-api` (gate + publication)
6. `mesure-performance` → `post-mortem` (boucle de feedback)
7. `orchestration-jobs` (assemblage de la chaîne complète)
8. `frontend-web` (interface)
9. `deploiement` (mise en production)
10. `securite-transverse` (à relire en regard de chacun des composants
    ci-dessus — les mitigations qu'il décrit modifient plusieurs fichiers déjà
    listés, cf. `coherence-log.md` pour le détail des patches appliqués)
11. `pratiques-ingenierie` (idem — synthèse dont plusieurs points sont
    incarnés dans `03-generation-article.md`, `11-backend-api.md`,
    `12-frontend-web.md`, `15-deploiement.md`, `16-securite-transverse.md`)

## 7. Statut des fichiers {#statut-des-fichiers}

Les 15 fichiers composants sont rédigés et cohérents entre eux (relecture
croisée systématique documentée dans `coherence-log.md`). Avant de transmettre
ce corpus à Claude Code pour implémentation, une dernière relecture globale par
l'utilisateur est recommandée, notamment sur :
- les points ouverts encore mentionnés comme "évolution future" dans chaque
  fichier, pour confirmer qu'ils sont bien hors scope v1 ;
- le secret d'infrastructure de recherche web (`01-veille.md#integration-technique-de-recherche`,
  `15-deploiement.md#composants-d-infrastructure-scaleway`), qui sort du modèle multi-tenant standard et mérite
  une attention particulière à l'implémentation ;
- le mécanisme de dispatch du cron d'orchestration (`15-deploiement.md#mecanisme-du-cron-d-orchestration-dispatcher`),
  qui n'était pas explicite avant la rédaction de ce fichier.

Voir `meta.md` pour les règles et apprentissages méthodologiques capitalisés
au fil de cette rédaction, réutilisables pour un futur projet.
