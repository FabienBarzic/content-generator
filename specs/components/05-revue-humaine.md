# Composant 5 — Revue humaine

## 1. Rôle {#role}

Constituer le point de contrôle obligatoire entre la génération de contenu
(`03-generation-article.md`, `04-declinaison-sociale.md`) et la publication
(`06-publication-api.md`). Aucun contenu n'est publié sans une action de revue
explicite de l'utilisateur, enregistrée dans `reviews`
(`09-stockage.md`, table `reviews`).

## 2. Principes {#principes}

- **Gate non contournable** : `06-publication-api.md` refuse de publier tout
  contenu dont `content_status != approved` (règle déjà actée dans
  `11-backend-api.md#gestion-des-erreurs-et-conflits-d-etat`, 409 sinon).
- **L'article est revu avant les posts sociaux qui en dérivent.** Comme les
  posts sont générés à partir du texte de l'article
  (`04-declinaison-sociale.md#principes`), une revue de l'article a un effet en
  cascade sur la pertinence des posts déjà générés (voir #sequencement-et-effets-des-actions).
- **Trois actions possibles** par contenu (`reviews.action`, cf.
  `09-stockage.md`, table `reviews`) : `approved`, `rejected`, `edited`.

## 3. Déclenchement {#declenchement}

- Une fois l'article et ses déclinaisons sociales générés (`articles.status`
  et `social_posts.status` à `draft`), le run passe en
  `runs.status = waiting_review`.
- Le frontend (`12-frontend-web.md`) affiche le contenu en attente de revue
  dans un espace dédié. Une notification (email, détail d'implémentation à
  préciser dans `12-frontend-web.md`) informe l'utilisateur qu'un contenu est
  prêt à être revu.

## 4. Séquencement et effets des actions {#sequencement-et-effets-des-actions}

### 4.1 Revue de l'article (obligatoire en premier) {#revue-de-l-article-obligatoire-en-premier}

Via `POST /articles/{id}/review` (`11-backend-api.md#revue-humaine-gate-detail-du-comportement-dans`) :

| Action | Effet |
|---|---|
| `approved` | `articles.status = approved`. L'utilisateur peut passer à la revue des posts sociaux dérivés. |
| `edited` | Le contenu édité (`reviews.edited_content`) remplace `articles.body_markdown`. `articles.status = approved` (l'édition vaut acceptation de la version corrigée — pas de double action edited + approved requise en v1). |
| `rejected` | `articles.status = rejected`. **Cascade** : tous les `social_posts` dérivés de cet article passent également à `status = rejected` (ils ne sont plus pertinents). Le run se termine (`runs.status = completed`, sans publication — cf. #semantique-de-runs-status-completed sur la sémantique de `completed`). L'utilisateur peut créer manuellement une nouvelle tentative via `/runs/trigger` s'il le souhaite. |

### 4.2 Revue des posts sociaux (après approbation de l'article) {#revue-des-posts-sociaux-apres-approbation-de}

Via `POST /social-posts/{id}/review`, une revue par plateforme :

| Action | Effet |
|---|---|
| `approved` | `social_posts.status = approved`, publiable. |
| `edited` | Contenu édité appliqué, `social_posts.status = approved`. |
| `rejected` | `social_posts.status = rejected`. Ce post ne sera pas publié ; les autres posts (autre plateforme) suivent leur propre statut indépendamment. |

### 4.3 Limitation connue (v1) {#limitation-connue-v1}

Si l'article est édité (`action = edited`), **les posts sociaux déjà générés ne
sont pas automatiquement régénérés** à partir du texte corrigé — ils restent
basés sur la version initiale de l'article. L'utilisateur doit vérifier
manuellement leur cohérence avec la version finale de l'article lors de leur
propre revue, et les éditer si nécessaire. Une régénération automatique des
posts après édition de l'article est notée comme évolution future (#evolution-future-hors-v1).

## 5. Sémantique de `runs.status = completed` {#semantique-de-runs-status-completed}

Un run `completed` signifie que l'orchestration a traversé l'ensemble du
pipeline défini sans erreur technique — **pas** que le contenu a été approuvé
ni publié. Le statut effectif du contenu (publié, rejeté, en attente) se lit
dans `articles.status` / `social_posts.status` / `publications.status`, jamais
dans `runs.status` seul. Cette distinction doit être respectée par
`10-orchestration-jobs.md` et par tout tableau de bord (`12-frontend-web.md`)
qui affiche l'état d'un run.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `reviews`, `articles.status`, `social_posts.status`.
- **`03-generation-article.md`** / **`04-declinaison-sociale.md`** : produisent
  le contenu en `status = draft` consommé ici.
- **`11-backend-api.md`** : expose `/articles/{id}/review` et
  `/social-posts/{id}/review`.
- **`06-publication-api.md`** : ne peut agir que sur du contenu
  `status = approved`.
- **`08-post-mortem.md`** : consomme `reviews` (notamment `action = edited` et
  `edited_content`) pour analyser les corrections récurrentes.
- **`10-orchestration-jobs.md`** : cinquième étape du pipeline
  (`component = human_review`, cf. `09-stockage.md#enums-centralises`), avec un point
  d'attente (le run reste en `waiting_review` jusqu'à action utilisateur, pas
  de timeout automatique en v1).

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Régénération automatique des posts sociaux après édition de l'article.
- Timeout / relance de notification si la revue n'a pas lieu après un délai
  donné.
- Revue déléguée (un second utilisateur autorisé à valider pour le compte
  d'un tenant) — nécessite le rôle `admin` évoqué dans
  `13-auth-multi-tenant.md#evolution-future-hors-v1`, ou un modèle de rôles plus riche.
