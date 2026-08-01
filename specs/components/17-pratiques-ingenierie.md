# Composant 17 — Pratiques d'ingénierie

## 1. Rôle {#role}

Principes de développement transverses destinés à guider Claude Code (et
toute personne reprenant ce code) vers une base maintenable : DRY, stratégie
de tests, architecture frontend. Comme `16-securite-transverse.md`, ce
fichier reste une **synthèse** pour ce qui est déjà détaillé ailleurs, et ne
porte le détail complet que pour ce qui n'a pas de propriétaire naturel
(cf. `meta.md#pour-un-composant-transverse-issu-d-une-revue-thematique-ecrire-dans`).

## 2. DRY (Don't Repeat Yourself) {#dry}

Le corpus applique déjà ce principe à plusieurs endroits, à titre d'exemple à
suivre pour la suite de l'implémentation :
- une seule interface d'abstraction LLM, réutilisée par
  `03-generation-article.md#interface-d-abstraction-llm` et
  `04-declinaison-sociale.md`, plutôt qu'un code d'appel dupliqué par
  composant ;
- les enums de statut centralisés dans
  `09-stockage.md#enums-centralises`, jamais redéfinis localement ;
- la table de correspondance fichier composant ↔ valeur technique
  (`09-stockage.md#enums-centralises`), une seule source de vérité pour ce
  mapping.

**Nouvelle règle à appliquer côté implémentation** : le schéma OpenAPI généré
automatiquement par FastAPI (`11-backend-api.md`) est le **contrat de
référence** entre backend et frontend. Les types TypeScript consommés par
`12-frontend-web.md` doivent être **générés** depuis ce schéma (ex. via
`openapi-typescript` ou équivalent), jamais retapés manuellement — sinon le
DRY est rompu à l'échelle du projet dès qu'un endpoint évolue.

## 3. Stratégie de tests {#strategie-de-tests}

### 3.1 Pyramide de tests {#pyramide-de-tests}

Beaucoup de tests unitaires, moins de tests d'intégration, peu de tests
end-to-end — chaque niveau valide ce que le niveau inférieur ne peut pas
couvrir économiquement, pas une redite du niveau précédent.

### 3.2 Périmètre réaliste du TDD {#perimetre-realiste-du-tdd}

Le TDD n'est pas appliqué uniformément à tout le système — la nature du
composant en détermine la pertinence :

| Couche | TDD | Raison |
|---|---|---|
| Logique métier déterministe (transitions de `runs`/`reviews`/`publications`, calcul de quota, pondération `editorial_topics`) | Oui, par défaut | Règles précises, sans dépendance externe une fois isolées |
| Contrats d'endpoints (`11-backend-api.md`) | Oui, par défaut | Le contrat peut s'écrire avant l'implémentation |
| Code autour des appels LLM (assemblage de prompt, parsing, retry, calcul de coût) | Oui, en mockant l'interface d'abstraction | Cf. #interface-llm-mockable |
| Qualité du contenu généré par le LLM lui-même | Non | Non déterministe par nature — évalué par la boucle humaine (`05-revue-humaine.md`) et le journal `08-post-mortem.md`, pas par des assertions unitaires |
| Composants frontend logiques (hooks, validation) | Oui, par défaut | |
| Composants frontend présentationnels | Test-after acceptable | Le bénéfice du TDD est marginal sur du rendu pur |

### 3.3 Tests end-to-end (Playwright) {#tests-end-to-end-playwright}

Ciblés sur les **parcours critiques**, pas sur chaque écran isolément :
onboarding complet, revue humaine (approbation/édition/rejet, y compris la
cascade de rejet décrite dans
`05-revue-humaine.md#sequencement-et-effets-des-actions`), publication après
validation. Les tests E2E valident des comportements bout en bout, pas des
détails d'implémentation déjà couverts par les tests unitaires — pas de
duplication de couverture entre les deux niveaux.

### 3.4 Tests d'isolation multi-tenant {#tests-d-isolation-multi-tenant}

Catégorie de test dédiée, distincte des tests fonctionnels classiques : vérifier
explicitement qu'aucune requête ni aucun contexte assemblé pour un prompt ne
peut mélanger les données de deux utilisateurs — le risque est déjà identifié
dans `16-securite-transverse.md#synthese-des-risques-et-mitigations`, ces
tests en sont la vérification automatisée, pas une simple confiance dans la
revue de code.

### 3.5 Interface LLM mockable {#interface-llm-mockable}

Aucun test unitaire ou d'intégration ne doit appeler un fournisseur LLM réel
— l'interface d'abstraction définie dans
`03-generation-article.md#interface-d-abstraction-llm` doit être conçue pour
être substituée par un double de test dès le départ. Bénéfices : tests
rapides, déterministes, sans coût ni dépendance réseau.

### 3.6 Données de test {#donnees-de-test}

Fixtures/factories plutôt que données codées en dur répétées dans chaque
test (DRY appliqué aux tests eux-mêmes). Base de données de test éphémère par
exécution, migrations Alembic incluses dans la vérification CI (détail dans
`15-deploiement.md`).

## 4. Architecture frontend {#architecture-frontend}

### 4.1 CSS centralisé {#css-centralise}

Design tokens (couleurs, espacements, typographie) définis une seule fois
(variables CSS ou équivalent Tailwind config), consommés partout — minimum de
style en dur dans les pages ou les composants. Un style répété plus d'une
fois dans le code appelle une extraction en token ou en classe utilitaire
partagée, pas une duplication.

### 4.2 Composants pour éviter la duplication de comportement {#composants-pour-eviter-la-duplication-de-comportement}

Dès qu'un comportement (pas seulement un rendu visuel) se répète — ex. un
formulaire de credential, un badge de statut, une carte de contenu en revue —
il est extrait en composant réutilisable plutôt que recopié entre écrans.

### 4.3 Wrapper des composants externes {#wrapper-des-composants-externes}

Toute bibliothèque de composants UI tierce (ex. shadcn/ui, déjà mentionnée
comme disponible dans l'environnement de développement) est **wrappée** dans
une couche interne (ex. `components/ui/`) et jamais importée directement dans
une page ou une feature. Bénéfices : un changement de bibliothèque ou de
thème ne touche qu'un seul point, et le style centralisé (#css-centralise) reste
appliqué de façon cohérente même sur des primitives externes.

## 5. Qualité continue (CI) {#qualite-continue-ci}

Le détail des étapes de pipeline (lint, typecheck, tests, migrations) est
spécifié dans `15-deploiement.md` — ce composant n'en reprend pas le détail,
seulement le principe : **aucune de ces vérifications n'est optionnelle avant
merge**, y compris les tests E2E sur les parcours critiques (#tests-end-to-end-playwright), exécutés
au minimum de façon régulière si leur durée ne permet pas de les inclure à
chaque commit.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`03-generation-article.md`** : l'interface d'abstraction LLM doit être
  mockable (#interface-llm-mockable).
- **`09-stockage.md`** : exemples de centralisation déjà appliqués (#dry).
- **`11-backend-api.md`** : schéma OpenAPI comme contrat de référence (#dry).
- **`12-frontend-web.md`** : CSS centralisé, composants, wrapping (#architecture-frontend).
- **`15-deploiement.md`** : détail des gates CI (#qualite-continue-ci).
- **`16-securite-transverse.md`** : tests d'isolation multi-tenant comme
  vérification du principe déjà posé (#tests-d-isolation-multi-tenant).

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Tests de mutation pour évaluer la qualité réelle de la couverture, au-delà
  du pourcentage de lignes couvertes.
- Storybook (ou équivalent) pour le développement isolé des composants
  frontend, en complément du wrapping décrit en #wrapper-des-composants-externes.
- Tests de charge sur les endpoints les plus sollicités, une fois un volume
  d'utilisateurs significatif atteint.
