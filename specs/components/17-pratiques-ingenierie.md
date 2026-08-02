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

### 3.6 Ne jamais substituer la couche transactionnelle {#ne-jamais-substituer-la-couche-transactionnelle}

Un test d'API doit exercer le **vrai** cycle de vie transactionnel de
l'application — sa vraie session, son vrai commit, son vrai rollback. Seules
les dépendances **externes** (fournisseur LLM, envoi d'email, magasin de
secrets, plateformes OAuth) sont substituées par des doubles.

Cette règle vient d'un défaut réel du jalon 2, documenté dans
`coherence-log.md` : le harnais injectait la session transactionnelle du test
dans l'application, si bien que les assertions lisaient des données jamais
committées. Le backend ne committait rien du tout — 61 tests passaient sur un
système qui n'aurait persisté aucune écriture en production.

Corollaire pratique : l'isolation entre tests repose alors sur un **nettoyage**
(`TRUNCATE`) et non sur un rollback englobant, puisque l'application commite
réellement.

Corollaire de vérification : un correctif de ce type doit être validé en
**réintroduisant volontairement le défaut** pour confirmer que la suite tombe.
Un test de régression qui reste vert quand on remet le bug ne prouve rien.

### 3.7 Données de test {#donnees-de-test}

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

## 5. Workflow Git {#workflow-git}

### 5.1 Jamais de commit direct sur la branche principale {#jamais-de-commit-direct-sur-la-branche-principale}

Toute modification — code, specs, outillage — passe par une **branche dédiée
puis une pull request**. La branche principale (`master`) n'accepte que des
merges de PR dont toutes les gates de #qualite-continue-ci sont vertes.

Cette règle n'est pas une préférence de style : sans elle, les gates décrites
en #qualite-continue-ci ne protègent rien. Elles sont définies comme des
vérifications **avant merge**, ce qui présuppose qu'un merge existe. Un commit
poussé directement sur `master` n'a, par construction, aucune vérification qui
s'exécute avant que le code ne soit sur la branche principale. Le risque est
aggravé par `15-deploiement.md#ci-cd`, où la fusion vers la branche principale
**déclenche le déploiement** : un commit direct met en production du code dont
ni le lint, ni le typage, ni les tests, ni les migrations n'ont été vérifiés.

**Mise en œuvre** : activer la protection de branche sur `master` côté forge
(PR obligatoire, gates requises), pour que la règle soit tenue par l'outil et
non par la seule discipline — une règle qui ne dépend que de la vigilance
humaine finit toujours par être contournée un jour de urgence.

### 5.2 Nommage des branches {#nommage-des-branches}

Format : `<type>/<slug-court-en-kebab-case>`.

| Type | Usage | Exemple |
|---|---|---|
| `jalon` | Un jalon du plan d'implémentation | `jalon/00-socle`, `jalon/01-stockage` |
| `feat` | Fonctionnalité hors découpage en jalons | `feat/export-csv` |
| `fix` | Correction de bug | `fix/refresh-token-rotation` |
| `spec` | Modification des specs seules, sans code | `spec/nommage-branches` |
| `chore` | Outillage, CI, dépendances | `chore/bump-fastapi` |

Deux conventions à respecter :
- **Numéros de jalon sur deux chiffres** (`00`, `01`, ... `11`) : sans cela
  l'ordre alphabétique des branches place `jalon/10` avant `jalon/2`, ce qui
  rend la liste illisible dès qu'il y a plus de dix jalons.
- **Slug en français**, cohérent avec la langue des specs et des noms de
  jalons. Les branches ne sont pas des identifiants de code : la convention
  « identifiants techniques en anglais » de `meta.md` ne s'y applique pas.

### 5.3 Une branche = une unité livrable {#une-branche-une-unite-livrable}

Une branche porte un jalon complet, ou une correction, ou une évolution de
specs — pas plusieurs à la fois. Le critère : la PR doit rester relisible d'une
traite. Mélanger le socle d'outillage et le schéma de données dans une même
branche produit un diff que personne ne relit réellement, ce qui annule le
bénéfice de la revue autant que l'absence de PR.

## 6. Qualité continue (CI) {#qualite-continue-ci}

Le détail des étapes de pipeline (lint, typecheck, tests, migrations) est
spécifié dans `15-deploiement.md` — ce composant n'en reprend pas le détail,
seulement le principe : **aucune de ces vérifications n'est optionnelle avant
merge**, y compris les tests E2E sur les parcours critiques (#tests-end-to-end-playwright), exécutés
au minimum de façon régulière si leur durée ne permet pas de les inclure à
chaque commit.

## 7. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`03-generation-article.md`** : l'interface d'abstraction LLM doit être
  mockable (#interface-llm-mockable).
- **`09-stockage.md`** : exemples de centralisation déjà appliqués (#dry).
- **`11-backend-api.md`** : schéma OpenAPI comme contrat de référence (#dry).
- **`12-frontend-web.md`** : CSS centralisé, composants, wrapping (#architecture-frontend).
- **`15-deploiement.md`** : détail des gates CI (#qualite-continue-ci) ; la
  fusion vers la branche principale y déclenche le déploiement, ce qui fonde la
  règle de branche de #jamais-de-commit-direct-sur-la-branche-principale.
- **`16-securite-transverse.md`** : tests d'isolation multi-tenant comme
  vérification du principe déjà posé (#tests-d-isolation-multi-tenant).

## 8. Évolution future (hors v1) {#evolution-future-hors-v1}

- Tests de mutation pour évaluer la qualité réelle de la couverture, au-delà
  du pourcentage de lignes couvertes.
- Storybook (ou équivalent) pour le développement isolé des composants
  frontend, en complément du wrapping décrit en #wrapper-des-composants-externes.
- Tests de charge sur les endpoints les plus sollicités, une fois un volume
  d'utilisateurs significatif atteint.
