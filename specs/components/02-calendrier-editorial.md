# Composant 2 — Calendrier éditorial

## 1. Rôle {#role}

Sélectionner, à chaque run, l'angle éditorial de la semaine pour un utilisateur
donné, à partir des `editorial_topics` existants et des `monitoring_signals`
collectés par `01-veille.md`. Produit un `editorial_topics.id` unique transmis à
`03-generation-article.md`.

## 2. Principes {#principes}

- Un `editorial_topic` a un statut (`a_traiter`, `planifie`, `traite`, cf.
  `09-stockage.md`, table `editorial_topics`) et un `weight` qui pondère sa probabilité de sélection.
- L'utilisateur peut créer manuellement des `editorial_topics` (via
  `POST /editorial-topics`, cf. `11-backend-api.md#calendrier-editorial`) ; le système peut
  également en proposer de nouveaux à partir des `monitoring_signals` du run
  courant s'il n'y a pas assez de sujets `a_traiter` en réserve.
- Un même angle n'est jamais sélectionné deux fois de suite si d'autres sujets
  `a_traiter` sont disponibles (anti-répétition, en complément de celui déjà
  assuré sur les signaux de veille par `01-veille.md`).

## 3. Mécanique de sélection (par run) {#mecanique-de-selection-par-run}

1. Lister les `editorial_topics` de l'utilisateur au statut `a_traiter`.
2. Si la liste est vide ou insuffisante (seuil configurable, ex. moins de 2
   sujets en réserve) : générer 1 à 3 nouvelles propositions d'angle à partir
   des `monitoring_signals` du run courant (appel LLM léger, via l'interface
   d'abstraction définie dans `03-generation-article.md#interface-d-abstraction-llm`), créées comme
   nouveaux `editorial_topics` avec `weight` par défaut (1.0).
3. Sélectionner le sujet avec le poids effectif le plus élevé, où le poids
   effectif décroît avec la récence de dernière proposition (pénalité
   temporaire si un sujet a été proposé récemment sans être sélectionné, pour
   éviter qu'un même sujet à poids élevé écrase systématiquement les autres).
4. Marquer le sujet sélectionné `status = planifie` et l'associer au `run_id`
   courant (le passage à `traite` intervient après validation de l'article en
   revue humaine, cf. `05-revue-humaine.md`).

## 4. Ce composant ne fait pas {#ce-composant-ne-fait-pas}

- Il ne rédige pas l'article (délégué à `03-generation-article.md`).
- Il ne décide pas de la fréquence des runs (fixée par le cron
  d'`10-orchestration-jobs.md`, un run par semaine par utilisateur en v1).

## 5. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `editorial_topics`.
- **`01-veille.md`** : fournit les `monitoring_signals` du run pour générer de
  nouvelles propositions d'angle si nécessaire.
- **`03-generation-article.md`** : consomme l'`editorial_topics.id` sélectionné.
- **`11-backend-api.md`** : expose les endpoints de gestion manuelle des sujets
  (`/editorial-topics`).
- **`10-orchestration-jobs.md`** : deuxième étape du pipeline hebdomadaire.

## 6. Évolution future (hors v1) {#evolution-future-hors-v1}

- Pondération plus fine tenant compte de la performance historique par type
  d'angle (cf. `07-mesure-performance.md`) — aujourd'hui `weight` est réglable
  manuellement, pas encore ajusté automatiquement par les métriques
  d'engagement.
- Proposition d'angles sur un horizon de plusieurs semaines (planification
  anticipée) plutôt qu'à chaque run.
