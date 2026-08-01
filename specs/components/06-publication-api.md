# Composant 6 — Publication API

## 1. Rôle {#role}

Publier, via les API LinkedIn et Twitter/X, les posts sociaux dont le contenu a
été validé par `05-revue-humaine.md` (`social_posts.status = approved`).
Produit/actualise un enregistrement `publications`
(`09-stockage.md`, table `publications`).

## 2. Principes {#principes}

- **Aucune publication sans validation humaine explicite** — condition déjà
  vérifiée par `11-backend-api.md` (409 si `content_status != approved`) avant
  même que ce composant ne soit sollicité ; ce composant revérifie néanmoins
  l'état à l'exécution (défense en profondeur, cf. #defense-en-profondeur).
- **Idempotence** : une tentative de publication déjà `status = published`
  dans `publications` ne doit jamais être rejouée automatiquement — une
  nouvelle tentative de publication pour le même `social_post_id` doit être
  bloquée côté backend (`11-backend-api.md`), pas seulement côté orchestration.
- **Résolution du credential OAuth** via `14-configuration-secrets.md` — le
  token est résolu au moment de l'appel, jamais mis en cache au-delà de
  l'exécution en cours (cf. `14-configuration-secrets.md#acces-en-runtime`).

## 3. Séquencement (par post social approuvé) {#sequencement-par-post-social-approuve}

1. Vérifier `social_posts.status = approved` et l'absence de `publications`
   existante `published` pour ce post (protection contre la double
   publication).
2. Résoudre le credential OAuth de l'utilisateur pour la plateforme cible
   (`linkedin_oauth` ou `twitter_oauth`).
3. Créer un enregistrement `publications` avec `status = pending`.
4. Appeler l'API de la plateforme avec le contenu du post.
5. En cas de succès : `publications.status = published`,
   `external_post_id` renseigné, `published_at` horodaté.
6. En cas d'échec : `publications.status = failed`, `error_message` renseigné.
   Si l'échec est lié à un credential expiré/révoqué
   (`14-configuration-secrets.md#securite`), le statut du credential est mis à jour
   en conséquence et l'utilisateur est informé (via
   `12-frontend-web.md`) qu'une reconnexion est nécessaire.

## 4. Gestion des erreurs et retry {#gestion-des-erreurs-et-retry}

- Les erreurs techniques transitoires (timeout, 5xx côté plateforme) peuvent
  être retentées automatiquement par `10-orchestration-jobs.md` (nombre de
  tentatives limité, ex. 3, avec backoff), en réutilisant le même
  enregistrement `publications` (pas de duplication).
- Les erreurs d'authentification (401/403) ne sont **jamais** retentées
  automatiquement — elles nécessitent une action humaine (reconnexion du
  compte).

## 5. Défense en profondeur {#defense-en-profondeur}

Même si `11-backend-api.md` a déjà vérifié `content_status = approved` avant
de déclencher l'action, ce composant revérifie l'état en base au moment de
l'exécution réelle de l'appel API — utile notamment si l'exécution est
asynchrone (délai entre la validation de la requête HTTP et le traitement
effectif par l'orchestration) et qu'un changement d'état aurait pu intervenir
entre-temps (ex. révocation de credential).

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `publications`, lecture de `social_posts.status`.
- **`05-revue-humaine.md`** : condition préalable (`status = approved`).
- **`14-configuration-secrets.md`** : résolution des credentials OAuth
  LinkedIn/Twitter.
- **`11-backend-api.md`** : expose `/social-posts/{id}/publish` et
  `/social-posts/{id}/publication`.
- **`07-mesure-performance.md`** : consomme `publications.published_at` et
  `external_post_id` pour la collecte différée des métriques.
- **`10-orchestration-jobs.md`** : sixième étape du pipeline (`component =
  publication`, cf. `09-stockage.md#enums-centralises`).

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Planification différée de la publication (ex. publier à une heure optimale
  plutôt qu'immédiatement après validation).
- Publication simultanée sur des plateformes supplémentaires (le schéma
  `social_platform` est déjà extensible, cf. `09-stockage.md#enums-centralises`).
