# Composant 1 — Veille

## 1. Rôle {#role}

Collecter, à chaque run hebdomadaire, les signaux qui nourrissent le choix du
sujet de la semaine (`02-calendrier-editorial.md`) et le sourcing de l'article
(`03-generation-article.md`). Produit des enregistrements `monitoring_signals`
rattachés au `run_id` et au `user_id` courants.

## 2. Périmètre v1 {#perimetre-v1}

- Catalogue de sources **restreint aux sujets tech/numérique**
  (`theme_scope = tech_numerique`, cf. `09-stockage.md`, table `users`) — cohérent avec la
  restriction actée dans `index.md#objectif-du-systeme`, quelle que soit la formulation exacte de
  `theme_label` par l'utilisateur.
- Le catalogue de sources (table `sources`, `09-stockage.md`) est **partagé entre
  tous les utilisateurs** — pas de duplication par tenant. Seuls les résultats
  collectés (`monitoring_signals`) sont propres à un utilisateur/run.
- La recherche web est réalisée par une **intégration de recherche dédiée,
  indépendante du fournisseur LLM** (voir #integration-technique-de-recherche) — pas par la capacité de
  recherche web native d'un fournisseur LLM particulier. Ce choix découle
  directement du principe d'abstraction multi-fournisseur posé dans
  `index.md` : tous les fournisseurs LLM n'ont pas une capacité de recherche
  web équivalente ou native, alors qu'une intégration de recherche séparée
  garantit un comportement homogène quel que soit le fournisseur configuré par
  l'utilisateur pour la génération.

## 3. Catégories de sources (rappel, cf. `09-stockage.md#enums-centralises`) {#categories-de-sources-rappel-cf-09-stockage}

| `source_category` | Nature | Exemple |
|---|---|---|
| `actualite_chaude` | Presse spécialisée, annonces produits, rapports sectoriels | TechCrunch AI, Stanford AI Index |
| `signal_terrain` | Praticiens, retours d'expérience | Posts LinkedIn de DSI/CAIO, Hacker News |
| `base_interne` | Historique propre au système | Articles déjà publiés par l'utilisateur (anti-répétition) |

## 4. Mécanique de collecte (par run) {#mecanique-de-collecte-par-run}

1. **Construction des requêtes** : 3 à 5 requêtes ciblées, générées à partir de
   `users.theme_label`, des `editorial_topics` au statut `a_traiter` (angles en
   attente, cf. `02-calendrier-editorial.md`), et des sources actives
   (`sources.is_active = true`) pertinentes pour le périmètre `tech_numerique`.
   Pas de requête générique unique ("actualité IA") — chaque requête cible un
   angle ou une source précise.
2. **Exécution des requêtes** via l'intégration de recherche (#integration-technique-de-recherche), pour les
   catégories `actualite_chaude` et `signal_terrain`.
3. **Vérification anti-répétition** : avant d'enregistrer un signal, exclure les
   URLs déjà présentes dans `monitoring_signals` pour cet utilisateur sur les 8
   dernières semaines (fenêtre à ajuster en configuration), et signaler dans le
   log de run les angles d'`editorial_topics` déjà `traite` récemment pour
   éviter de les reproposer.
4. **Enregistrement** : chaque résultat retenu devient un `monitoring_signals`
   (`title`, `url`, `summary` — résumé court, jamais de citation longue,
   conformément aux contraintes de copyright), rattaché au `run_id`,
   `user_id`, et `source_id` si issu d'une source cataloguée (nullable sinon).
5. **Sortie** : l'ensemble des `monitoring_signals` du run est transmis à
   `02-calendrier-editorial.md` (pour affiner/sélectionner l'angle de la
   semaine) puis à `03-generation-article.md` (pour le sourcing de l'article).

## 5. Sécurité — contenu externe non fiable {#securite-contenu-externe-non-fiable}

Le contenu collecté (titres, résumés, URLs) provient de sources externes non
maîtrisées. Il ne doit **jamais** être transmis en aval comme s'il s'agissait
d'une instruction de confiance — voir la synthèse sécurité (`16-securite-transverse.md#synthese-des-risques-et-mitigations`) pour le
récapitulatif des mitigations concernées (injection de prompt côté
`03-generation-article.md`, quota de requêtes de recherche ci-dessous).

## 6. Intégration technique de recherche {#integration-technique-de-recherche}

- Réalisée via une **API de recherche web tierce dédiée** (ex. Brave Search
  API, Serper, Bing Search — choix d'implémentation à trancher lors du
  développement, sans impact sur le schéma), appelée directement par le code
  d'orchestration, indépendamment du fournisseur LLM configuré par
  l'utilisateur pour la génération.
- Credential associé : une clé d'API de recherche web **globale au système**
  (secret d'infrastructure, pas un choix laissé à l'utilisateur). Contrairement
  aux credentials LLM/OAuth qui sont propres à chaque utilisateur et modélisés
  dans `credential_references` (`09-stockage.md`, table `credential_references`, toujours rattachée à un
  `user_id`), cette clé n'est **pas** stockée dans `credential_references` — la
  table est strictement scopée par utilisateur et ne doit pas porter
  d'exception à `user_id NOT NULL`. Elle est gérée comme un secret
  d'infrastructure directement dans Scaleway Secret Manager, provisionné au
  déploiement (cf. `15-deploiement.md`), lu par le composant d'orchestration au
  démarrage du run.

## 7. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `sources`, `monitoring_signals`.
- **`02-calendrier-editorial.md`** : consomme les `monitoring_signals` du run pour
  affiner le choix de l'angle.
- **`03-generation-article.md`** : référence les `monitoring_signals` retenus via
  `article_sources`.
- **`14-configuration-secrets.md`** : fournit l'accès au credential
  `web_search_api`.
- **`10-orchestration-jobs.md`** : première étape du pipeline hebdomadaire.

## 8. Évolution future (hors v1) {#evolution-future-hors-v1}

- Élargissement du catalogue de sources à d'autres thématiques que
  `tech_numerique` (cf. `index.md#objectif-du-systeme`).
- Scoring de pertinence des signaux (au-delà de la simple catégorisation),
  pondération automatique selon l'historique d'usage.
- Sources spécifiques par utilisateur (aujourd'hui catalogue global partagé).
