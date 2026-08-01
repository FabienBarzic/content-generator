# Composant 8 — Post-mortem

## 1. Rôle {#role}

Journaliser les corrections humaines effectuées lors de la revue
(`05-revue-humaine.md`), rattachées aux ingrédients de génération, pour nourrir
l'évolution des prompts (`prompt_versions`, cf. `03-generation-article.md#cycle-de-vie-des-versions-de-prompt`)
dans une boucle d'amélioration continue.

## 2. Principes {#principes}

- **Capture au plus près de l'action de revue**, pas via une analyse a
  posteriori automatisée : lorsqu'un utilisateur soumet une revue avec
  `action = edited` ou `action = rejected`, il peut (optionnellement en v1,
  cf. #statut-v1-saisie-optionnelle) qualifier la correction via un `correction_type`
  (`ton`, `fait_errone`, `structure`, `accroche`, `sourcing`, `autre` — cf.
  `09-stockage.md#enums-centralises`) et un résumé court. Ce choix évite une logique
  complexe de diff automatique/classification par LLM en v1, au profit d'une
  saisie simple et immédiate côté humain.
- **Le post-mortem n'ajuste jamais un prompt automatiquement.** Il fournit la
  matière (le journal `corrections`) sur laquelle une décision humaine
  s'appuie pour créer une nouvelle `prompt_versions` avec un `changelog`
  explicite — cohérent avec le principe de traçabilité posé dans
  `03-generation-article.md#cycle-de-vie-des-versions-de-prompt` (pas d'édition en place d'un prompt déjà
  utilisé).
- **Ce composant ne remplace pas `coherence-log.md` ni `meta.md`** (utilisés
  pour la qualité des specs elles-mêmes) : il s'agit ici du journal de
  correction du **contenu généré en production**, un objet différent.

## 3. Mécanique {#mecanique}

1. À la soumission d'une revue avec `action = edited` ou `rejected` (via
   `POST /articles/{id}/review` ou `POST /social-posts/{id}/review`, cf.
   `11-backend-api.md#revue-humaine-gate-detail-du-comportement-dans`), le backend crée un enregistrement `reviews`
   (obligatoire) puis, si `correction_type`/`summary` sont fournis, un
   enregistrement `corrections` rattaché (`09-stockage.md`, table `corrections`).
2. Le journal `corrections` est consultable via `GET /corrections`
   (`11-backend-api.md#post-mortem`), filtrable par `correction_type`.
3. **Revue périodique du journal** (recommandation opérationnelle, pas
   automatisée) : à intervalle régulier (ex. toutes les 4 à 6 semaines, cf.
   discussion initiale sur la boucle de post-mortem), une analyse du journal
   identifie les corrections récurrentes par `correction_type` — un motif
   récurrent (ex. beaucoup de corrections `accroche`) signale que le prompt
   actif doit être ajusté, pas seulement le contenu ponctuel corrigé.
4. Décision de créer une nouvelle `prompt_versions` avec `changelog`
   explicitant le motif observé et le changement apporté.

## 4. Ce composant ne fait pas {#ce-composant-ne-fait-pas}

- Il ne propose pas automatiquement de nouvelle formulation de prompt (v1).
- Il n'analyse pas le texte des corrections par NLP/LLM pour clustering
  automatique (évolution future, #interfaces-avec-les-autres-composants).

## 5. Statut v1 : saisie optionnelle {#statut-v1-saisie-optionnelle}

En v1, `correction_type`/`summary` restent **optionnels** à la soumission
d'une revue `edited`/`rejected` — ne pas bloquer l'utilisateur avec un
formulaire obligatoire à chaque correction, au risque de nuire à l'adoption du
flux de revue. Le frontend (`12-frontend-web.md`) peut néanmoins encourager la
saisie (ex. suggestion contextuelle), sans la rendre bloquante.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : `corrections`, lecture de `reviews`.
- **`05-revue-humaine.md`** : origine des `reviews` qui déclenchent
  potentiellement une `correction`.
- **`03-generation-article.md`** / **`04-declinaison-sociale.md`** :
  destinataires indirects de la boucle de feedback (nouvelle
  `prompt_versions`).
- **`11-backend-api.md`** : expose `GET /corrections`, et les paramètres
  optionnels `correction_type`/`summary` sur les endpoints de revue.
- **`10-orchestration-jobs.md`** : n'intervient pas directement dans ce
  composant en v1 (pas d'étape automatisée de pipeline — la boucle
  post-mortem est pilotée par l'utilisateur/l'équipe produit, pas par le
  cron). La valeur `component = post_mortem` (cf. `09-stockage.md#enums-centralises`) est
  réservée pour un usage futur — notamment si l'évolution "analyse automatique
  par LLM" (#evolution-future-hors-v1) est implémentée, ce qui introduirait alors de véritables
  appels LLM à journaliser dans `llm_calls` avec cette valeur.

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Analyse automatique (LLM) du journal `corrections` pour suggérer des
  modifications de prompt, plutôt qu'une revue manuelle périodique.
- Rendre `correction_type` obligatoire si l'usage montre que la saisie
  optionnelle est trop rarement renseignée pour être exploitable.
- Rattachement des métriques de performance (`07-mesure-performance.md`) aux
  corrections, pour distinguer les corrections qui ont un impact mesurable sur
  l'engagement de celles qui n'en ont pas.
