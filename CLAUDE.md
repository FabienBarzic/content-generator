# CLAUDE.md

Instructions pour Claude Code sur ce projet. Ce fichier ne remplace pas les
specs — il indique comment les utiliser et rappelle les contraintes
d'implémentation qui ne se lisent pas automatiquement dans le code.

## 1. Source de vérité

Toutes les décisions fonctionnelles et techniques sont dans `specs/`. Lire
`specs/index.md` en premier — il liste les 17 composants, l'ordre de lecture
recommandé, et le flux global du système. Ne jamais improviser un
comportement qui contredit un fichier composant sans le signaler
explicitement à l'utilisateur.

- `specs/index.md` — vue d'ensemble, ordre de lecture, stack technique.
- `specs/components/*.md` — un fichier par composant, détail fonctionnel et
  technique.
- `specs/coherence-log.md` — historique des arbitrages et de leurs raisons.
  À consulter en cas de doute sur *pourquoi* une décision a été prise, pas
  seulement *ce qu'elle est*.
- `specs/meta.md` — règles de rédaction des specs elles-mêmes (utile si les
  specs doivent être complétées ou corrigées en cours d'implémentation).

**Convention de référence** : les specs utilisent des ancres stables
(`fichier.md#slug`) plutôt que des numéros de section. Si un fichier de specs
doit être modifié en cours d'implémentation (trou détecté, précision
nécessaire), suivre la même convention — jamais de référence par numéro.

## 2. Ordre d'implémentation recommandé

Suivre `specs/index.md` section "Ordre de lecture / d'implémentation
recommandé" : `stockage` → `auth-multi-tenant` + `configuration-secrets` →
`backend-api` → chaîne de génération (`veille` → `calendrier-editorial` →
`generation-article` → `declinaison-sociale`) → `revue-humaine` →
`publication-api` → `mesure-performance` → `post-mortem` →
`orchestration-jobs` → `frontend-web` → `deploiement`. Les composants 16 et
17 (sécurité, pratiques d'ingénierie) sont transverses : leurs prescriptions
s'appliquent dès la première ligne de code, pas en fin de projet.

## 3. Contraintes non négociables

Ces points viennent de `specs/components/16-securite-transverse.md` et
`specs/components/17-pratiques-ingenierie.md` — ne jamais les considérer
comme optionnels ou reportables sans le dire explicitement à l'utilisateur :

- Isolation multi-tenant systématique (`user_id` sur toute requête, jamais
  fourni par le client).
- Contenu externe (`monitoring_signals`) toujours transmis au LLM comme
  donnée strictement délimitée, jamais comme instruction
  (`16-securite-transverse.md#synthese-des-risques-et-mitigations`).
- Aucun secret en base applicative — uniquement des références vers Secret
  Manager (`14-configuration-secrets.md`).
- Aucun appel LLM réel dans les tests unitaires/intégration — interface
  d'abstraction mockable (`17-pratiques-ingenierie.md#interface-llm-mockable`).
- DRY : schéma OpenAPI comme contrat unique, jamais de types dupliqués
  entre backend et frontend (`17-pratiques-ingenierie.md#dry`).
- CSS centralisé, composants pour tout comportement répété, wrapping des
  bibliothèques UI externes — jamais d'import direct dans une page
  (`17-pratiques-ingenierie.md#architecture-frontend`).

## 4. Stratégie de tests

Voir `specs/components/17-pratiques-ingenierie.md#strategie-de-tests` pour le
détail. Résumé opérationnel :
- TDD par défaut pour la logique métier déterministe et les contrats
  d'endpoints — écrire le test avant l'implémentation.
- Pas de TDD sur la qualité du contenu généré par le LLM (non déterministe) —
  cette qualité s'évalue par la revue humaine et le journal post-mortem, pas
  par des assertions unitaires.
- Tests E2E Playwright réservés aux parcours critiques (onboarding, revue
  humaine avec cascade de rejet, publication) — pas un test par écran.
- Une catégorie de tests dédiée à l'isolation multi-tenant, distincte des
  tests fonctionnels classiques.

## 5. Workflow Git

Voir `specs/components/17-pratiques-ingenierie.md#workflow-git` pour le détail
et la justification. Résumé opérationnel :

- **Jamais de commit direct sur `master`.** Toute modification — code, specs,
  outillage — passe par une branche puis une pull request. Créer la branche
  **avant** d'écrire la première ligne, pas après coup : c'est l'erreur
  effectivement commise au jalon 0, et elle rend les gates de CI inopérantes
  (le workflow se déclenche sur `pull_request`).
- **Brancher depuis `master` à jour**, jamais depuis une autre branche de
  travail — sinon la nouvelle PR embarque les commits de la précédente et les
  deux ne peuvent plus être relues ni mergées indépendamment.
- **Nommage** : `<type>/<slug-en-kebab-case>`, `type` parmi `jalon`, `feat`,
  `fix`, `spec`, `chore`. Numéros de jalon sur deux chiffres
  (`jalon/01-stockage`), slug en français.
- **Une branche = une unité livrable** : un jalon, ou une correction, ou une
  évolution de specs — jamais plusieurs à la fois.

Commiter et pousser restent des actions demandées explicitement par
l'utilisateur, jamais prises d'initiative.

## 6. Délégation aux sous-agents

Deux sous-agents sont définis dans `.claude/agents/` :

- **`security-auditor`** (lecture seule, modèle Opus) : à invoquer
  explicitement après toute modification touchant l'authentification, la
  gestion des secrets/credentials, l'assemblage du prompt LLM, les flows
  OAuth, ou les endpoints exposant des données utilisateur. Ne corrige rien —
  produit un rapport. Toute correction proposée passe par une revue humaine
  avant application, jamais appliquée automatiquement.
- **`pattern-implementer`** (modèle Haiku) : à invoquer pour du code répétitif
  qui suit un pattern déjà établi ailleurs dans le projet (un nouvel endpoint
  CRUD sur le modèle d'un existant, un test unitaire sur le modèle d'un test
  déjà écrit, un composant frontend qui réplique la structure d'un composant
  existant). Ne pas l'utiliser pour de la logique métier nouvelle, de la
  sécurité, ou d'la conception d'architecture — ces tâches restent sur le
  modèle principal de la session.

Ne pas créer d'autres sous-agents sans raison claire — la prolifération de
sous-agents complique plus qu'elle n'aide.

## 7. Quand s'arrêter et demander

- Toute ambiguïté entre deux fichiers de specs (devrait être rare, la
  cohérence a été vérifiée, mais le corpus n'est pas infaillible).
- Toute décision de sécurité qui n'est pas déjà couverte par
  `16-securite-transverse.md`.
- Tout écart nécessaire entre les specs et une contrainte technique découverte
  en cours d'implémentation (ex. une limite d'API d'un fournisseur non
  anticipée).

Ne jamais résoudre ce type de situation en silence — signaler, proposer une
option, attendre confirmation si l'enjeu dépasse un détail d'implémentation
mineur.
