# Composant 3 — Génération d'article

## 1. Rôle {#role}

Rédiger l'article hebdomadaire à partir de l'angle sélectionné
(`02-calendrier-editorial.md`) et des signaux de veille collectés
(`01-veille.md`), via un appel à un LLM, en utilisant le prompt actif de ce
composant (`prompt_versions`, `component = article_generation` — cf.
`09-stockage.md#enums-centralises` pour la table de correspondance fichier/valeur technique).

## 2. Principes {#principes}

- **La recherche web n'est pas à la charge de ce composant.** Elle a déjà été
  effectuée par `01-veille.md` via une intégration de recherche dédiée
  (cf. `01-veille.md#integration-technique-de-recherche`). Ce choix simplifie le contrat de l'interface
  d'abstraction LLM : elle n'a pas besoin de garantir une capacité de recherche
  web homogène entre fournisseurs — elle reçoit un contexte déjà constitué
  (angle + signaux de veille) et produit du texte, ce qui est une capacité
  commune à tous les fournisseurs LLM considérés (Anthropic, OpenAI, DeepSeek,
  Mistral).
- **Sourcing obligatoire** : l'article doit citer explicitement les
  `monitoring_signals` mobilisés (traçés via `article_sources`,
  `09-stockage.md`, table `article_sources`) — le prompt impose au modèle de s'appuyer sur les
  signaux fournis plutôt que d'inventer des faits ou statistiques.
- **Un appel = un enregistrement `llm_calls`** (cf. `09-stockage.md`, table `llm_calls`,
  point de vigilance déjà noté dans ce fichier) : tokens, coût estimé,
  fournisseur, modèle, prompt utilisé, journalisés systématiquement, y compris
  en cas d'échec.
- **Respect strict des règles de copyright** : paraphrase des sources, jamais de
  citation longue, jamais de reproduction de paragraphes entiers d'un article
  source — contrainte à intégrer explicitement dans le contenu du prompt actif.
- **Sécurité — injection de prompt** : le contenu de `monitoring_signals`
  (donnée externe non fiable) est transmis au modèle strictement délimité,
  jamais interprété comme une instruction. Mitigation détaillée et obligatoire
  — voir la synthèse sécurité `16-securite-transverse.md#synthese-des-risques-et-mitigations`.
- **Sécurité — isolation stricte du contexte** : le contexte assemblé pour un
  run (signaux, angle, historique) ne doit contenir que des données du
  `user_id` de ce run, sans exception. Détail dans
  voir la synthèse sécurité `16-securite-transverse.md#synthese-des-risques-et-mitigations`.

## 3. Contrat de sortie {#contrat-de-sortie}

Un run de génération réussi produit un enregistrement `articles`
(`09-stockage.md`, table `articles`) avec :
- `title`, `body_markdown`
- `topic_id` (l'angle sélectionné)
- `prompt_version_id` (version de prompt utilisée)
- `llm_provider_used` (fournisseur effectivement appelé — peut différer du
  `default_llm_provider` de l'utilisateur si un fallback a été nécessaire, voir
  #gestion-multi-fournisseur)
- `status = draft`
- des enregistrements `article_sources` reliant l'article aux `monitoring_signals`
  effectivement cités

Ce contrat est celui que `04-declinaison-sociale.md` doit pouvoir consommer sans
transformation supplémentaire (même structure `articles`).

## 4. Interface d'abstraction LLM {#interface-d-abstraction-llm}

Interface commune, implémentée une fois par fournisseur (Anthropic, OpenAI,
DeepSeek, Mistral), avec le contrat minimal suivant :

**Entrée** : liste de messages (system + user), paramètres de génération
(température, longueur max).

**Sortie** : `{ content: str, input_tokens: int, output_tokens: int,
model_name: str, provider: llm_provider }`.

- Chaque implémentation par fournisseur traduit ce contrat commun vers l'API
  spécifique du fournisseur (format de messages, nom des paramètres).
- **Cette interface doit être conçue pour être mockable dans les tests**
  (aucun appel réel à un fournisseur LLM dans les tests unitaires ou
  d'intégration) — cf. `17-pratiques-ingenierie.md#interface-llm-mockable`.
- Le module résout le credential à utiliser via
  `14-configuration-secrets.md` (résolution `user_llm_configs` →
  `credential_reference_id` → valeur en Secret Manager), jamais de clé en dur.
- En cas d'échec d'appel (erreur fournisseur, credential invalide) : le module
  journalise un `llm_calls` avec `status = error`, et remonte l'erreur à
  `10-orchestration-jobs.md` qui décide de la suite (retry, passage en
  `run_status = failed`).

## 5. Cycle de vie des versions de prompt {#cycle-de-vie-des-versions-de-prompt}

`prompt_versions` est une ressource **partagée entre tous les utilisateurs**
(pas de prompt par tenant en v1) et **gérée par l'équipe produit**, pas par les
utilisateurs finaux — il n'existe pas de rôle `admin` exposé via
`13-auth-multi-tenant.md` en v1, donc ce cycle de vie ne passe **pas** par un
endpoint HTTP protégé par l'authentification utilisateur standard.

### 5.1 Source de vérité : fichiers versionnés dans le dépôt de code {#source-de-verite-fichiers-versionnes-dans-le}

Chaque version de prompt est un fichier dans le dépôt (ex.
`prompts/article_generation/v1.md`, `prompts/article_generation/v2.md`), avec
un changelog associé. Git fait office d'historique de rédaction — la table
`prompt_versions` (`content`, `changelog`) est une **copie synchronisée** de ce
fichier au moment du déploiement, pas la source de vérité elle-même.

### 5.2 Création de la première version (v1) {#creation-de-la-premiere-version-v1}

Réalisée par une migration Alembic de seed, exécutée au premier déploiement :
insertion directe d'un enregistrement `prompt_versions` par composant
(`article_generation`, `social_repurposing`) avec `version_label = v1`,
`is_active = true`.

### 5.3 Création d'une nouvelle version {#creation-d-une-nouvelle-version}

1. L'équipe identifie un besoin d'évolution, typiquement en s'appuyant sur le
   journal de `08-post-mortem.md` (motif récurrent de corrections).
2. Un nouveau fichier prompt est écrit dans le dépôt (`vN+1`), avec un
   changelog explicite du changement et de sa justification.
3. Au déploiement, une migration insère la nouvelle version en base avec
   `is_active = false` — elle existe mais n'est pas encore utilisée par les
   runs en production (rollout prudent, pas d'activation automatique).
4. Une commande interne dédiée (script CLI, pas un endpoint HTTP public)
   active la nouvelle version : désactive l'ancienne (`is_active = false`),
   active la nouvelle (`is_active = true`), dans une même transaction pour
   garantir qu'une seule version est active à tout moment par composant.

### 5.4 Un seul prompt actif à la fois par composant {#un-seul-prompt-actif-a-la-fois}

`prompt_versions.is_active` (§ ci-dessus) garantit qu'un seul prompt est actif
par `component` — pas d'édition en place d'une version déjà utilisée en
production, pour garder la traçabilité de quel article a été généré avec
quelle version.

## 6. Gestion multi-fournisseur {#gestion-multi-fournisseur}

- En v1, l'article est généré avec le `default_llm_provider` de l'utilisateur
  (`users.default_llm_provider`), sauf si son `user_llm_configs` actif pour ce
  fournisseur a un credential `status != valid` — dans ce cas le run passe en
  `failed` avec un message explicite (**pas de fallback automatique vers un
  autre fournisseur en v1**, pour éviter une génération avec un modèle non
  souhaité par l'utilisateur à son insu). Le fallback automatique est noté
  comme évolution future (#evolution-future-hors-v1).

## 7. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `articles`, `article_sources`, `prompt_versions`,
  `llm_calls`.
- **`01-veille.md`** / **`02-calendrier-editorial.md`** : fournissent
  respectivement les signaux et l'angle en entrée.
- **`14-configuration-secrets.md`** : résolution du credential LLM.
- **`04-declinaison-sociale.md`** : consomme l'article produit.
- **`05-revue-humaine.md`** : consomme l'article une fois `status = draft`.
- **`10-orchestration-jobs.md`** : troisième étape du pipeline.

## 8. Évolution future (hors v1) {#evolution-future-hors-v1}

- Fallback automatique vers un fournisseur secondaire en cas d'échec du
  fournisseur par défaut.
- Prompts personnalisés par utilisateur (aujourd'hui un seul prompt actif
  partagé).
- Génération de plusieurs propositions d'article en parallèle (choix de
  variante par l'utilisateur en revue humaine).
- Activation d'une nouvelle version de prompt via une interface
  d'administration (`12-frontend-web.md`) plutôt qu'une commande CLI interne,
  une fois le rôle `admin` introduit (cf. `13-auth-multi-tenant.md#evolution-future-hors-v1`).
