# Meta — Règles et bonnes pratiques pour l'écriture de specs

Ce fichier capitalise les apprentissages issus de sessions de rédaction de specs,
pour être réutilisé comme contexte lors de futurs projets. Il est mis à jour au
fil de l'eau (pas seulement en fin de session), à chaque fois qu'un apprentissage
réutilisable émerge — erreur corrigée, arbitrage structurant, pattern qui a bien
fonctionné. Chaque mise à jour est signalée explicitement à l'utilisateur.

---

## 1. Process d'élaboration

### 1.1 Valider la structure avant le contenu
Ne jamais rédiger un jeu de specs complet d'un coup. Séquence qui fonctionne :
1. Valider la **liste des composants** (nom, granularité, ordre) avant d'écrire
   quoi que ce soit en détail.
2. Écrire un **`index.md`** qui fixe la vue d'ensemble, le flux, le stack, et la
   liste des composants avec liens.
3. Rédiger les fichiers composants **un par un**, en aller-retour, jamais tous en
   parallèle — chaque fichier doit être validé (ou au moins lu) avant d'attaquer
   le suivant, sinon les incohérences se propagent avant d'être détectées.

### 1.2 Ordonner les composants par dépendance, pas par ordre logique métier
Le composant qui structure le plus les autres (typiquement le schéma de données)
doit être écrit en premier, même s'il n'est pas "la première étape" du système
dans son déroulé fonctionnel. Documenter cet ordre explicitement dans `index.md`
(section "ordre de lecture / d'implémentation recommandé").

### 1.3 Poser des questions fermées pour trancher les arbitrages structurants
Pour les décisions à fort impact (stockage mono/multi-base, niveau
d'automatisation d'une publication, choix de langage backend), poser des
questions à choix limité (2-4 options) plutôt que des questions ouvertes.
Ça accélère la prise de décision et évite les allers-retours de clarification.
Réserver les questions ouvertes aux points où le compromis dépend d'un contexte
que seul l'utilisateur connaît (préférences personnelles, contraintes
organisationnelles).

### 1.4 Ne pas basculer trop tôt vers un outil d'exécution (ex. Claude Code)
Tant qu'on est en phase de calibrage/arbitrage (choix d'architecture, de stack,
de périmètre), rester dans un mode conversationnel interactif est plus efficace
qu'un outil agentique autonome — l'itération rapide et la discussion priment sur
l'exécution. Basculer vers un outil d'exécution seulement une fois le jeu de
specs stabilisé et validé.

---

## 2. Structure documentaire

### 2.1 Un index comme source de vérité unique
`index.md` doit contenir : l'objectif du système, les principes directeurs, un
schéma de flux, le tableau de stack technique, la liste des composants avec
liens, et l'ordre de lecture recommandé. C'est le seul fichier que quelqu'un
découvrant le projet doit avoir besoin de lire en premier pour comprendre le
système dans son ensemble.

### 2.2 Un fichier composant = un rôle, ses principes, son détail, ses interfaces
Chaque fichier composant suit une structure homogène :
1. Rôle (une ou deux phrases)
2. Principes / périmètre (ce qui est en v1, ce qui ne l'est pas)
3. Détail fonctionnel/technique
4. Interfaces explicites avec les autres composants (qui produit quoi, qui
   consomme quoi)
5. Évolutions futures notées explicitement, pour ne pas les perdre sans pour
   autant les traiter maintenant

### 2.3 Centraliser tout ce qui est partagé entre composants
Les enums, statuts, noms de tables/champs utilisés par plusieurs composants
doivent être définis **une seule fois**, dans le composant le plus fondamental
(typiquement le stockage), et référencés à l'identique ailleurs — jamais
redéfinis localement, même en apparence équivalents.

### 2.4 Journal de cohérence séparé (`coherence-log.md`)
Tenir un journal dédié qui trace : les vérifications de cohérence effectuées, les
incohérences trouvées et corrigées, les points ouverts nécessitant un arbitrage
utilisateur, et les points de vigilance à surveiller pour les fichiers à venir.
Ce journal a une valeur propre : il documente la rigueur appliquée et sert de
checklist vivante.

### 2.5 Référencer par ancre stable (nom, slug), jamais par numéro de section
Un numéro de section (`§4`, `§5.5`) est une adresse qui change dès qu'une
section est insérée avant lui — et sur un corpus de specs qui évolue par
itérations (ajout de tables, de sous-sections), ce genre d'insertion est la
norme, pas l'exception. Deux alternatives stables, à préférer systématiquement
aux numéros dans toute référence croisée :
- **Référencer par le nom de l'objet lui-même** quand la cible est une entité
  nommée (table, champ, endpoint) : citer `` `audit_log` `` plutôt que `§5.5`
  d'un fichier de schéma. Le nom ne bouge jamais, contrairement à sa position.
- **Assigner une ancre Markdown explicite** aux sections conceptuelles dès leur
  création (ex. `## 4. Cycle de vie du credential {#credential-lifecycle}`),
  et référencer via `fichier.md#credential-lifecycle` plutôt que `fichier.md
  §4`. Le slug reste valide même si une section est insérée avant elle et
  décale tous les numéros suivants.

Les numéros de section restent utiles comme table des matières visuelle pour
un lecteur humain, mais ne doivent jamais être le seul identifiant utilisé
dans une référence croisée destinée à être maintenue dans le temps. Ce choix
architectural, pris dès le départ, évite une classe entière d'erreurs
observée à plusieurs reprises sur ce projet : chaque insertion de table dans
le schéma de stockage a nécessité de retrouver et corriger toutes les
références numérotées pointant vers les tables suivantes, dans tous les
fichiers du corpus — un coût récurrent et évitable.

---

## 3. Rigueur technique et cohérence

### 3.1 Relecture systématique après toute édition, pas seulement à la création
Une modification d'un fichier existant (même mineure, comme une reformulation)
peut introduire une incohérence ailleurs dans le même fichier ou dans les
fichiers qui en dépendent. Après toute édition :
- Rechercher (`grep`) les mentions de l'élément modifié dans l'ensemble du
  dossier de specs, pas seulement dans le fichier édité.
- Vérifier que la numérotation des sections reste continue, sans trou ni
  doublon, après toute insertion/suppression de section — un simple
  `grep -n "^## "` ou `"^### "` suffit à le détecter rapidement.

### 3.2 Un remplacement de texte peut effacer plus que prévu
Lors d'un remplacement de bloc de texte (`old_str`/`new_str`), vérifier
explicitement que le nouveau contenu ne fait pas disparaître un élément
structurant qui n'était pas censé être touché (ex. un titre de section adjacent).
Toujours relire le fichier après l'édition, pas seulement faire confiance au
diff apparent.

### 3.3 Dériver les conventions de nommage des enums existants plutôt que d'en
inventer de nouvelles
Quand un nouveau composant a besoin d'un identifiant qui recoupe une notion déjà
modélisée ailleurs (ex. un `purpose` de credential qui recoupe un `provider` LLM
déjà défini en enum), formuler une convention dérivable (`llm_<provider>`) plutôt
que d'introduire une nomenclature indépendante — ça évite la dérive silencieuse
entre deux vocabulaires qui désignent la même chose.

### 3.4 Toute décision d'architecture a une justification qui doit rester lisible
Ne pas se contenter d'écrire *quoi* faire ; documenter *pourquoi* (ex. "base
unique avec `user_id` plutôt qu'une base par utilisateur, pour permettre une
migration vers Postgres sans réécriture du schéma"). Utile pour l'onboarding
futur et pour éviter qu'une décision structurante soit remise en cause sans
connaître le compromis qu'elle réglait.

---

### 3.5 Le grep de cohérence ne détecte pas les omissions par rapport aux
exigences amont
Une vérification croisée par recherche textuelle (`grep`) entre fichiers de
specs détecte bien les **contradictions** (deux fichiers qui se disent des
choses différentes), mais pas les **omissions silencieuses** — un besoin
exprimé tôt dans la conversation (ex. lors du brainstorm initial) qui ne s'est
simplement jamais retrouvé traduit dans un composant détaillé plus tard. Ce type
d'écart n'est repérable qu'en confrontant explicitement chaque fichier composant
aux exigences d'origine, pas seulement aux autres fichiers de specs déjà écrits.
Bonnes pratiques pour limiter ce risque :
- Reformuler périodiquement une checklist des besoins exprimés en début de
  session, et la confronter à la couverture réelle des composants rédigés —
  pas seulement se fier à la cohérence interne entre fichiers.
- Accueillir ce type de signalement venant de l'utilisateur comme un vrai
  révélateur de méthode (pas seulement une correction ponctuelle) : documenter
  la cause racine (où l'exigence a été perdue, pourquoi la relecture croisée ne
  l'a pas attrapée), pas seulement corriger le symptôme.

**Variante de ce piège : un principe énoncé sans son mécanisme concret.** Une
phrase du type "toute évolution crée une nouvelle version" est correcte mais
inutilisable pour l'implémentation tant qu'elle ne dit pas *qui* déclenche
cette création, *par quel canal* (endpoint ? fichier ? commande ?), et *avec
quelles garanties* (transaction, rollout progressif). Ce genre de trou n'est
révélé ni par un grep de contradiction, ni par une vérification de
numérotation — seule une question du type "comment cela se produit-il
concrètement, techniquement, dans le système ?" posée sur chaque affirmation
de principe le fait apparaître. Lors d'une relecture volontaire de fin de
composant, appliquer ce test systématiquement sur les phrases qui décrivent un
comportement sans préciser le mécanisme qui le réalise.

### 3.6 Fixer explicitement la convention de langue, et la vérifier comme un
critère de relecture à part entière
Sur un projet mené dans une langue donnée (ici le français) mais dont le code
sera en anglais (convention quasi universelle), une règle implicite s'installe
vite mais reste invisible tant qu'elle n'est pas écrite : **identifiants
techniques (tables, champs, routes d'API, noms de fonctions) en anglais,
valeurs métier/enum en langue locale** si elles reflètent un vocabulaire propre
au métier plutôt qu'une structure de code (ex. `correction_type` avec des
valeurs comme `ton`, `fait_errone` reste légitimement en français). Cette
convention doit être :
- énoncée explicitement dans le fichier de fondation (ex. `index.md` ou un
  fichier de conventions dédié), pas seulement respectée intuitivement ;
- ajoutée comme un axe de vérification systématique lors des relectures
  croisées, au même titre que la cohérence des enums ou de la numérotation —
  elle ne se détecte pas par un grep de contradiction (un champ en français
  n'est pas *incohérent* avec lui-même ailleurs), donc un oubli peut survivre
  longtemps sans être détecté par la méthode de relecture croisée standard.

**Nuance importante, tranchée en pratique sur ce projet** : deux cas se
présentent, à ne pas traiter de la même façon par défaut :
- un **identifiant composé qui mélange une racine française et un suffixe
  anglais dans un seul token** (ex. `veille_signals`) est un vrai problème de
  cohérence, à corriger systématiquement ;
- une **valeur de champ entièrement dans une langue** (ex.
  `component = 'veille'`) n'est pas intrinsèquement fautive au regard de la
  convention "valeurs métier en langue locale" — mais si le projet vise une
  base de code 100% anglophone (choix explicite possible de l'utilisateur),
  même ces valeurs entièrement françaises doivent être anglicisées, y compris
  quand elles font référence au nom d'un composant déjà utilisé en français
  ailleurs dans la documentation (fichiers, sections). Dans ce cas, documenter
  une **table de correspondance explicite** entre le nom de fichier composant
  (qui peut rester dans la langue du projet côté documentation) et la valeur
  technique anglaise utilisée en base — pour qu'aucun des deux noms ne soit
  perdu de vue lors de l'implémentation.

### 3.7 Toujours nommer explicitement le fichier cible dans une référence
croisée, jamais "ce fichier"/"ci-dessus" en contexte ambigu
Dans un fichier qui décrit à la fois ses propres sections et des éléments
définis ailleurs, une formulation du type "cf. §4 de ce fichier" devient
ambiguë dès que le paragraphe environnant parle aussi d'un autre fichier — le
lecteur (ou l'assistant en relecture automatisée) ne peut pas trancher sans
relire le contexte complet. Toujours écrire "`nom-du-fichier.md` §X" en toutes
lettres, y compris quand la référence semble évidente au moment de la
rédaction.

### 3.9 Pour un composant transverse issu d'une revue thématique, écrire dans
le bon ordre : synthèse d'abord, détail dans les fichiers propriétaires,
transverse en dernier
Quand une revue dédiée (sécurité, performance, accessibilité...) fait
émerger des correctifs qui touchent plusieurs fichiers existants **et**
justifie un nouveau composant transverse pour la vue d'ensemble, l'ordre
d'écriture compte pour éviter la duplication :
1. Décider, pour chaque finding, quel fichier existant est le propriétaire
   naturel du détail (généralement celui où le mécanisme s'implémente).
2. Patcher ces fichiers avec le détail réel.
3. Écrire le composant transverse en dernier, comme une **synthèse** (table
   risque/mitigation/pointeur), pas comme une nouvelle rédaction complète du
   détail — le risque, sinon, est d'écrire le détail deux fois et de devoir
   dédoublonner après coup (ce qui casse aussi les références croisées déjà
   posées, cf. `coherence-log.md`, entrée "Dédoublonnage de
   16-securite-transverse.md").
4. Ne garder dans le composant transverse, en detail complet, que ce qui n'a
   vraiment aucun propriétaire naturel unique.

## 4. Anticipation et évolutivité

### 4.1 Prévoir l'abstraction, pas l'implémentation, pour les points de variabilité
identifiée mais non urgente
Quand l'utilisateur signale qu'un point pourrait évoluer (ex. changer de
fournisseur LLM), la bonne réponse n'est pas de tout implémenter dès v1, mais de
garantir que l'**interface** est abstraite dès le départ (ex. contrat commun
d'appel LLM), même si un seul fournisseur est branché initialement. Documenter
explicitement ce choix comme principe directeur dans `index.md`.

### 4.2 Distinguer explicitement le périmètre v1 des évolutions futures
Chaque fichier composant qui touche un point de restriction volontaire (ex.
thématique restreinte au tech en v1) doit le dire explicitement, avec la
justification de la restriction et la trajectoire d'évolution envisagée — plutôt
que de laisser le lecteur supposer que c'est une limite définitive.

### 4.3 Les décisions de scalabilité/infrastructure se prennent tôt, pas en
cours de route
Certains choix (mono-base vs base par tenant, langage backend, plateforme de
déploiement) sont coûteux à changer une fois le schéma ou le code écrit. Les
trancher explicitement avant de rédiger le détail des composants qui en
dépendent, même si ça ralentit un peu la phase de cadrage.

---

### 3.8 Une relecture croisée générique ne couvre pas les axes spécialisés
(sécurité, performance, accessibilité...)
La discipline de relecture croisée (cohérence de nommage, numérotation,
enums, complétude des mécanismes) protège contre un type de défaut précis :
l'incohérence interne entre fichiers. Elle ne protège **pas** contre des
classes de risques qui demandent une grille de lecture dédiée — la sécurité
en particulier (injection, CSRF, fraude, protection des données), mais aussi
potentiellement la performance, l'accessibilité, ou la conformité
réglementaire selon le projet. Ces axes ne remontent pas "gratuitement" d'une
relecture générique, aussi rigoureuse soit-elle. **Conséquence pratique** :
prévoir, une fois le corpus de specs fonctionnellement complet, une passe de
relecture dédiée par axe transverse important (a minima la sécurité), avec sa
propre grille de risques à vérifier systématiquement (ex. pour la sécurité :
injection, CSRF, fuite de données cross-tenant, fraude/abus de coût,
protection des données personnelles, gestion des secrets) — plutôt que
d'espérer que ces risques soient couverts incidemment par les relectures de
cohérence générale.

## 5. Interaction avec l'utilisateur

### 5.1 Toujours livrer un artefact vérifiable, pas seulement une description
Pour des specs, préférer des fichiers réels (`.md`) que l'utilisateur peut
relire, versionner, déposer dans un repo — plutôt que des réponses uniquement
conversationnelles qui se perdent dans l'historique du chat.

### 5.2 Signaler les corrections plutôt que de les faire silencieusement
Quand une incohérence est détectée et corrigée pendant la rédaction (y compris
une erreur de l'assistant lui-même), la signaler explicitement à l'utilisateur
plutôt que de livrer un fichier "propre" sans mentionner ce qui a été corrigé.
Ça construit la confiance dans la rigueur du processus davantage qu'une façade
sans erreur apparente.

### 5.3 Proposer un ordre, mais laisser l'utilisateur trancher les priorités
Toujours proposer une suite logique (prochain composant à rédiger) en fin de
réponse, mais rester ouvert à ce que l'utilisateur réordonne — certains
arbitrages (ex. stack technique, plateforme de déploiement) ont un impact qui
dépasse le composant en cours et méritent d'être posés avant de continuer.
