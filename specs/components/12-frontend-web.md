# Composant 12 — Frontend web

## 1. Rôle {#role}

Interface Next.js consommée par l'utilisateur, exposant l'ensemble des
fonctionnalités via les endpoints de `11-backend-api.md`. Aucune logique
métier n'est dupliquée côté frontend : le backend reste la seule source de
vérité (validation, calculs, statuts).

## 2. Principes {#principes}

- **Aucun secret ni token en `localStorage`/`sessionStorage`** — session gérée
  par cookies `httpOnly` émis par le backend (cf. `13-auth-multi-tenant.md#connexion`).
- **Le frontend ne fait jamais d'appel direct** à un fournisseur LLM, à une
  API de réseau social, ou à la base de données — uniquement au backend
  (`11-backend-api.md`).
- **La gate de revue humaine est l'écran le plus critique** de l'application :
  c'est le seul endroit où l'utilisateur peut empêcher une publication
  erronée. Il doit être conçu pour la clarté (contenu lisible, sources
  visibles) plutôt que pour la rapidité de clic.
- **Sanitization systématique du contenu généré à l'affichage** (articles,
  posts) — même si la source est jugée fiable en amont, le contenu généré par
  le LLM ne doit jamais être injecté tel quel dans le DOM sans échappement,
  au cas où une injection de prompt aurait partiellement réussi
  (cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations`, table de synthèse).
- **CSS centralisé** : design tokens (couleurs, espacements, typographie)
  définis une seule fois, minimum de style en dur dans les pages ou
  composants. **Composants pour éviter la duplication de comportement** : un
  comportement qui se répète (pas seulement un rendu) est extrait en
  composant réutilisable. **Wrapping des composants externes** (ex.
  shadcn/ui) dans une couche interne, jamais importés directement dans une
  page — détail et justification dans
  `17-pratiques-ingenierie.md#architecture-frontend`.

## 3. Écrans principaux {#ecrans-principaux}

| Écran | Rôle | Endpoints consommés |
|---|---|---|
| Connexion / inscription / mot de passe oublié | Authentification | `/auth/*` |
| Onboarding | Définition de la thématique, configuration du premier fournisseur LLM | `/me/theme`, `/credentials/llm` |
| Tableau de bord | Vue d'ensemble : dernier run, statut, contenu en attente de revue | `/runs`, `/articles`, `/social-posts` |
| Calendrier éditorial | Liste et gestion des `editorial_topics` | `/editorial-topics` |
| Revue humaine | Validation/édition/rejet d'un article et de ses posts sociaux | `/articles/{id}`, `/articles/{id}/review`, `/social-posts/{id}`, `/social-posts/{id}/review` |
| Détail article | Contenu, sources citées, version de prompt, fournisseur LLM utilisé | `/articles/{id}` |
| Statut de publication | Suivi de la publication par plateforme | `/social-posts/{id}/publication` |
| Performance | Agrégats d'engagement | `/metrics/summary`, `/social-posts/{id}/metrics` |
| Coûts LLM | Consommation et coût par période/fournisseur | `/llm-usage/summary` |
| Post-mortem | Journal des corrections (lecture) | `/corrections` |
| Paramètres | Gestion des credentials (LLM, LinkedIn, Twitter), fournisseur par défaut | `/credentials`, `/me/default-llm-provider` |

## 4. Parcours détaillés des écrans critiques {#parcours-detailles-des-ecrans-critiques}

Ces trois écrans concentrent l'essentiel du risque UX du produit — mal conçus,
ils cassent la confiance dans la boucle humaine ou découragent l'adoption dès
le premier usage. Ce qui suit décrit l'ordre d'attention voulu, pas une
maquette pixel-précise (l'identité graphique reste à définir séparément,
cf. #ce-qui-reste-volontairement-hors-de-ce-parcours).

### 4.1 Revue humaine {#revue-humaine-parcours}

C'est le seul endroit où l'utilisateur reprend la main sur l'IA — l'écran
doit installer la confiance avant de demander une décision.

1. **Point d'entrée** : le tableau de bord affiche un compteur visible
   ("2 contenus en attente de votre revue") qui mène directement ici — pas
   besoin de chercher où se passe la revue.
2. **Priorité de lecture** : le titre et un court extrait de l'article en
   haut, immédiatement lisibles — pas de métadonnées techniques (version de
   prompt, fournisseur LLM) en premier plan.
3. **Sources citées visibles mais secondaires** : une liste dépliable des
   signaux de veille utilisés, accessible sans quitter l'écran — construit la
   confiance avant validation, sans encombrer la lecture.
4. **Corps de l'article lisible en ligne**, largeur de lecture confortable —
   jamais besoin de télécharger un fichier pour évaluer le contenu.
5. **Trois actions toujours visibles** (ex. barre d'action fixe en bas ou
   panneau latéral) : Approuver / Éditer / Rejeter — poids visuel distinct
   (approuver = action primaire, rejeter = action destructive, éditer =
   neutre). Jamais noyées dans un menu secondaire.
6. **Mode édition** : la sauvegarde doit être libellée explicitement
   "Enregistrer et approuver" (pas juste "Enregistrer") — le comportement
   métier (édition = approbation implicite, cf.
   `05-revue-humaine.md#sequencement-et-effets-des-actions`) doit être
   communiqué dans le libellé du bouton, pas laissé implicite à l'écran.
7. **Enchaînement vers les posts sociaux** : après l'action sur l'article,
   transition vers la revue des posts LinkedIn puis Twitter — un indicateur
   de progression simple ("Article ✓ → LinkedIn → Twitter") situe
   l'utilisateur dans la séquence.
8. **Cascade de rejet rendue visible** : si l'article est rejeté, l'écran
   affiche immédiatement que les posts sociaux dérivés sont automatiquement
   rejetés (pas d'action supplémentaire à faire, pas d'écran vide
   déroutant).
9. **Informations techniques en retrait** : fournisseur LLM utilisé, version
   de prompt — dans un panneau secondaire repliable, jamais au même niveau
   d'attention que le contenu à évaluer.

### 4.2 Onboarding {#onboarding-parcours}

Un enchaînement en étapes courtes plutôt qu'un formulaire unique — chaque
étape correspond à une décision distincte (thématique, fournisseur LLM,
credential, réseaux sociaux).

1. **Étape 1 — Thématique** : une phrase d'explication du produit, puis un
   champ texte avec exemple en placeholder (ex. "L'IA et son adoption en
   entreprise").
2. **Étape 2 — Fournisseur LLM** : choix visuel entre les fournisseurs
   disponibles, puis saisie de la clé API avec **retour de validation
   immédiat** (chargement → succès/échec) avant de pouvoir continuer — éviter
   de découvrir un credential invalide seulement au premier run raté.
3. **Étape 3 — Réseaux sociaux (optionnelle, clairement marquée comme telle)**
   : connexion LinkedIn/Twitter maintenant, ou plus tard depuis les
   paramètres — ne pas bloquer un utilisateur qui veut d'abord tester la
   génération avant de connecter ses comptes publics.
4. **Écran de confirmation** : reformule ce qui va se passer ensuite ("Votre
   premier article sera généré le [jour]. Vous pourrez le relire avant toute
   publication.") — fixe l'attente sur la boucle de revue dès le départ, pour
   éviter toute inquiétude sur une publication automatique non désirée.

### 4.3 Tableau de bord {#tableau-de-bord-parcours}

1. **Au-dessus de la ligne de flottaison** : statut du run le plus récent
   (`waiting_review`/`running`/`completed`) avec un appel à l'action direct si
   une revue est en attente — c'est l'information la plus actionnable, elle
   prime sur tout le reste.
2. **Niveau secondaire** : calendrier éditorial (sujets à venir/traités),
   historique des runs.
3. **Niveau tertiaire** : aperçu synthétique de performance (engagement de la
   semaine) et de coût LLM — modules plus petits, qui ne doivent jamais faire
   concurrence visuelle à l'appel à l'action de revue.
4. **État vide (avant le premier run)** : message d'accueil expliquant que le
   premier run se déclenchera automatiquement, avec un bouton de
   déclenchement manuel (`POST /runs/trigger`, dans la limite du quota déjà
   défini en `16-securite-transverse.md#synthese-des-risques-et-mitigations`).

### 4.4 Ce qui reste volontairement hors de ce parcours {#ce-qui-reste-volontairement-hors-de-ce-parcours}

L'identité graphique (couleurs, typographie, ton visuel) n'est pas traitée
ici — l'architecture CSS centralisée
(`17-pratiques-ingenierie.md#css-centralise`) permet de l'appliquer après
coup sans remettre en cause cet agencement fonctionnel.

## 5. Notifications {#notifications}

Un mécanisme de notification (email, canal à préciser lors de
l'implémentation) informe l'utilisateur lorsqu'un contenu passe en
`waiting_review` (cf. `05-revue-humaine.md#declenchement`) — le choix du fournisseur
d'envoi d'email (ex. service transactionnel tiers) n'est pas tranché dans ces
specs et doit être précisé lors du développement.

## 6. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`11-backend-api.md`** : unique point d'accès aux données et actions.
- **`13-auth-multi-tenant.md`** : écrans de connexion/session, gestion des
  cookies.
- **`14-configuration-secrets.md`** : écrans de gestion des credentials
  (jamais la valeur du secret affichée, uniquement son statut).
- **`05-revue-humaine.md`** : écran de gate, le plus structurant du frontend.

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Application mobile ou notifications push (au-delà de l'email).
- Tableau de bord avancé (comparaison de performance par angle, export de
  données).
- Interface d'administration pour la gestion des `prompt_versions`, une fois
  le rôle `admin` introduit (cf. `03-generation-article.md#evolution-future-hors-v1`).
