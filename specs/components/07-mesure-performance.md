# Composant 7 — Mesure de performance

## 1. Rôle {#role}

Collecter automatiquement les métriques d'engagement des posts sociaux
publiés (`06-publication-api.md`), et les rendre exploitables en les
rattachant aux ingrédients de génération (angle, version de prompt,
fournisseur LLM) pour nourrir l'amélioration continue
(`08-post-mortem.md`, `02-calendrier-editorial.md`).

## 2. Périmètre v1 {#perimetre-v1}

Comme acté dans `09-stockage.md`, table `metrics` et `11-backend-api.md#mesure-de-performance-et-couts` : seules
les métriques des **posts sociaux publiés via API** (LinkedIn, Twitter/X) sont
collectées. La mesure de performance de l'article lui-même reste hors scope v1
(absence de mécanisme de diffusion/collecte défini pour l'article).

## 3. Principes {#principes}

- **Collecte différée, pas immédiate** : l'engagement d'un post se construit
  dans le temps. La collecte au moment même de la publication n'a pas de sens
  (0 engagement systématique).
- **Plusieurs points de collecte par post**, pas une seule mesure figée : un
  enregistrement `metrics` par exécution de collecte (`09-stockage.md`, table `metrics`
  supporte déjà plusieurs lignes par `publication_id`, distinguées par
  `collected_at`).
- **Rattachement systématique aux ingrédients de génération** via les
  relations déjà présentes dans le schéma (`publications` → `social_posts` →
  `articles` → `topic_id`/`prompt_version_id`/`llm_provider_used`) — pas de
  duplication de ces informations dans `metrics` elle-même, elles se
  retrouvent par jointure.

## 4. Mécanique de collecte {#mecanique-de-collecte}

1. **Planification** : pour chaque `publications.status = published`, une
   collecte est planifiée à des intervalles définis après publication (ex.
   J+1 et J+7 — valeurs à ajuster en configuration). Réalisée par
   `10-orchestration-jobs.md` via un déclenchement cron dédié, indépendant du
   cycle hebdomadaire de génération.
2. **Résolution du credential OAuth** de l'utilisateur pour la plateforme
   concernée, via `14-configuration-secrets.md` (même mécanisme que pour la
   publication).
3. **Appel à l'API de la plateforme** avec l'`external_post_id` enregistré
   lors de la publication (`publications.external_post_id`), pour récupérer
   les statistiques d'engagement disponibles (impressions, likes, commentaires,
   partages, clics selon ce que chaque plateforme expose).
4. **Calcul de `engagement_rate`** côté application (ex. interactions totales /
   impressions), à définir précisément lors de l'implémentation — formule à
   documenter dans le code, pas seulement dans les specs, pour rester
   ajustable sans migration de schéma.
5. **Enregistrement** : un nouvel enregistrement `metrics` par exécution de
   collecte.

## 5. Utilisation des métriques collectées {#utilisation-des-metriques-collectees}

- **Dashboard** (`12-frontend-web.md`, via `GET /metrics/summary`) :
  agrégats par période, par plateforme, par angle éditorial.
- **Alimentation future de `02-calendrier-editorial.md`** : le poids
  (`weight`) d'un `editorial_topic` n'est pas encore ajusté automatiquement par
  la performance historique en v1 (cf. `02-calendrier-editorial.md#evolution-future-hors-v1`,
  évolution future) — ce composant fournit la donnée nécessaire, mais
  l'ajustement automatique du poids reste hors scope v1.
- **Suivi des coûts** : distinct de ce composant — les coûts et la
  consommation de tokens LLM sont couverts par `llm_calls`
  (`09-stockage.md`, table `llm_calls`) et exposés via `GET /llm-usage/summary`
  (`11-backend-api.md#mesure-de-performance-et-couts`), pas par `metrics`. Les deux sources de données
  sont complémentaires mais ne doivent pas être fusionnées dans une même
  table : `metrics` mesure l'engagement du contenu publié, `llm_calls` mesure
  le coût de sa production.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `metrics`, lecture de `publications`, `social_posts`,
  `articles`.
- **`06-publication-api.md`** : fournit `external_post_id` et `published_at`,
  déclencheurs de la planification de collecte.
- **`14-configuration-secrets.md`** : résolution des credentials OAuth.
- **`11-backend-api.md`** : expose `/metrics/summary` et
  `/social-posts/{id}/metrics`.
- **`10-orchestration-jobs.md`** : septième étape du pipeline
  (`component = performance_measurement`, cf. `09-stockage.md#enums-centralises`),
  déclenchée sur un cycle propre (J+1/J+7), distinct du cycle hebdomadaire de
  génération.

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Ajustement automatique du `weight` des `editorial_topics` à partir des
  métriques historiques.
- Mesure de performance de l'article lui-même (cf. `09-stockage.md`, table `metrics` et
  `11-backend-api.md#evolution-future-hors-v1`).
- Points de collecte supplémentaires ou configurables par l'utilisateur
  (au-delà de J+1/J+7 fixes).
