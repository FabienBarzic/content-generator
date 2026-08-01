# Composant 4 — Déclinaison sociale

## 1. Rôle {#role}

Générer les posts LinkedIn et Twitter/X à partir de l'article validé par
`03-generation-article.md`, via l'interface d'abstraction LLM définie dans ce
même composant (#interfaces-avec-les-autres-composants). Produit un `social_posts` par plateforme
(`social_platform = linkedin` et `social_platform = twitter`).

## 2. Principes {#principes}

- **Génération à partir de l'article, jamais à partir de zéro** : le prompt
  fournit le `body_markdown` complet de l'article en contexte, pour garantir la
  cohérence de ton et de contenu entre l'article et ses déclinaisons — pas de
  re-sourcing indépendant depuis `monitoring_signals`.
- **Un prompt actif par plateforme** : `prompt_versions` avec
  `component = social_repurposing` (cf. `09-stockage.md#enums-centralises`) couvre les deux
  plateformes en v1 (un seul
  prompt qui adapte le format en sortie structurée par plateforme), plutôt que
  deux prompts complètement séparés — à réévaluer si les formats divergent trop
  pour rester dans un seul prompt efficace (point à trancher en pratique lors
  de l'implémentation, cf. `08-post-mortem.md`).
- **Contraintes de format** : LinkedIn (post plus long, storytelling autorisé),
  Twitter/X (accroche courte, format thread éventuel) — ces contraintes de
  longueur/ton sont portées par le contenu du prompt, pas par une logique
  applicative de troncature.
- **Même règle de sourcing/copyright que l'article** : pas de citation longue,
  pas de statistique inventée non présente dans l'article source.

## 3. Contrat de sortie {#contrat-de-sortie}

Pour chaque plateforme, un enregistrement `social_posts`
(`09-stockage.md`, table `social_posts`) avec :
- `article_id` (l'article dont ce post est dérivé)
- `platform`
- `prompt_version_id`
- `content`
- `status = draft`

Comme pour `03-generation-article.md`, chaque appel LLM (un par plateforme,
donc deux appels minimum par run) produit un enregistrement `llm_calls`
(`target_type = social_post`).

## 4. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `social_posts`, `llm_calls`.
- **`03-generation-article.md`** : fournit l'article source et réutilise la
  même interface d'abstraction LLM (définie dans `03-generation-article.md#interface-d-abstraction-llm`).
- **`14-configuration-secrets.md`** : résolution du credential LLM (même
  fournisseur que celui utilisé pour l'article, pour cohérence de style — pas
  de mélange de fournisseurs entre l'article et ses déclinaisons au sein d'un
  même run).
- **`05-revue-humaine.md`** : consomme les posts une fois `status = draft`.
- **`10-orchestration-jobs.md`** : quatrième étape du pipeline.

## 5. Évolution future (hors v1) {#evolution-future-hors-v1}

- Prompts distincts par plateforme si le prompt unique s'avère limitant.
- Génération de variantes multiples par plateforme (choix en revue humaine).
- Ajout d'autres plateformes (`social_platform` est déjà extensible dans
  `09-stockage.md#enums-centralises`, mais aucune autre n'est prévue en v1).
