# Journal de cohérence des specs

Ce fichier trace les vérifications de cohérence effectuées au fil de la rédaction du
jeu de specs, ainsi que les incohérences détectées et corrigées (ou signalées pour
arbitrage). Objectif : garantir que la terminologie, les contrats entre composants et
le schéma de données restent alignés au fur et à mesure que les fichiers s'ajoutent.

## Comment ce journal est utilisé

- Une entrée par vérification, la plus récente en haut.
- Chaque entrée précise : la date/le déclencheur, les fichiers concernés, ce qui a été
  vérifié, ce qui a été trouvé, et l'action prise (corrigé / signalé pour arbitrage /
  aucune incohérence trouvée).
- Les points **signalés pour arbitrage** restent ouverts tant qu'ils n'ont pas été
  tranchés explicitement ; ils sont listés en fin de fichier dans une section
  "Points ouverts".

---

## Entrées

### 2026-08-16 — Retour utilisateur post-jalon 10 : qualité de génération en local

**Déclencheur** : premier test manuel d'un run de génération après le
merge du jalon 10. Deux remarques : article jugé trop court, sans structure
imposée ; texte produit sans accents (faute de français).

**Diagnostic** : le texte observé n'était pas produit par le vrai LLM.
Depuis le jalon 10 (`app/services/dispatch_fixtures.py`), `dispatch()`
bascule automatiquement sur des doublures dès que `Settings.allows_test_doubles`
est vrai — vrai pour `local`, `ci` et `test` — donc *tout* run déclenché en
développement local (LLM **et** recherche web) utilise des données factices,
jamais un vrai appel. Les accents manquants venaient d'un texte de fixture
mal saisi (`_CANNED_ARTICLE_BODY` et consorts), sans rapport avec le vrai
prompt de production (`prompts/article_generation/v1.md`), déjà
correctement accentué. La brièveté venait du même fichier de fixture, choisi
volontairement court pour les besoins des tests E2E.

**Décision 1 — deux flags d'échappement indépendants** (arbitrage
utilisateur) : `Settings.force_real_llm` / `force_real_search`
(`app/config.py`), tous deux `False` par défaut, tous deux restreints à
`app_env == "local"` (jamais honorés en `ci`/`test`, même positionnés par
erreur — préserve `17-pratiques-ingenierie.md#interface-llm-mockable`).
Deux flags séparés plutôt qu'un seul global : le LLM facture la clé
personnelle de l'utilisateur à un coût par appel nettement supérieur à celui
d'une requête de recherche (clé d'infrastructure quasi gratuite,
`web_search_api_key`) — pas de raison de les coupler.

**Décision 2 — longueur minimale et structure imposée, au niveau du
prompt** : `03-generation-article.md#contrat-de-sortie` ne spécifie aucune
contrainte de longueur ni de plan — écart réel, comblé par une nouvelle
version de prompt (`prompts/article_generation/v2.md`, changelog détaillé
dans le fichier) plutôt que par une modification du contrat de sortie
schéma : la longueur et le plan sont des propriétés du **contenu produit**,
pas de la forme du contrat `articles` — le mécanisme de versionnement de
prompt (`#cycle-de-vie-des-versions-de-prompt`) est déjà l'endroit prévu
pour faire évoluer ce type d'exigence. Seedée `is_active = false`
(migration `0008`), activée manuellement en local via la commande CLI pour
validation.

**Décision 3 — pas de validation déterministe de longueur en code** :
envisagée puis écartée. Un rejet programmatique en dessous d'un seuil de
mots ferait échouer le run (`ArticleParsingError`) après un appel déjà
facturé, sur un contenu non déterministe dont la qualité — donc la
pertinence d'un seuil dur — est explicitement hors du périmètre du TDD
(`17-pratiques-ingenierie.md#perimetre-realiste-du-tdd`) et déjà couverte
par la revue humaine (`05-revue-humaine.md`), qui reste le filet de
sécurité voulu par la spec pour ce type de jugement. L'instruction de
longueur minimale dans le prompt reste donc une consigne, pas une
contrainte vérifiée.

### 2026-08-11 — Jalon 10 : frontend web

**Déclencheur** : implémentation de `12-frontend-web.md` — les 11 écrans,
avec le soin décrit en `#parcours-detailles-des-ecrans-critiques` pour
l'onboarding, la revue humaine et le tableau de bord, plus la suite E2E
Playwright sur les 3 parcours critiques.

**Même origine, routage par chemin (arbitrage utilisateur)** :
`15-deploiement.md#composants-d-infrastructure-scaleway` laissait ouvert
« frontend servi séparément du backend ou via le même container ».
Soumis à l'utilisateur avant d'écrire la première ligne de frontend, la
contrainte dure étant `13-auth-multi-tenant.md#connexion` (`SameSite=Strict`,
déjà auditée au jalon 2) : des origines séparées auraient forcé un
assouplissement de cette politique. Choix retenu : un seul domaine public en
production (frontend sur `/`, backend sur `/api`), `next.config.ts` proxyant
`/api/*` vers le backend en développement (`rewrites()`), aucun middleware
CORS, aucune modification de la politique de cookie déjà auditée.

**Chargement de données exclusivement côté client** (Client Components,
jamais Server Components/Server Actions) : évite la complexité de retransmettre
manuellement les cookies entre `fetch` côté Node et le pot de cookies du
navigateur — un Server Component ne peut pas nativement lire un cookie
`httpOnly` comme le `fetch` du navigateur le fait. `src/proxy.ts` fait une
garde grossière avant rendu (présence du cookie `access_token` uniquement,
jamais de décodage/vérification du JWT — dupliquerait la logique métier du
backend, interdit par `12-frontend-web.md#principes`) ; `(app)/layout.tsx`
gère le cas fin (cookie invalide/expiré) et la redirection d'onboarding.

**Callback OAuth transformé en redirection HTML plutôt qu'en JSON brut**
(corrigé directement, sans arbitrage — mécanique, sans ambiguïté de
conception) : `GET /credentials/oauth/{platform}/callback` est atteint par
une redirection pleine page du navigateur depuis la plateforme sociale,
jamais par un appel `fetch` du frontend — renvoyer du JSON aurait affiché un
blob brut à l'utilisateur. Ajout de `Settings.frontend_base_url`
(`app/config.py`) et changement de `CredentialResponse` (200) vers
`RedirectResponse` (303) vers `{frontend_base_url}/settings?oauth_connected={platform}`.
4 tests backend existants mis à jour (`follow_redirects=False`, la cible de
redirection n'étant pas montée sur le transport `TestClient`).

**`ArticleResponse` étendue avec `sources` (arbitrage utilisateur)** :
`12-frontend-web.md#revue-humaine-parcours` (point 3) et l'écran « Détail
article » exigent explicitement l'affichage des « sources citées », que
`ArticleResponse` n'exposait jamais depuis le jalon 3. Écart de contrat plus
consequent que le précédent (changement de schéma OpenAPI, plusieurs formes
d'implémentation possibles) → soumis à l'utilisateur. Option retenue : un
champ `sources: list[{id, url, title}]` peuplé par une jointure
`article_sources` → `monitoring_signals` dans les routes `/articles`
existantes, pas de nouvel endpoint. Types frontend régénérés en
conséquence ; tests d'isolation dédiés ajoutés (source d'un article d'un
autre utilisateur jamais retournée).

**`SynchronousJobDispatcher.dispatch()` rendu substituable (arbitrage
utilisateur)** : en écrivant la suite E2E Playwright, constat que `dispatch()`
construisait `TavilyWebSearchClient` et `AnthropicLLMClient` en dur, sans
point de substitution — à la différence de `get_social_publisher_client`,
`get_llm_key_validator`, `get_secret_store`, `get_oauth_client`, qui basculent
tous automatiquement sur une doublure dès que `Settings.allows_test_doubles`
est vrai. Conséquence concrète : même un développeur en `APP_ENV=local` ne
pouvait pas déclencher un run sans détenir une vraie clé Tavily et une vraie
clé Anthropic, et Playwright n'avait aucun moyen d'obtenir un article/des
posts à revoir sans appel réseau réel
(`17-pratiques-ingenierie.md#interface-llm-mockable`). Deux options
soumises : rendre `dispatch()` substituable (même patron que le reste du
projet, corrige aussi l'ergonomie de dev local) vs. semer directement les
tables `Run`/`Article`/`SocialPost` en base sans jamais exécuter le vrai
pipeline. Retenu : le premier — `app/services/dispatch_fixtures.py` ajoute
`get_run_search_client`/`get_run_provider_resolver`, deux dépendances
FastAPI qui basculent sur une doublure hors production, avec des complétions
LLM programmées dans l'ordre exact des appels d'un run neuf (proposition
d'angles, article, LinkedIn, Twitter — l'URL citée par l'article correspond
au premier résultat de recherche canonique, pour que `article_sources` soit
peuplée comme en production). `SynchronousJobDispatcher` reçoit désormais
`search_client`/`resolve_provider` en champs, plus jamais construits en dur.
Comportement de production inchangé (`get_job_dispatcher` sert toujours les
implémentations réelles hors `allows_test_doubles`) ; suite pytest existante
non affectée (`RecordingJobDispatcher` remplace `get_job_dispatcher` en bloc
dans `tests/conftest.py`, ses sous-dépendances ne sont jamais résolues).

**Suite E2E Playwright** (`frontend/playwright.config.ts`,
`frontend/e2e/`) : les 3 parcours critiques tournent contre un backend et un
frontend réels, tous deux démarrés par Playwright (`webServer`), jamais
contre un mock HTTP — la base `app_e2e` est réinitialisée (drop/create/migrate)
**dans la même commande shell** que `uvicorn`, pas dans un `globalSetup`
séparé, pour éliminer toute course entre réinitialisation et premier appel
accepté par le serveur (`backend/scripts/reset_e2e_database.py`). Les
préconditions (compte, thématique, credentials, déclenchement de run) sont
seedées par appels API directs (`e2e/support/api.ts`, via `context.request`
pour partager le cookie de session avec les pages du test) — seuls les
parcours eux-mêmes (onboarding, séquence de revue, publication) sont pilotés
par l'interface, cohérent avec le principe « pas un test par écran ».

**CI étendue** (`.github/workflows/ci.yml`) : job `frontend` (lint,
format:check, typecheck, build — précédés d'une régénération des types
depuis le contrat OpenAPI, pour que `typecheck` échoue si le contrat backend
a bougé sans que le frontend suive) et job `e2e` (service PostgreSQL, les
deux toolchains, `npx playwright install --with-deps chromium`,
`npm run test:e2e`, rapport publié en artefact en cas d'échec).

**Audit de sécurité (`security-auditor`, obligatoire — premier jalon exposant
une surface frontend complète, et premier point de substitution nouveau sur
un chemin de production depuis le jalon 9) : 0 critique, 4 importants,
7 mineurs. 6 corrigés avant de considérer le jalon terminé, 5 assumés et
documentés ci-dessous (2 importants, 3 mineurs) :**

1. **Open redirect via `?next=` après connexion (important, corrigé).**
   `(auth)/login/page.tsx` redirigeait vers `searchParams.get("next")` sans
   validation — `?next=https://evil.tld` renvoyait l'utilisateur chez un
   attaquant juste après une authentification réussie sur le domaine
   légitime. Corrigé par `safeInternalPath()` (`lib/utils.ts`) : seul un
   chemin commençant par `/` et jamais par `//` ni `/\` (écritures
   protocole-relatives) est accepté, sinon repli sur `/`.
2. **`Settings.app_env` par défaut `"local"` : les doublures de
   développement basculaient *fail open* sur une variable oubliée
   (important, corrigé).** Le défaut permissif préexistait, mais ce jalon en
   élargit la portée : le nouveau point de substitution de `dispatch()`
   (constat 4 plus haut) en dépend aussi désormais — un déploiement qui
   oublie `APP_ENV` servirait silencieusement des articles entièrement
   fictifs plutôt que de vrais appels LLM, sans aucune erreur visible.
   Défaut retiré (`app/config.py`), `APP_ENV` documentée comme obligatoire
   dans `.env.example`.
3. **Interpolation non échappée du nom de base dans le DDL de
   `reset_e2e_database.py` (mineur, corrigé).** Le garde-fou `endswith("_e2e")`
   n'empêchait pas un nom contenant un guillemet double de sortir de
   l'identifiant SQL. Un identifiant ne pouvant pas être paramétré,
   remplacé par une validation stricte par motif fermé
   (`^[a-zA-Z_][a-zA-Z0-9_]*_e2e$`) avant toute interpolation.
4. **`JWT_SECRET` de CI publiquement connu, absent de
   `FORBIDDEN_JWT_SECRETS` (mineur, corrigé).** Incohérence avec les deux
   valeurs de `.env.example`, déjà bloquées par ce garde-fou. L'ancienne
   valeur ajoutée à `FORBIDDEN_JWT_SECRETS` (elle est désormais publique via
   l'historique Git, au même titre que les deux autres) ; `.github/workflows/ci.yml`
   migré vers une nouvelle valeur pour ne pas se bloquer lui-même.
5. **Clé API LLM non effacée de l'état du composant d'onboarding après
   création du credential (mineur, corrigé).** `onboarding/page.tsx`
   n'appelait pas `setApiKey("")` en cas de succès, contrairement à
   `settings/page.tsx`. Aucun secret ne revenait de l'API ni n'était mis en
   cache — hygiène, pas une fuite exploitable — corrigé par symétrie avec
   `settings/page.tsx`.
6. **Aucun en-tête de sécurité servi par le frontend (mineur, corrigé
   partiellement).** `next.config.ts` ajoute désormais
   `X-Content-Type-Options: nosniff`, `Referrer-Policy:
   strict-origin-when-cross-origin` et `X-Frame-Options: DENY`. Une CSP
   complète est **volontairement remise au jalon de déploiement** : la poser
   à l'aveugle sur cette stack (styles/fonts inline de Tailwind et Base UI)
   risquerait de casser l'app silencieusement sans l'audit dédié que ça
   mérite.

**Points importants non corrigés, assumés et documentés :**

- **`redirect_uri` OAuth dérivé de `request.url_for()`, incompatible avec le
  proxy same-origin** (`app/routers/credentials.py:_oauth_redirect_uri`).
  Derrière le proxy, le backend ne connaît que son URL interne
  (`http://localhost:8000/...`) alors que l'URL réellement atteignable par
  le navigateur passe par `/api/...` sur l'origine publique. Sans impact
  aujourd'hui : `StubOAuthClient` (seul client existant, `allows_test_doubles`)
  ignore complètement `redirect_uri`. Impact réel différé à l'adaptateur OAuth
  réel (LinkedIn/Twitter), qui n'existe pas encore et arrive au jalon de
  déploiement — même raisonnement que `frontend_base_url` (ajoutée dans ce
  jalon pour la redirection de *sortie*) : dériver `redirect_uri` d'une URL
  publique **configurée**, jamais des en-têtes de la requête, au moment où
  l'adaptateur réel sera écrit. Corriger l'aiguillage seul sans le
  fournisseur réel pour le vérifier serait spéculatif.
- **Quota anonyme mutualisé et IP d'audit inexploitables derrière le proxy
  same-origin** (`app/middleware.py:_identify`, `request.client.host` vaut
  l'adresse du process Next pour tout le trafic non authentifié).
  **Déjà anticipé et documenté avant ce jalon** : le commentaire de
  `middleware.py` (jalon 3) prévoyait précisément ce scénario derrière le
  load balancer Scaleway et posait déjà la bonne réserve — configurer
  `ProxyHeadersMiddleware` avec une liste explicite de proxys de confiance,
  jamais faire confiance à `X-Forwarded-For` sans elle, sous peine d'une
  évasion totale pire que le défaut actuel. Nuance apportée par ce jalon :
  la dégradation était jusqu'ici hypothétique (uniquement derrière le futur
  load balancer de production) ; le proxy Next same-origin la rend réelle
  dès le développement et la CI. Toujours assumé pour le jalon de
  déploiement, où le mécanisme de confiance pourra être conçu et testé
  contre la vraie topologie réseau — un correctif partiel ici serait, par la
  propre analyse déjà actée, pire que l'absence de correctif.

**Deux constats mineurs supplémentaires, non corrigés, sans action prévue à
ce stade** : l'absence d'appel à `POST /auth/refresh` côté frontend (la
session expire après 15 min malgré un refresh token de 30 jours —
*fail-closed*, donc dégradation d'usage plutôt que faille, un rafraîchissement
silencieux touchant l'authentification mériterait sa propre conception plutôt
qu'un ajout improvisé) ; le fait que le callback OAuth ne s'authentifie que
sur le `state` sans lien au cookie de session, ce que `SameSite=Strict`
empêche structurellement de renforcer (risque de rattachement de compte déjà
présent avant ce jalon, non introduit par lui — tracé ici comme risque
accepté plutôt que laissé implicite, un écran de confirmation après retour
sur `/settings` étant le seul renforcement réaliste identifié).

**Action** : 6 correctifs appliqués (open redirect, défaut `app_env`,
échappement DDL, secret CI, hygiène credential onboarding, en-têtes HTTP de
base), 2 points importants et 3 points mineurs assumés et documentés
ci-dessus. Suite de qualité complète rejouée après correctifs (ruff/mypy/pytest
298 passed ; lint/typecheck/build frontend clean ; suite E2E 4/4). CI
backend/frontend/E2E en place.

---

### 2026-08-05 — Jalon 9 : orchestration des jobs

**Déclencheur** : implémentation de `10-orchestration-jobs.md` — le job qui
séquence les composants 1 à 6 pour un utilisateur donné, et le mécanisme de
déclenchement partagé entre `POST /runs/trigger` et la reprise après revue.

**Reprise « existence d'artefact »**, pas confiance dans `current_step` seul,
pour les étapes 1, 3 et 4 : `monitoring_signals`/`articles`/`social_posts`
existants pour le run font foi, c'est la colonne « se termine par » de
`#sequencement-du-run-hebdomadaire` prise au pied de la lettre. Exception
assumée pour l'étape 2 (sélection de sujet) : `editorial_topics` ne porte pas
de `run_id`, donc aucun moyen d'observer après coup quel sujet avait été
sélectionné pour un run interrompu à cet endroit précis — une reprise à ce
point rejoue simplement la sélection, quitte à retenir un autre sujet.
Assumé comme « recommencer proprement » plutôt que reconstituer un état
imparfaitement observable, conformément à l'allocation explicite de
`#principes` (deuxième puce).

**Aucun mécanisme d'énumération hebdomadaire des utilisateurs dans le code
applicatif.** `#principes` dit « un job = un run = un utilisateur » ; le
« qui, quand » (quels utilisateurs sont dus cette semaine, fréquence du cron)
relève de `15-deploiement.md` (configuration du cron Scaleway), pas de ce
composant. `app/cli/run_generation_job.py` est donc paramétré par un seul
`user_id`, exactement ce que Scaleway invoquera une fois par utilisateur.

**Audit de sécurité (`security-auditor`, obligatoire — première fois qu'un
job traverse six composants pour un utilisateur donné, et second
consommateur du cycle de vie des credentials après le jalon 8) : 0 critique,
6 importants, 6 mineurs. Tous les importants corrigés avant de considérer le
jalon terminé, sauf un, assumé et documenté ci-dessous :**

1. **Contournement du quota de déclenchement manuel depuis les endpoints de
   revue.** Le dispatcher initial n'exposait qu'un `dispatch(user_id)` sans
   identité de run ; côté job, l'absence de run actif déclenchait la
   création d'un tout nouveau run — hors quota et hors garde d'onboarding —
   et un run différent de celui réellement revu pouvait être clos par
   erreur. Corrigé en scindant le point d'entrée en deux, jamais confondus :
   `run_weekly_job(user)` (étapes 1-4, ne touche jamais un run
   `waiting_review`) et `resume_after_review(user, run)` (étape 6 pour un run
   **précis**, fourni explicitement par l'endpoint de revue qui vient de
   vérifier `is_run_fully_reviewed` pour ce run). `JobDispatcher` reflète
   cette scission (`dispatch`/`resume`), tout comme les endpoints appelants.
2. **Aucun verrou sur la reprise d'un run actif.** `_get_or_create_active_run`
   verrouille désormais la ligne trouvée (`FOR UPDATE`) et protège la
   création contre une course via `uq_runs_one_active_per_user` — deux
   invocations concurrentes ne peuvent plus exécuter le même run en
   parallèle ni en créer deux.
3. **Retry de publication non discriminant.** La boucle de l'étape 6
   s'arrête désormais dès que le credential OAuth de la plateforme n'est
   plus `valid` (vérifié après chaque tentative infructueuse), plutôt que de
   rejouer jusqu'à 3 tentatives identiques dont l'issue est déjà connue.
4. **Endpoints de revue rendus indisponibles par une dépendance de
   publication.** `get_job_dispatcher` (FastAPI) ne construit plus le
   `publisher` *fail closed* à la résolution de la dépendance — seule
   `resume()` le fait, et uniquement au moment où elle est réellement
   invoquée. La très large majorité des revues (contenu encore `draft`
   après coup) ne déclenchent jamais cette résolution.
5. **Fin de run confiée à un appel best-effort, verrouillage possible.** Les
   endpoints de revue committent la revue **avant** d'appeler `resume()`, et
   catchent toute exception de cet appel : un échec de reprise ne fait plus
   jamais échouer la revue elle-même. Le run reste alors `waiting_review`
   sans reprise automatique — limite assumée, voir point non corrigé
   ci-dessous.
6. **`orchestration.py` ne revalidait l'appartenance d'aucun objet qu'elle
   manipule**, seul service du projet dans ce cas (jalons 6/7 : convention
   de vérification explicite dans chaque fonction prenant un `user`).
   `resume_after_review` vérifie désormais `run.user_id == user.id` avant
   toute action, cohérent avec le reste du projet.

**Point important non corrigé, assumé et documenté** : `SynchronousJobDispatcher`
exécute le job entier dans le thread de la requête HTTP qui l'a déclenché,
sans garde *fail closed* contrairement aux autres doublures de production
(`SocialPublisherClient`, `EngagementMetricsClient`, `OAuthClient`). Ce n'est
pas la même catégorie de risque : les autres doublures simulent une donnée
ou une intégration absente, celle-ci **exécute réellement le job**, juste
via un mécanisme différent (synchrone en process) de la cible finale
(Scaleway Serverless Jobs, asynchrone). La bloquer *fail closed* casserait
la fonctionnalité même que ce jalon livre. Le compromis reste documenté dans
`app/services/dispatcher.py` (risque d'épuisement du pool de connexions sous
plusieurs dispatches concurrents) : à corriger par l'implémentation Scaleway
réelle au jalon de déploiement, pas par une doublure supplémentaire ici.

**Mécanisme de secours pour un run bloqué en `waiting_review`** (conséquence
du point 5) : `app/cli/resume_run.py`, commande operateur qui rejoue
`resume_after_review` pour un `user_id`/`run_id` donnés une fois la cause de
l'échec initial corrigée. Pas d'automatisation (pas de cron de retry) en
v1 — au-delà du périmètre de ce jalon, et la fréquence attendue de ce cas
(échec du dispatcher lui-même, pas de la plateforme) est faible tant que le
dispatcher synchrone reste la seule implémentation.

**Action** : tous les correctifs applicables appliqués, tests dédiés ajoutés
(`tests/test_orchestration.py`, notamment la scission
`run_weekly_job`/`resume_after_review` et la garde d'appartenance).

---

### 2026-08-05 — Jalon 8 : mesure de performance + post-mortem

**Déclencheur** : implémentation de `07-mesure-performance.md` (le
post-mortem, `08-post-mortem.md`, était déjà entièrement couvert par
`GET /corrections`, livré au jalon 3 — rien à ajouter côté code, seule la
lecture de la spec restait à faire pour confirmer qu'aucun écart ne
s'était introduit depuis).

**Formule d'`engagement_rate` documentée dans le code, pas dans les specs**
(demande explicite de `07-mesure-performance.md#mecanique-de-collecte`, point 4,
pour rester ajustable sans migration) : interactions totales (likes +
commentaires + partages + clics, chaque champ absent compté comme zéro)
divisées par les impressions ; `None` si les impressions sont absentes ou
nulles — un taux calculé sur une base de zéro n'a pas de sens et fausserait
les moyennes du dashboard. Voir `app/services/metrics_collection.py:compute_engagement_rate`.

**Aucun adaptateur `EngagementMetricsClient` réel n'est branché**, même
raisonnement et même formulation que la décision prise au jalon 7 pour
`SocialPublisherClient` : aucune spec ne documente le format des API
d'engagement LinkedIn/Twitter, le brancher sur une hypothèse non vérifiée
reproduirait l'erreur déjà commise et corrigée au jalon 4. Seuls le
`Protocol` et des doubles de test existent
(`app/services/metrics_doubles.py`).

**`collect_metrics` ne crée aucun enregistrement en cas d'échec, contrairement
à `attempt_publication`.** `publications` porte `status`/`error_message`,
conçus pour représenter une tentative ratée qu'on peut retenter en place ;
`metrics` (`09-stockage.md` §5.17) n'a ni l'un ni l'autre — chaque ligne
n'existe que pour représenter un relevé réussi. Un échec de collecte est donc
simplement une exception propagée à l'appelant (l'orchestration retentera au
prochain point de collecte planifié, J+1 ou J+7), pas un enregistrement à
statut `failed`.

**Résolution/rafraîchissement de credential OAuth extrait de
`app/services/publication.py` vers `app/services/credentials.py`
(`call_platform_with_refresh`), en même temps que ce jalon.** La collecte de
métriques a besoin exactement de la même séquence que la publication
(résoudre un credential `valid`, l'utiliser, rafraîchir sur un 401/403,
expirer si le rafraîchissement échoue lui-même) — dupliquer cette logique
entre les deux services aurait exposé au risque qu'un futur correctif de
sécurité soit appliqué à l'un et oublié dans l'autre, le risque même que
l'audit du jalon 7 venait de traiter (H-2, B-2). `publication.AuthenticationError`
hérite maintenant aussi de `credentials.PlatformAuthenticationError` (type que
le helper partagé reconnaît) pour rester le type que les appelants et les
doubles de test continuent d'utiliser sans changement d'API.

**`app/routers/placeholders.py` supprimé.** Les 11 sections de
`11-backend-api.md#organisation-des-endpoints-par-domaine` sont maintenant
toutes implémentées (auth, profil, credentials, calendrier éditorial, runs,
articles, posts sociaux, revue, publication, mesure de performance,
post-mortem) — plus aucune route ne renvoyait `501`. Le test
`test_not_yet_implemented_routes_answer_501` (devenu sans objet) est retiré ;
`test_the_openapi_schema_covers_every_specified_endpoint` reste et continue
de vérifier la complétude du contrat.

**Audit de sécurité (`security-auditor`, obligatoire — nouveau chemin de
resolution/rafraichissement de credential partagé, nouveaux endpoints
exposant des données utilisateur agrégées) : 0 critique, 3 importants, 5
mineurs. Isolation multi-tenant et confidentialité des secrets jugées saines
sur le refactor lui-même (gardes d'appartenance du jalon 7 intactes,
agrégats correctement scopés) ; les trois importants portaient tous sur le
cycle de vie du credential partagé, tous corrigés avant de considérer le
jalon terminé :**

1. **L'expiration d'un credential (et son entrée `audit_log`) ne survivait
   pas au chemin d'erreur de `collect_metrics`.** `_expire_credential` ne
   faisait qu'un `flush` ; `attempt_publication` s'en accommodait (elle
   retourne toujours un objet, jamais une exception, donc l'appelant
   committe normalement), mais `collect_metrics` **propage** l'exception par
   conception (`metrics` n'a pas de colonne de statut) — un rollback déclenché
   par l'appelant sur cette exception effaçait le passage à `expired` et
   l'entrée d'audit. Corrigé : `_expire_credential` committe désormais
   explicitement, même raisonnement que `services/auth.py` et le reste du
   module (cf. `app/db.py:get_session`, qui documente cette règle).
2. **Un `except Exception` non discriminant autour de `oauth_client.refresh`
   traitait un aléa réseau exactement comme un refresh token mort**, et
   expirait le credential sur une simple panne transitoire. Corrigé : seule
   `PlatformAuthenticationError` (nouveau contrat explicite sur
   `OAuthClient.refresh`, `app/services/providers.py`) déclenche l'expiration ;
   toute autre exception se propage telle quelle, sans toucher au credential.
   `attempt_publication` a du gagner un filet `except Exception` qu'elle
   n'avait pas besoin d'avoir auparavant, pour continuer à toujours conclure
   sur un état terminal de `Publication` plutôt que de laisser échapper cette
   exception désormais non normalisée.
3. **Aucune sérialisation entre deux appels concurrents au même credential.**
   Le jalon 8 introduit le second consommateur de cette machinerie (publication
   + mesure de performance, potentiellement concurrents sur le même couple
   utilisateur/plateforme) ; sans verrou, les deux pouvaient rafraîchir le
   même refresh token et la seconde écriture écrasait la première — expirant
   un credential qui venait pourtant d'être rafraîchi avec succès. Corrigé :
   `resolve_valid_oauth_credential` verrouille la ligne (`FOR UPDATE`)
   jusqu'à la fin de la transaction.

Constats mineurs, tous corrigés : jeton non neutralisé dans les exceptions
du chemin métriques (la neutralisation vit désormais dans
`call_platform_with_refresh` lui-même, seul endroit qui connaît le jeton à
chaque étape — plus robuste que la dupliquer dans chaque appelant) ;
référence de secret retournée par `write` ignorée lors du rafraîchissement
(réécrite désormais) ; `refresh_token` écrasé par `None` quand la plateforme
n'en renvoie pas de nouveau (l'ancien est conservé) ; bornes `since`/`until`
naïves comparées à des colonnes `timestamptz` (normalisées en UTC) ; une
exemption de test trop large qui dispensait `POST /credentials/oauth/{platform}/start`
(pourtant authentifiée) du contrôle systématique d'authentification, au lieu
du seul callback ; absence de test exerçant la branche « rafraîchissement
réussi puis nouvelle tentative » côté mesure de performance (ajoutée, avec
son double `TokenExpiringEngagementMetricsClient`).

**Action** : tous les correctifs appliqués, tests dédiés ajoutés
(`tests/test_credentials_platform_calls.py` pour le helper partagé,
extensions de `tests/test_metrics_collection.py`).

---

### 2026-08-05 — Jalon 7 : revue humaine + publication, deux interprétations et une contradiction de spec tranchée avec l'utilisateur

**Déclencheur** : implémentation de `05-revue-humaine.md` et
`06-publication-api.md`.

**`PATCH /articles/{id}` et `POST /articles/{id}/review` (action `edited`) sont
deux mécanismes distincts, pas un seul.** `11-backend-api.md` décrit
`PATCH /articles/{id}` comme « utilisée par `05-revue-humaine.md` pour l'action
`edited` », ce qui pourrait suggérer un seul chemin de code. Implémenté comme
deux endpoints séparés : `PATCH` est une édition manuelle directe, sans passer
par le workflow de revue ; `POST .../review` avec `action = edited` porte son
propre champ `edited_content`, distinct du corps de la requête `PATCH`, et
c'est lui seul qui crée un enregistrement `reviews` et fait transitionner
`content_status`. Conséquence assumée, documentée dans
`app/schemas/generation.py` : un `PATCH` sur un article déjà `approved` (ou
déjà publié) modifie le contenu sans laisser de trace dans `reviews`, ce que
`08-post-mortem.md` ne peut alors pas consommer. Sans risque réel en v1
(l'auteur de l'édition et le relecteur sont la même personne), documenté
comme point à revisiter si `05-revue-humaine.md#evolution-future-hors-v1`
(revue déléguée à un tiers) se concrétise.

**Aucun adaptateur `SocialPublisherClient` réel n'est branché.** Contrairement
à Tavily (`01-veille.md`, jalon 4) ou Anthropic (`03-generation-article.md`,
jalon 5), aucune spec ne documente le format d'appel des API de publication
LinkedIn/Twitter. Brancher un adaptateur sur la base d'une hypothèse non
vérifiée reproduirait exactement l'erreur déjà commise et corrigée au jalon 4
(fournisseur de recherche cité de mémoire, jamais existé). Seuls le `Protocol`
et des doubles de test existent (`app/services/publication_doubles.py`) ;
l'adaptateur réel reste à écrire, au jalon où le format d'API réel sera
disponible.

**Idempotence de publication portée par un index unique complet, pas partiel.**
Première version de `create_pending_publication` : ne bloquait la création
que si une publication existante était `pending` ou `published`, ce qui
laissait passer une seconde ligne après un `failed` — contredisant
`06-publication-api.md#gestion-des-erreurs-et-retry` (« réutilisant le même
enregistrement, pas de duplication »). Corrigé avant tout test écrit : index
unique complet sur `publications.social_post_id` (migration `0007`), au plus
une publication par post social, quel que soit son statut ; toute reprise
mute la ligne existante en place.

**Audit de sécurité (`security-auditor`, obligatoire — première résolution de
credential OAuth de bout en bout, et nouveaux endpoints exposant du contenu
utilisateur) : 0 critique, 4 importants, 5 mineurs.**

1. **`attempt_publication` ne vérifiait l'appartenance ni de `social_post` ni
   de `publication` à l'utilisateur fourni** — pas exploitable aujourd'hui
   (aucun appelant, l'orchestration n'existe pas), mais dérogeait à la
   convention établie au jalon 6 (vérification explicite d'appartenance de
   chaque objet avant usage). Corrigé : garde en tête de fonction (`Article`
   résolu depuis `social_post.article_id`, comparé à `user.id` ; `publication.
   social_post_id` comparé à `social_post.id`), échec dur (`ValueError`).
2. **Panne du magasin de secrets confondue avec un vrai rejet de la
   plateforme.** Un secret introuvable ou illisible (`OAuthSecretUnreadableError`)
   déclenchait la même `AuthenticationError` qu'un 401/403 réel, marquant le
   credential `expired` — y compris par-dessus un `revoked` choisi
   explicitement par l'utilisateur. Corrigé : nouvelle exception
   `CredentialUnavailableError`, distincte d'`AuthenticationError` ; la panne
   de secret échoue la publication sans toucher au statut du credential, et
   `_expire_credential` n'écrase jamais un statut déjà non `valid`.
3. **`publications.error_message` était un passage direct, non borné et non
   filtré, d'une chaîne d'origine tierce** vers la base puis vers le client
   (`GET /social-posts/{id}/publication`) — aucun adaptateur réel n'existant
   encore pour vérifier qu'il ne loggerait jamais le jeton d'accès dans son
   message d'erreur. Corrigé : troncature systématique (500 caractères) et
   neutralisation défensive du jeton s'il apparaît dans le message, côté
   service plutôt que sur la confiance dans le futur adaptateur ; contrat
   documenté explicitement dans le `Protocol SocialPublisherClient`.
4. **Contradiction interne au corpus de specs, non signalée avant l'audit** :
   `14-configuration-secrets.md` §4.2.5 impose de rafraîchir un access token
   expiré via le refresh token avant de considérer le credential perdu,
   §4.2.6 réservant `expired` au seul cas où le refresh token lui-même est
   mort ; §7 du même fichier disait, lu littéralement, que **tout** 401/403
   doit faire passer le statut à `expired` sans exception. Le code initial ne
   suivait que §7, ce qui aurait expiré la connexion à chaque publication dès
   qu'un access token de courte durée de vie (Twitter/X) arrivait à échéance.
   **Remonté explicitement à l'utilisateur avant correction** (`CLAUDE.md
   §7`) : décision prise d'implémenter le rafraîchissement —
   `OAuthClient.refresh` (nouveau, `app/services/providers.py`), une seule
   nouvelle tentative après rafraîchissement, `expired` réservé au cas où le
   refresh échoue lui-même ou où aucun refresh token n'est disponible.
   `14-configuration-secrets.md` §7 corrigé en conséquence : la règle
   générale reste valide pour les credentials sans mécanisme de
   rafraîchissement (clés API LLM), mais renvoie désormais explicitement vers
   §4.2 pour le cas OAuth, plutôt que de le contredire.

Constats mineurs, tous corrigés à la demande de l'utilisateur : absence
d'entrée `audit_log` sur l'expiration automatique d'un credential (nouvel
évènement `EVENT_CREDENTIAL_EXPIRED`) ; absence de `max_length` sur
`body_markdown`/`content`/`edited_content` (bornes ajoutées, `50 000` et
`5 000` caractères, choix arbitraire documenté comme tel — aucune limite par
plateforme n'est vérifiée, hors périmètre v1) ; un secret sans `access_token`
propagé comme jeton vide (traité désormais comme illisible, même chemin
qu'un secret absent). Deux constats mineurs restants, volontairement non
corrigés — l'audit lui-même concluait à une action différée : le double de
test `RecordingSocialPublisherClient` n'a pas de garde *fail closed*
(aucun accesseur `get_social_publisher_client()` n'existe encore pour en
avoir besoin — à écrire en même temps que l'adaptateur réel, jalon 10) ; le
`session.rollback()` de `create_pending_publication` sur violation de
contrainte, sans risque avec l'unique appelant actuel (le routeur HTTP), mais
à remplacer par un `SAVEPOINT` si l'orchestration l'invoque un jour au sein
d'une transaction plus large (même remarque que `runs.py`).

**Action** : tous les correctifs ci-dessus appliqués avant de considérer le
jalon terminé, tests dédiés ajoutés pour chacun
(`tests/test_publication_service.py`).

---

### 2026-08-02 — Jalon 6 : chaîne de génération, deux ambiguïtés de spec résolues en implémentant

**Déclencheur** : implémentation de `02-calendrier-editorial.md`,
`03-generation-article.md` et `04-declinaison-sociale.md`.

**Déclinaison sociale : un prompt unique, mais deux appels par plateforme —
pas un seul appel produisant les deux.** `04-declinaison-sociale.md#principes`
demandait explicitement de trancher entre prompt unique et prompts séparés ; le
prompt écrit au jalon 5 (`prompts/social_repurposing/v1.md`) tranchait pour un
prompt unique mais l'implémentait comme **un seul appel produisant LinkedIn et
Twitter en une réponse** — contredisant `#contrat-de-sortie`, qui précise sans
ambiguïté « un appel par plateforme, donc deux appels minimum par run » et « un
`llm_calls` par plateforme ». Corrigé avant tout déploiement (rien n'avait
consommé le prompt encore) : le prompt reste unique (un seul fichier, un seul
`prompt_versions`), mais chaque appel précise la plateforme ciblée dans le
message utilisateur et ne produit qu'un post. Deux appels, donc deux
`llm_calls`, par run.

**Sourcing de l'article : le format de sortie du jalon 5 ne permettait pas de
distinguer les signaux « effectivement cités » (`#contrat-de-sortie`) de
l'ensemble des signaux fournis en contexte.** Sans cette distinction,
`article_sources` n'avait que deux options aussi mauvaises l'une que l'autre :
tout enregistrer (perd le sens du mot « effectivement »), ou rien enregistrer
(perd la traçabilité que la table existe pour garantir). Corrigé en ajoutant au
format de sortie une ligne finale machine-lisible (`Sources citées : url1,
url2`), que le code fait correspondre aux signaux du contexte **uniquement par
URL exacte dans la liste déjà scopée au tenant reçue en paramètre** — jamais
par une requête large qui pourrait, sur une coïncidence d'URL, relier
l'article au signal d'un autre utilisateur.

**`target_id` de `llm_calls` n'a pas de contrainte FK SQL** (`app/models/generation.py`,
FK polymorphe non contrainte) : exploité pour résoudre la causalité
article/appel — l'UUID de l'`Article` ou du `SocialPost` est généré **avant**
l'appel LLM qui produit son contenu, passé comme `target_id`, puis réutilisé
comme `id` de la ligne créée après coup. Le contenu ne peut pas exister avant
l'appel qui le produit ; sans cette astuce, `target_id` n'aurait jamais pu
référencer l'objet qu'il désigne.

**Pénalité de récence de la sélection d'angle : la spec et le schéma ne
s'accordent pas sur le nom du signal.**
`02-calendrier-editorial.md#mecanique-de-selection-par-run` parle de « récence
de dernière **proposition** » ; `editorial_topics` (`09-stockage.md`) ne porte
qu'un champ `last_used_at`. Interprété comme la dernière **sélection** — seule
information disponible, et cohérente avec l'objectif énoncé par la spec
elle-même (« éviter qu'un même sujet à poids élevé écrase systématiquement les
autres »). Fenêtre de refroidissement et facteur de pénalité mis en
configuration (`editorial_topic_cooldown_days`, `editorial_topic_recency_penalty`),
pénalité **temporaire** au sens littéral : passé la fenêtre, le poids configuré
s'applique de nouveau sans restriction.

**Proposition d'angle : aucun `prompt_versions` dédié.** La migration de seed
du jalon 5 ne sème que `article_generation` et `social_repurposing`
(`03-generation-article.md#creation-de-la-premiere-version-v1`) ; l'appel
« léger » de proposition d'angle (`#mecanique-de-selection-par-run`) n'a donc
pas de version gérée par l'équipe produit. Traité comme un prompt inline, non
versionné, avec `llm_calls.prompt_version_id = NULL` — colonne nullable prévue
pour ce cas. Pas une lacune du schéma, juste hors du périmètre que la spec fixe
au cycle de vie des versions de prompt.

**Isolation multi-tenant en défense en profondeur.** Chaque fonction de la
chaîne (`editorial_calendar.propose_new_topics`,
`article_generation.generate_article`, `social_repurposing.generate_social_post`)
vérifie explicitement que chaque objet reçu (angle, signaux, article)
appartient au `user_id` du run avant de l'utiliser dans un prompt — pas
seulement une confiance dans le fait que l'appelant a bien scopé sa requête en
amont (`03-generation-article.md#principes` : « le contexte assemblé pour un
run ne doit contenir que des données du `user_id` de ce run, sans exception »).

**Audit de sécurité (`security-auditor`, obligatoire — assemblage de prompt
sur les trois composants) : 0 critique, 3 importants, 9 mineurs. Les trois
importants partageaient une même lacune de méthode — les objets *contenu*
(angle, signaux, article) étaient vérifiés, les deux objets porteurs d'une
*identité* de tenant sans porter de contenu (`Run`, client LLM) ne
l'étaient pas — corrigés dans la même branche avant de considérer le jalon
terminé** :

1. **Angle proposé par LLM réinjecté sans assainissement ni délimitation.**
   `angle_label` provenant d'une proposition automatique (donc indirectement
   issue de `monitoring_signals` non fiables) traversait jusqu'à devenir un
   `EditorialTopic` persistant, puis réinjecté en texte libre — hors de tout
   bloc délimité — dans le prompt de génération d'article. Corrigé aux deux
   points : assainissement (`monitoring.sanitize_external_text`, même
   traitement qu'un signal de veille) à la création dans
   `editorial_calendar.propose_new_topics`, et délimitation
   (`<angle>...</angle>`) à l'usage dans `article_generation._build_messages`
   — un angle saisi manuellement par l'utilisateur via l'API n'a pas besoin
   du premier traitement (donnée de confiance, pas externe), mais bénéficie
   du second par cohérence structurelle.
2. **`run.user_id` jamais confronté à `user.id`.** Un `Run` mal propagé par
   la future orchestration aurait pu faire produire un article et journaliser
   des `llm_calls` sous le couple `(user_id, run_id)` de deux tenants
   différents. Corrigé en ajoutant la vérification dans les trois services, et
   en faisant porter le `run` en objet (plus une simple `run_id`) jusque dans
   `editorial_calendar.py`, pour permettre le contrôle sans requête
   supplémentaire.
3. **Le client LLM (donc la clé API et l'imputation du coût) jamais confronté
   à `user.id`.** Un `ResolvedLLMProvider` mal propagé aurait fait générer le
   contenu d'un tenant avec la clé API d'un autre, coût compris. Corrigé par
   la même vérification systématique (`provider.client.user_id == user.id`),
   avant tout assemblage de prompt.

Corrections mineures notables : les URLs citées par le modèle sont
dédupliquées avant la création des `article_sources` (une répétition aurait
violé la clé primaire, après un appel déjà facturé) ; `sanitize_external_url`
aligné sur sa jumelle textuelle (espaces internes écrasés, longueur bornée,
schéma restreint à `http(s)`) ; `_format_signals`, dupliqué à l'identique
entre deux modules alors qu'il porte la mitigation la plus sensible du jalon,
centralisé dans `monitoring.format_signals_for_prompt` ; le corps d'article
délimité (`<article>...</article>`) dans le prompt de déclinaison sociale par
la même cohérence ; et des tests dédiés qui inspectent désormais réellement
les messages `system`/`user` assemblés, plutôt que de faire confiance à la
lecture du code.

### 2026-08-02 — Jalon 5 : interface LLM, tarification et versionnement des prompts

**Déclencheur** : implémentation de
`03-generation-article.md#interface-d-abstraction-llm` et
`#cycle-de-vie-des-versions-de-prompt`.

**Un seul adaptateur branché, comme signalé avant l'implémentation.** Seul
`AnthropicLLMClient` implémente le contrat `LLMClient` ; les trois autres
valeurs de l'enum `llm_provider` (OpenAI, DeepSeek, Mistral) restent non
branchées derrière l'interface. Conforme à
`03-generation-article.md#gestion-multi-fournisseur` (Anthropic par défaut
v1), écart déjà annoncé à l'utilisateur avant le démarrage du jalon — pas de
correction de spec nécessaire.

**Grille tarifaire revérifiée, pas reprise de mémoire.** Même précaution que
pour le fournisseur de recherche du jalon 4 : les tarifs Anthropic ont été
consultés à jour au moment de l'implémentation plutôt que supposés stables.
Un choix explicite a été fait pour `claude-sonnet-5` : la grille retient le
tarif standard (3,00 $ / 15,00 $ par million de tokens) plutôt que le tarif
d'introduction réduit (2,00 $ / 10,00 $), qui expire le 31 août 2026. Une
estimation de coût qui sous-évalue silencieusement le jour où l'introduction
expire serait plus trompeuse qu'une estimation prudente et stable dans le
temps — cohérent avec la note de conception de `09-stockage.md` (table
`llm_calls`) qui qualifie déjà ce champ d'estimation, pas de facturation
réelle.

**Le piège du jalon 4 (import `httpx` au lieu de `httpx2`, invisible à la
suite de tests) ne pouvait pas se reproduire à l'identique** — le SDK
`anthropic` gère son propre transport HTTP, indépendamment du choix
`httpx`/`httpx2` du projet. La leçon de méthode reste appliquée :
`tests/test_llm_anthropic_adapter.py` importe et instancie l'adaptateur réel
sans appel réseau, pour qu'au moins un test touche le module que la suite
ignorerait sinon entièrement (tous les autres tests passent par les
doublures de `app/services/llm_doubles.py`,
`17-pratiques-ingenierie.md#interface-llm-mockable`).

**Un enregistrement `llm_calls` en échec doit survivre au rollback de
`get_session`.** Troisième occurrence de ce piège déjà rencontré pour le
verrouillage de connexion (`app/services/auth.py`) et l'audit de callback
OAuth (`app/services/credentials.py`) : `app/services/llm_calls.py` commite
explicitement le chemin d'erreur avant de relever `LLMError`, et
`tests/test_llm_calls.py::test_error_record_survives_a_rollback` reproduit le
rollback pour le vérifier — pas seulement que l'enregistrement existe avant
toute exception ultérieure.

**Migration de seed lit les fichiers `prompts/` au lieu de dupliquer leur
contenu.** `03-generation-article.md#source-de-verite-fichiers-versionnes-dans-le`
impose que la table soit une copie synchronisée du fichier versionné, pas une
source parallèle : la migration `0006` lit
`prompts/{component}/v1.md` depuis le disque au moment de l'exécution plutôt
que d'embarquer une chaîne de caractères dupliquée, pour qu'aucune divergence
silencieuse entre le fichier et la ligne en base ne soit possible
(`17-pratiques-ingenierie.md#dry`).

**Table `prompt_versions` volontairement exclue de `SEEDED_TABLES`
(`tests/conftest.py`), contrairement à `sources`.** Les tests existants du
jalon 1 (`tests/test_schema.py::TestSinglePromptActivePerComponent`)
exercent l'index unique partiel `uq_prompt_versions_active_per_component` en
créant leurs propres versions actives sur les valeurs réelles de `component`
— les préserver entre tests aurait fait échouer ces trois tests dès leur
première ligne (conflit immédiat avec la ligne `v1` déjà active semée par la
migration). `prompt_versions` reste donc nettoyée à chaque test comme le
reste des données de tenant ; seule la vérification que la migration
elle-même s'applique sans erreur couvre le contenu semé, au même titre que
pour `sources` avant l'ajout de `SEEDED_TABLES`.

**Audit de sécurité (`security-auditor`, obligatoire — assemblage de prompt et
résolution de credential) : 0 critique, 5 importants, 7 mineurs. Les 5
importants corrigés dans la même branche avant de considérer le jalon
terminé** :

1. **Délimiteur `<monitoring_signals>` non scellé.** Un titre ou un résumé de
   signal contenant littéralement la séquence `</monitoring_signals>`
   traversait intact et sortait du bloc délimité — la mitigation « strictement
   délimité » de `16-securite-transverse.md` reposait sur une convention
   textuelle qu'une source externe contrôlait. Corrigé en profondeur, pas
   seulement dans le prompt : `sanitize_external_text` et une nouvelle
   `sanitize_external_url` (`app/services/monitoring.py`, jalon 4) neutralisent
   désormais tout chevron plutôt qu'un nom de balise précis — générique, donc
   valable quel que soit le nom que choisira un futur prompt.
2. **Le prompt accordait l'autorité d'instruction au message utilisateur
   portant l'angle**, alors que cet angle peut lui-même être une proposition
   générée par LLM à partir des mêmes signaux non fiables
   (`02-calendrier-editorial.md`) — un canal d'injection au second ordre ouvert
   par la rédaction du prompt elle-même. Reformulé : seul le message système
   fait autorité, l'angle est explicitement une donnée à développer.
3. **`call_llm` recevait `user_id` en paramètre libre, découplé du client** qui
   porte pourtant la clé API d'un utilisateur précis — un client réutilisé ou
   mis en cache aurait pu journaliser un appel sous la mauvaise identité
   (facturation et historique croisés entre tenants). Le contrat `LLMClient`
   porte désormais `user_id` à la construction ; `call_llm` ne le reçoit plus
   du tout, il le lit du client.
4. **Le commit explicite du chemin d'échec s'exécutait sur la session de
   l'appelant.** Correct pour le verrouillage de connexion et l'audit de
   callback OAuth, qui s'exécutent en tout début de requête sans rien d'autre
   en attente — faux pour `call_llm`, invoqué au milieu d'une transaction
   d'orchestration plus large : ce commit aurait rendu durable tout l'état
   partiel du run avant même que l'étape suivante ait pu échouer.
5. **Le chemin succès ne committait pas du tout** (`session.flush()` seul) :
   l'enregistrement de l'appel réellement facturé pouvait disparaître si une
   étape ultérieure de la même transaction échouait — l'asymétrie inverse du
   risque, puisque les échecs (gratuits) survivaient et les succès (facturés)
   non.

Les points 4 et 5 partagent la même correction : `llm_calls.py` écrit
désormais sur sa **propre session**, liée au même moteur, committée
immédiatement et indépendamment du sort de la transaction appelante — dans les
deux sens. Conséquence documentée dans le module : tout identifiant référencé
(`run_id`, `target_id`, `prompt_version_id`) doit déjà être committé au moment
de l'appel, sans quoi l'écriture échoue sur une violation de clé étrangère. Pas
une contrainte nouvelle en pratique — on ne peut de toute façon pas référencer
un `Article`/`SocialPost` qui n'existe pas encore avec un contenu, celui que
l'appel LLM s'apprête justement à produire.

Trois correctifs mineurs supplémentaires : journalisation étendue à toute
exception (pas seulement `LLMError`, pour ne pas perdre trace d'un bug
d'adaptateur après un appel facturé) ; une exception `LLMValidationError`
distincte pour les échecs de validation locale (garde-fou `temperature`,
message utilisateur absent) qui ne représentent aucun appel effectif et ne
doivent donc jamais être journalisés ; et les messages `user` consécutifs
désormais regroupés en un seul avant l'envoi, l'API exigeant une alternance
stricte des rôles — un défaut qu'aucun test hors-ligne ne pouvait révéler
autrement.

### 2026-08-02 — Jalon 4 : veille, et une option de spec devenue caduque

**Déclencheur** : implémentation de `01-veille.md`, qui laissait explicitement
le choix du fournisseur de recherche « à trancher lors du développement ».

**La spec citait une option qui n'existait déjà plus.** Elle proposait *Brave
Search API, Serper, Bing Search*. Or Microsoft a décommissionné les API Bing
Search le **11 août 2025**, soit près d'un an avant la rédaction de ce fichier
(2026-07-31). Enseignement de méthode : une spec qui nomme des fournisseurs
tiers vieillit à leur rythme, pas au sien. Toute recommandation d'outil externe
mérite d'être revérifiée au moment de l'implémenter, jamais reprise telle
quelle.

**Brave écartée pour une raison non tarifaire.** Ses conditions standard
interdisent « storing, caching, or creating a database of search results »
hors stockage transitoire. Or `monitoring_signals` persiste titre/URL/résumé,
l'anti-répétition les relit sur huit semaines, et `article_sources` les
référence **définitivement** pour la traçabilité du sourcing exigée par
`03-generation-article.md#contrat-de-sortie`. Les droits de stockage existent
mais en tier Enterprise sur devis. C'est le critère qui a décidé — pas le prix,
qui est négligeable à notre volume (~260 requêtes par utilisateur et par an,
soit quelques dizaines d'euros par an pour cent utilisateurs).

**Tavily retenue** : mode `news` avec filtrage temporel, correspondant
directement à `actualite_chaude` ; et résumé fourni avec chaque résultat, ce
qui évite d'aller chercher les pages nous-mêmes. Ce second point ferme le
risque SSRF que `16-securite-transverse.md#points-sans-proprietaire-naturel-unique`
signalait comme conditionnel — il reste théorique tant qu'on ne fetche rien.

**Décision de conception issue d'une remarque de l'utilisateur** : l'interface
n'est pas paramétrée par un fournisseur mais par une **intention** de recherche
(fraîcheur vs profondeur sémantique). Un moteur unique excelle rarement aux
deux, et l'intention mappe sur les catégories déjà spécifiées
(`actualite_chaude` → fraîcheur, `signal_terrain` → fond). En v1 les deux
pointent vers Tavily ; brancher Exa pour le fond ne demandera qu'une entrée de
table de routage. Même discipline que l'interface LLM multi-fournisseur
d'`index.md#principes-directeurs`, et application directe de la règle de
`meta.md` : prévoir l'abstraction au point de variabilité identifié, pas
l'implémentation.

**Neutralisation du contenu externe** : les résultats sont assainis à
l'ingestion — caractères de contrôle retirés, marqueurs d'instruction
neutralisés, résumé tronqué (contrainte copyright). Ce n'est **pas** la
protection principale contre l'injection de prompt, qui reste la délimitation
stricte à l'assemblage du prompt côté `03-generation-article.md` ; c'est de la
défense en profondeur au sens de
`16-securite-transverse.md#principes-transverses-ne-se-rattachent-a-aucun`.
Chercher à « détecter une attaque » serait voué à l'échec ; on retire seulement
ce qui n'a aucune raison d'être dans un titre ou un résumé.

**Défaut attrapé en cours de route** : l'adaptateur importait `httpx`, module
qui n'est plus installé depuis la bascule vers `httpx2` au jalon 0 — l'appel
aurait planté en production. Révélé par une vérification d'import, pas par les
tests : aucun ne touche l'adaptateur réel, par construction.

**Harnais ajusté** : `sources` est désormais exclue du `TRUNCATE` entre tests.
C'est une table de référence alimentée par migration de seed et partagée entre
tous les utilisateurs, pas une donnée de tenant — la vider effaçait le
catalogue dès le premier test.

**Vérifié** : 169 tests, catalogue de 12 sources seedé, `alembic check` sans
dérive, ruff, mypy strict.

---

### 2026-08-02 — Jalon 3 : backend API, contrat OpenAPI complet, rate limiting

**Déclencheur** : implémentation de `11-backend-api.md`, et reprise du constat
I1 laissé ouvert par l'audit du jalon 2 (rate limiting limité au login).

**Valeur de quota tranchée** : `11-backend-api.md#runs-orchestration` imposait
un quota de déclenchements manuels « par utilisateur et par période » sans le
chiffrer, et la synthèse sécurité non plus. Retenu : **3 par 7 jours
glissants**, paramétrable. Documenté dans la spec plutôt que laissé dans le
code seul, puisque c'est une décision de produit autant que technique.

**Contrat OpenAPI complet dès ce jalon** : les endpoints des composants non
encore écrits (articles, posts sociaux, revue, publication, mesure) sont
déclarés et répondent 501, avec le nom du composant qui les implémentera. Le
frontend génère ses types depuis ce schéma
(`17-pratiques-ingenierie.md#dry`) : sans cela, chaque jalon ultérieur
casserait le contrat côté frontend. À retirer au fur et à mesure — un 501 qui
survit à l'implémentation de son composant serait pire que rien.

Un test vérifie aussi l'**absence** de `/articles/{id}/metrics` : cette absence
est volontaire (`11-backend-api.md#mesure-de-performance-et-couts`, aucune
métrique d'article en v1 faute de mécanisme de diffusion), et sans test elle
serait « complétée » un jour par symétrie avec les posts sociaux.

**Défaut trouvé en écrivant les tests du rate limiting** : l'incrément du
compteur était annulé par le rollback dès que la requête échouait ensuite —
donc seules les requêtes **réussies** étaient comptées, et un attaquant
martelant des routes protégées sans jeton n'aurait jamais été limité. Le
commit est désormais inconditionnel, avant même l'évaluation du seuil.

C'est la troisième manifestation du même piège dans ce projet, après le défaut
de commit global et les écritures de sécurité sur chemin d'erreur du jalon 2.
Règle à retenir : **toute écriture à but de sécurité doit être committée
indépendamment du sort de la requête**, parce que c'est précisément quand la
requête échoue qu'elle a de la valeur.

**Test corrigé au passage** : `test_a_failed_login_increments_a_persisted_counter`
sommait toutes les lignes de `rate_limit_counters` ; l'arrivée du compteur
général l'a fait passer de 2 à 5. L'assertion est désormais filtrée sur la clé
de verrouillage. Un test trop large finit toujours par mesurer autre chose que
ce qu'il prétend.

**Audit de sécurité** : aucun constat critique — le socle du jalon 2 a tenu.
Deux constats importants et huit mineurs, tous traités dans la même branche.

- **I-1 — quota et garde « un seul run actif » contournables par
  concurrence.** Les deux étaient des `SELECT` suivis d'un `INSERT`, sans
  verrou : une rafale créait autant de runs que de requêtes, donc autant de
  pipelines LLM facturés. Le quota étant l'unique mitigation du risque « abus
  de coût via déclenchement manuel », le contourner revenait à ne pas l'avoir.
  Correction retenue : **index unique partiel** `runs(user_id) WHERE status IN
  ('pending','running','waiting_review')` plutôt qu'un verrou applicatif —
  l'invariant devient vrai quelle que soit la voie d'écriture, y compris le
  futur job d'orchestration. Effet de bord utile : un utilisateur ne pouvant
  avoir qu'un run en vol, ses déclenchements sont nécessairement séquentiels,
  ce qui ferme aussi la course sur le comptage du quota.
- **I-2 — la clé de rate limiting s'effondrait pour tout le trafic non
  authentifié.** Derrière le load balancer, `request.client.host` vaut
  l'adresse du proxy : un seul compteur pour toute la plateforme. Le point le
  plus grave, que la rédaction initiale n'avait pas vu : **`/auth/refresh` en
  fait partie**, l'access token y étant expiré par définition. Le
  renouvellement de session de tous les utilisateurs passait par cette clé
  unique. Corrigé en dérivant la clé de l'empreinte du refresh token — stable
  par session, sans requête en base.

**Reste ouvert, documenté dans le code comme prérequis du jalon `deploiement`** :
la confiance des proxys. Brancher `ProxyHeadersMiddleware` sans liste explicite
de proxys de confiance serait **pire** que le défaut actuel, `X-Forwarded-For`
étant contrôlé par le client — un attaquant obtiendrait un nombre illimité de
clés et une évasion totale.

**Mineurs corrigés** : transitions de statut des `editorial_topics` validées
(la garde de suppression se contournait en deux appels) ; handler d'exception
générique, sans lequel une violation de clé étrangère sortait en 500 texte brut
hors du format homogène ; onboarding vérifié avant déclenchement de run ;
bornes hautes et `extra="forbid"` sur les schémas.

**Fragilité de couverture relevée par l'audit, et corrigée structurellement** :
l'authentification des treize endpoints déclarés en 501 tenait à un paramètre
`current_user` par ailleurs inutilisé — une passe de lint sur les arguments
morts l'aurait supprimée sans qu'aucun test n'échoue, et seuls 2 des 13 étaient
couverts. L'authentification est désormais une dépendance de routeur, et le
test correspondant est **dérivé du schéma OpenAPI** plutôt que d'une liste
codée en dur, pour couvrir par défaut toute route ajoutée ensuite.

**Vérifié** : 142 tests, contrat OpenAPI couvrant les 35 endpoints spécifiés
plus `/health` et la suppression RGPD, `alembic check` sans dérive, ruff, mypy
strict.

---

### 2026-08-02 — Jalon 2 : audit de sécurité et refonte du harnais de tests

**Déclencheur** : implémentation de `13-auth-multi-tenant.md` et
`14-configuration-secrets.md`, puis passage obligatoire du sous-agent
`security-auditor` prévu par `CLAUDE.md` pour tout jalon touchant
l'authentification, les secrets ou OAuth.

**Défaut critique trouvé — et ce qu'il révèle sur la méthode** : le backend ne
committait aucune transaction. `get_session` cédait la session puis la fermait,
ce qui annule la transaction. En production, aucune écriture n'aurait survécu à
une requête : ni compte créé, ni compteur de verrouillage, ni `audit_log`, ni
`one_time_tokens` — donc verrouillage brute-force et `state` OAuth inopérants.

Le point important n'est pas l'oubli du `commit()`, c'est que **61 tests
passaient**. Le harnais injectait la session transactionnelle du test dans
l'application via `dependency_overrides` : les assertions lisaient des données
jamais committées, dans la transaction du test lui-même. Le harnais était
structurellement aveugle à toute la sémantique transactionnelle.

Règle qui en découle, à ne pas réapprendre : **ne jamais substituer la couche
transactionnelle dans un test d'API**. Substituer les dépendances *externes*
(email, secrets, OAuth), oui — c'est ce qu'exige
`17-pratiques-ingenierie.md#interface-llm-mockable`. La transaction, non : c'est
le comportement qu'on cherche à vérifier. Le harnais pointe désormais la
fabrique de sessions de l'application vers la base de test et nettoie par
`TRUNCATE` entre les tests.

**Validation du correctif** : le défaut a été volontairement réintroduit pour
vérifier que la suite le détecte — 28 échecs, contre zéro avec l'ancien
harnais. Un test de régression qui ne tombe pas quand on remet le bug ne prouve
rien.

**Écritures sur chemin d'erreur** : conséquence non évidente du commit en fin de
requête — le compteur de tentatives échouées et les entrées `audit_log` de
rejet doivent survivre à une réponse 4xx, alors qu'une exception déclenche le
rollback. Ces écritures committent donc explicitement avant de lever. C'est
documenté dans `app/db.py` et sur chaque site concerné.

**Autres constats corrigés dans le même jalon** :
- Les doublures de développement (magasin de secrets en mémoire, expéditeur
  d'emails qui journalise le jeton de réinitialisation en clair, client OAuth
  qui ne révoque rien, validateur de clé API permissif) étaient les
  dépendances **par défaut en production**. Elles échouent désormais hors
  environnement de développement — *fail closed* plutôt que dégradation
  silencieuse.
- Le validateur de `JWT_SECRET` ne contrôlait que la longueur : le placeholder
  de `.env.example` le passait. Une clé publiquement connue permet de forger un
  jeton pour n'importe quel `user_id`, sans trace distinguable dans
  `audit_log`.
- Verrouillage brute-force contournable par concurrence (lecture puis décision
  puis incrément). L'incrément atomique tranche désormais sur la valeur
  retournée.
- Révocation OAuth sautée silencieusement si le secret était illisible : le
  credential passait à `revoked` sans que la plateforme soit prévenue, ce que
  `14-configuration-secrets.md#revocation-manuelle` désigne précisément comme
  insuffisant. L'échec est maintenant audité et remonté, la référence
  conservée.
- Énumération de comptes par mesure du temps de réponse : un hash factice est
  vérifié quand l'email est inconnu, pour que les deux cas coûtent pareil.
- `users.email` unique de façon sensible à la casse — deux comptes possibles
  pour la même boîte. Normalisation applicative **et** index unique
  fonctionnel sur `lower(email)` (migration 0003).

**Point resté ouvert, par décision** : le rate limiting général sur l'ensemble
de l'API (`11-backend-api.md#principes`) n'est pas implémenté dans ce jalon. Les
primitives existent, seul le verrouillage de connexion est câblé. Reporté au
jalon `backend-api`, où les endpoints à protéger existeront réellement.

**Déviation assumée par rapport à la lettre de la spec** :
`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` demande un `state`
« aléatoire, **signé**, à usage unique ». L'implémentation utilise un jeton
opaque de 32 octets dont seul le hash est stocké, avec index unique. C'est un
renforcement, pas un affaiblissement — un `state` non émis par le backend ne
peut pas exister en base — mais la divergence est tracée ici plutôt que laissée
implicite.

**Choix d'implémentation tranché** (la spec le déléguait explicitement) : les
jetons OAuth access + refresh sont écrits dans **une seule** entrée Secret
Manager. La rotation du refresh met les deux valeurs à jour atomiquement, alors
que deux entrées séparées pourraient se désynchroniser si l'écriture échouait
entre les deux.

**Second angle mort du harnais, révélé par la CI** : la suite passait en local
et échouait sur le runner, avec 17 tests en 401. Cause : les postes de
développement tournaient en `APP_ENV=local` et le runner en `ci`, or l'attribut
`Secure` des cookies de session n'est actif que hors `local`. Un client de test
parlant en clair ne renvoie jamais un cookie `Secure` — la session était donc
perdue à chaque requête, mais uniquement en CI.

Même famille que le défaut de commit : le harnais ne reproduisait pas les
conditions réelles. Corrigé sur deux plans — le client de test parle désormais
en HTTPS (donc dans les conditions de transport de la production), et
`APP_ENV` est épinglé dans `conftest.py` avant le premier import de la
configuration, pour que local et CI ne puissent plus diverger.

**Enseignement** : « ça passe en local » ne vaut que si local et CI partagent
la même configuration. Une divergence d'environnement entre les deux est un
angle mort au même titre qu'une dépendance substituée à tort.

**Vérifié** : 79 tests dont une catégorie d'isolation multi-tenant dédiée et une
catégorie de sémantique transactionnelle, aller-retour complet des migrations,
`alembic check` sans dérive, ruff, mypy strict — et la suite rejouée sous les
deux valeurs d'`APP_ENV` avant épinglage.

---

### 2026-08-01 — Jalon 1 : implémentation du schéma, deux tables ajoutées

**Déclencheur** : implémentation de `09-stockage.md` (jalon 1). Trois écarts
entre la spec et ce que l'implémentation exige réellement.

**Ajout de `one_time_tokens`** : `13-auth-multi-tenant.md#reinitialisation-de-mot-de-passe`
exige un lien de réinitialisation « à usage unique » et
`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` un `state` OAuth
« à usage unique », sans qu'aucune table ne permette de constater qu'un jeton a
déjà servi. Un jeton signé sans stockage ne suffit pas : il reste rejouable
jusqu'à expiration. Arbitré avec l'utilisateur avant implémentation, puis
documenté en `09-stockage.md` §5.19.

**Ajout de `rate_limit_counters`** : `11-backend-api.md#principes` impose un
rate limiting sur toute l'API et `13-auth-multi-tenant.md#securite-complementaire`
un verrouillage progressif, alors que le backend tourne sur Serverless
Containers multi-instances — un compteur en mémoire de process y serait
inopérant. Option retenue : compteurs en PostgreSQL, pour ne pas ajouter de
brique d'infrastructure absente du tableau de `15-deploiement.md`. Documenté en
§5.20.

**Incohérence interne corrigée** : `article_sources` était détaillée en §5.12 et
référencée par `03-generation-article.md#contrat-de-sortie`, mais **absente de
la liste des domaines** de #vue-d-ensemble-des-domaines-de-tables. Ajoutée au
domaine 5. Aucun impact fonctionnel — la table était bien spécifiée — mais la
liste des domaines n'était pas un inventaire fiable, ce qu'on pouvait croire.

**Index unique partiel documenté** : `03-generation-article.md#un-seul-prompt-actif-a-la-fois`
posait la règle « une seule version active par composant » sans dire par quel
mécanisme elle tient. L'implémentation la porte par un index unique partiel
`UNIQUE (component) WHERE is_active`, désormais listé dans
#index-recommandes — une garantie applicative seule ne résisterait pas à une
écriture concurrente. Même famille de trou que celui relevé sur le workflow Git
(un principe sans son mécanisme, cf. `meta.md`).

**Pièges techniques rencontrés, documentés dans le code** :
1. `sa.Enum(MonEnum)` persiste par défaut le **nom** du membre Python
   (`PENDING`) et non sa valeur (`pending`) — le schéma livré aurait divergé de
   la spec sans `values_callable`. Un test dédié vérifie la valeur réellement
   stockée en base.
2. `metadata` est un attribut réservé par SQLAlchemy (`Base.metadata`) :
   l'attribut Python de `audit_log` et `one_time_tokens` est renommé, la
   colonne garde le nom de la spec. Un test vérifie le nom de colonne livré.
3. Alembic ne génère pas la suppression des types ENUM PostgreSQL : sans
   `DROP TYPE` ajoutés manuellement, un `downgrade base` suivi d'un
   `upgrade head` échouait. Détecté en exécutant l'aller-retour **deux fois**,
   pas une seule — une seule passe ne révèle pas le défaut.

**Vérifié** : 20 tables créées, les 7 types ENUM avec leurs valeurs exactes, les
10 index de #index-recommandes, double aller-retour `upgrade`/`downgrade`,
`alembic check` sans dérive entre modèles et migration, 23 tests, ruff, mypy
strict.

**Note de conception** : aucune `relationship()` SQLAlchemy n'est déclarée à ce
stade. Le jalon pose le schéma ; les traversées ORM seront ajoutées quand un
composant en aura besoin, plutôt que par anticipation.

---

### 2026-08-01 — Workflow Git : interdiction du commit direct sur la branche principale

**Déclencheur** : l'utilisateur constate, pendant l'implémentation du jalon 0,
que le travail se fait directement sur `master`, et demande d'inscrire la règle
dans les specs ainsi qu'une convention de nommage de branches.

**Trou de spec confirmé** : le corpus posait déjà des gates de qualité
« **avant merge**, aucune optionnelle » (`17-pratiques-ingenierie.md#qualite-continue-ci`)
et un déploiement « déclenché sur **fusion** vers la branche principale »
(`15-deploiement.md#ci-cd`) — deux formulations qui présupposent branches et
pull requests, sans que la règle correspondante n'ait jamais été énoncée.
L'implémentation a immédiatement révélé la conséquence pratique : le workflow
GitHub Actions rédigé au jalon 0 se déclenche sur `pull_request`, donc ne
partait jamais tant que tout atterrissait directement sur `master`. Les gates
étaient écrites mais inopérantes.

**Nature de l'omission** : cas d'école du piège documenté dans `meta.md` sous
« un principe énoncé sans son mécanisme concret » — le principe existait
(« gates avant merge ») sans ce qui le rend applicable (qui crée une branche,
quand, sous quel nom).
Ni le grep de contradiction ni la vérification de numérotation ne pouvaient le
détecter : aucun fichier ne se contredisait, il manquait simplement une brique.

**Action** : nouvelle section `17-pratiques-ingenierie.md#workflow-git` (§5,
insérée avant « Qualité continue (CI) » car la règle de branche est ce qui
donne un sens au mot « merge »), portant trois sous-sections :
- #jamais-de-commit-direct-sur-la-branche-principale — la règle et sa
  justification par le déploiement automatique, plus la recommandation
  d'activer la protection de branche côté forge pour que la contrainte soit
  tenue par l'outil et non par la discipline ;
- #nommage-des-branches — format `<type>/<slug>` avec cinq types (`jalon`,
  `feat`, `fix`, `spec`, `chore`), numéros de jalon sur deux chiffres pour que
  l'ordre alphabétique reste lisible au-delà de dix jalons ;
- #une-branche-une-unite-livrable — granularité, pour qu'une PR reste
  relisible d'une traite.

**Référence réciproque ajoutée** : `15-deploiement.md#ci-cd` pointe désormais
vers la nouvelle règle, et l'entrée `15-deploiement.md` de la section
Interfaces de `17-pratiques-ingenierie.md` explicite le lien dans l'autre sens.

**Renumérotation** : sections 5, 6, 7 de `17-pratiques-ingenierie.md` décalées
en 6, 7, 8. Aucune référence croisée cassée — la convention d'ancres stables
(`meta.md`, « Référencer par ancre stable, jamais par numéro de section ») a
joué son rôle : les 17 références au fichier recensées dans
le dépôt (specs, `CLAUDE.md`, `README.md` et code du backend) utilisent toutes
un slug, aucune un numéro.

**Vérifié** : numérotation continue de `17-pratiques-ingenierie.md` (sections 1
à 8, sous-sections 3.1–3.6, 4.1–4.3, 5.1–5.3) ; relecture du bloc édité dans
`15-deploiement.md` après reformatage du retour à la ligne.

**Répercussion dans `CLAUDE.md`** : nouvelle section « Workflow Git » (§5,
sections 5 et 6 décalées en 6 et 7), en résumé opérationnel renvoyant à
#workflow-git pour le détail — même traitement que la stratégie de tests, déjà
résumée là-bas. Sans cette répercussion la règle resterait invisible des
sessions d'implémentation, qui lisent `CLAUDE.md` avant les specs.

**Protection de branche activée** : ruleset GitHub sur `master` — pull request
obligatoire, check `Backend` requis. La règle est désormais tenue par l'outil
et non par la discipline, comme l'exige
#jamais-de-commit-direct-sur-la-branche-principale.

**Conséquence à retenir pour la suite** : le check `Backend` étant requis, une
PR sur laquelle il ne s'exécute pas ne peut plus être mergée. Ne jamais ajouter
de filtre `paths`/`paths-ignore` au workflow CI (par exemple pour éviter de
lancer les tests sur une PR de documentation) sans prévoir un job de
substitution portant le même nom — sinon toute PR filtrée reste bloquée
indéfiniment, en attente d'un check qui ne viendra pas.

---

### 2026-07-31 — Parcours UX des écrans critiques + wireframe revue humaine

**Déclencheur** : l'utilisateur constate l'absence d'identité graphique et de
maquettes/workflows UX, demande de creuser les 2-3 écrans les plus critiques
(workflows détaillés + wireframe rapide de validation).

**Décision de périmètre** : identité graphique volontairement laissée hors
scope (couleurs, typographie) — argumentée par l'architecture déjà posée dans
`17-pratiques-ingenierie.md#css-centralise` (design tokens), qui permet
d'appliquer une identité visuelle après coup sans toucher à l'agencement
fonctionnel. Seuls les **parcours** (ordre d'attention, séquencement,
libellés d'action) ont été détaillés, pour les 3 écrans à plus fort enjeu :
revue humaine, onboarding, tableau de bord.

**Action** : ajout d'une nouvelle section `12-frontend-web.md#parcours-detailles-des-ecrans-critiques`
(§4), avec un point notable pour la revue humaine — le libellé du bouton de
sauvegarde en mode édition doit explicitement dire "Enregistrer et
approuver" (pas juste "Enregistrer"), pour rendre visible à l'écran le
comportement métier déjà acté dans `05-revue-humaine.md#sequencement-et-effets-des-actions`
(édition = approbation implicite) — sans quoi ce comportement, correct
côté backend, surprendrait l'utilisateur côté interface.

**Wireframe** : généré via l'outil de visualisation pour l'écran de revue
humaine (le plus critique), illustrant la hiérarchie décrite en prose —
titre/résumé en premier plan, sources repliables, corps de l'article en
lecture principale, trois actions distinctes, détails techniques en retrait.

**Incidents détectés et corrigés en cours de rédaction** (troisième et
quatrième occurrences de ce type de faute dans la session) :
1. Suppression accidentelle du titre "## 4. Notifications" lors de
   l'insertion de la nouvelle section (même nature d'erreur que l'incident
   `llm_calls`/`reviews` documenté précédemment) — détectée par grep
   (`grep -c "Notifications"` retournant 0), corrigée par restauration du
   titre et renumérotation propre des sections suivantes (5, 6, 7).
2. Deux occurrences de l'ancienne convention `§N` réintroduites dans le texte
   nouvellement rédigé (`cf. §4.4`), alors que la convention d'ancres stables
   venait d'être adoptée pour tout le corpus — même type d'oubli que celui
   déjà commis lors de la rédaction de `17-pratiques-ingenierie.md`. Corrigé,
   et l'ancre de la sous-section 4.4 (elle-même ajoutée après le retrofit
   global, donc dépourvue d'ancre) a été complétée à cette occasion.

**Vérifié** : numérotation continue de `12-frontend-web.md` (1 à 7), absence
totale de `§N` résiduel sur l'ensemble du corpus, validité de toutes les
ancres croisées citées (script de contrôle, 0 erreur).

**Enseignement renforcé** : deux incidents de la même famille que ceux déjà
documentés se sont reproduits sur cette itération — la vigilance sur les
conventions (ancres, titres non écrasés) doit rester un réflexe systématique
à *chaque* édition, pas seulement lors de leur introduction. La discipline de
vérification par script avant livraison reste, à ce stade de la session, la
seule protection fiable contre ce type d'erreur récurrente.

---

### 2026-07-31 — Création de 17-pratiques-ingenierie.md

**Déclencheur** : demande de l'utilisateur d'intégrer des contraintes de
process de développement (DRY, TDD nuancé, tests E2E Playwright, architecture
frontend — CSS centralisé, composants, wrapping des primitives externes).

**Application de la règle méthodologique posée après l'incident sécurité**
(`meta.md`, "pour un composant transverse issu d'une revue thématique") :
identification préalable des fichiers propriétaires pour chaque point avant
d'écrire le composant transverse. Patchés avec du contenu réel :
`03-generation-article.md` (interface LLM mockable),
`11-backend-api.md` (schéma OpenAPI comme contrat de référence),
`12-frontend-web.md` (CSS centralisé, composants, wrapping — propriétaire
naturel puisqu'il n'existait pas encore de mention de ces principes ailleurs),
`15-deploiement.md` (gates CI détaillées : lint, typecheck, tests,
migrations), `16-securite-transverse.md` (ajout d'une colonne "vérifié par
tests dédiés" dans la ligne concernant la fuite cross-tenant, plutôt qu'une
nouvelle ligne séparée — la vérification par test est un renforcement du
même risque, pas un risque distinct).

**Incident détecté et corrigé en cours de rédaction** : le nouveau fichier
`17-pratiques-ingenierie.md` utilisait initialement l'ancienne convention
`§N` pour ses propres références internes (10 occurrences), en contradiction
directe avec la règle sur les ancres stables qu'on venait tout juste de
formaliser dans `meta.md#referencer-par-ancre-stable-nom-slug-jamais-par-numero-de-section`
et d'appliquer rétroactivement à tout le corpus. Détecté par la vérification
systématique de non-régression (recherche de `§[0-9]` sur l'ensemble du
corpus) exécutée avant livraison — la vérification a immédiatement révélé
l'incohérence dans le fichier tout juste créé. **Corrigé** : les 10
occurrences remplacées par des ancres (`#interface-llm-mockable`,
`#css-centralise`, etc.), toutes vérifiées valides par script.

**Vérifié** :
1. Les 17 fichiers listés dans `index.md` existent tous.
2. Aucune référence `§N` résiduelle dans l'ensemble du corpus (y compris le
   fichier nouvellement créé).
3. Toutes les ancres croisées citées (`fichier.md#slug`) existent
   effectivement dans le fichier cible.
4. `index.md` mis à jour : composant 17 ajouté à la liste, aux composants
   transverses, et à l'ordre de lecture recommandé.

**Enseignement** : une règle tout juste formalisée doit être appliquée dès la
toute prochaine action, pas seulement rétroactivement sur l'historique — la
vigilance sur une convention nouvellement adoptée doit être immédiate,
d'autant plus que c'est précisément le type d'erreur qu'elle vise à
éliminer. Le fait que la vérification automatisée l'ait attrapée avant
livraison valide l'utilité de maintenir ces scripts de contrôle comme réflexe
systématique plutôt que comme geste ponctuel.

**Action** : corpus étendu à 17 fichiers composants, cohérent de bout en bout
après correction.

---

### 2026-07-31 — Retrofit complet : références par ancre stable plutôt que par numéro

**Déclencheur** : l'utilisateur note que plusieurs incidents de cette session
(renumérotation de `09-stockage.md` à trois reprises, renumérotation de
`16-securite-transverse.md`) ont nécessité de corriger en cascade des
références `§N` dans de nombreux fichiers — demande d'une méthode plus
robuste, appliquée rétroactivement à tout le corpus.

**Décision** : adoption de deux mécanismes de référence stables, documentés
dans `meta.md` §2.5 :
1. Pour les tables/champs de `09-stockage.md` : citation par **nom** (ex.
   "table `audit_log`") plutôt que par numéro de section.
2. Pour les sections conceptuelles des 16 fichiers composants et de
   `index.md` : ancre Markdown explicite assignée à chaque titre numéroté
   (`{#slug}`, dérivée du texte du titre), référencée via
   `fichier.md#slug` (cross-fichier) ou `#slug` (même fichier).

**Exécution** : opération scriptée en 4 passes, chacune vérifiée avant la
suivante :
1. Ajout de 147 ancres au total sur les 16 fichiers composants + `index.md`
   (tous les titres `## N.` et les sous-titres `### N.M` référencés ailleurs,
   à l'exception des sous-sections de tables de `09-stockage.md` qui utilisent
   la citation par nom).
2. Résolution des 101 références croisées `` `fichier.md` §N `` détectées,
   remplacées par `fichier.md#slug` ou par citation de nom de table selon le
   cas.
3. Passe complémentaire incluant `index.md` (4 références supplémentaires).
4. Résolution des 33 références internes au même fichier (`§N` sans nom de
   fichier explicite), remplacées par `#slug`.

**Vérification finale** : trois contrôles automatisés — absence totale de
`§N` résiduel dans le corpus, validité de chaque ancre cross-fichier citée
(comparée à la liste réelle des ancres définies dans le fichier cible),
validité de chaque ancre interne citée. Les trois contrôles sont passés sans
erreur. Deux résidus détectés manuellement après les passes automatiques
(pattern non couvert par la regex : références sans nom de fichier
adjacent) — corrigés individuellement (`13-auth-multi-tenant.md`,
`15-deploiement.md`).

**Nettoyage complémentaire** : une formulation redondante détectée après
substitution automatique (`01-veille.md`, "sources" cité trois fois dans la
même parenthèse) — corrigée pour la lisibilité.

**Bénéfice attendu** : toute future insertion de table dans
`09-stockage.md` ou de section dans un fichier composant ne nécessitera plus
de corriger les références croisées ailleurs dans le corpus — l'identifiant
(nom de table, ancre) reste stable indépendamment de sa position.

**Choix assumé** : les entrées historiques de ce journal, antérieures à
celle-ci, continuent de citer l'ancien format `§N` — cohérent avec le
principe déjà appliqué (journal fidèle à l'état des specs au moment de la
rédaction de chaque entrée, non retouché rétroactivement).

---

### 2026-07-31 — Dédoublonnage de 16-securite-transverse.md

**Déclencheur** : l'utilisateur note que le contenu de
`16-securite-transverse.md` est en grande partie redondant avec les patches
déjà appliqués aux fichiers concernés (`01-veille.md`,
`03-generation-article.md`, `11-backend-api.md`,
`14-configuration-secrets.md`, `13-auth-multi-tenant.md`,
`12-frontend-web.md`, `09-stockage.md`) — demande de ne garder que l'information
utile dans ce fichier.

**Analyse** : la version initiale de `16-securite-transverse.md` (182 lignes)
répétait presque intégralement le détail des mitigations déjà écrit dans les
fichiers propriétaires, au lieu de s'y référer. C'est l'inverse du principe
posé dans `meta.md` §2.3 ("centraliser une seule fois ce qui est partagé") :
ici, le détail *devait* rester dans le fichier propriétaire (l'endroit où un
développeur l'implémente), et `16-securite-transverse.md` aurait dû être une
synthèse/index depuis le départ, pas une deuxième copie du contenu.

**Action** : réécriture complète de `16-securite-transverse.md` (182 → 62
lignes) en 5 sections : rôle (désormais explicitement défini comme synthèse,
pas source de détail), table de synthèse risque/sévérité/mitigation
résumée/fichier de détail, principes transverses qui n'appartiennent à aucun
fichier unique (défense en profondeur, moindre privilège), points sans
propriétaire naturel (SSRF, chiffrement au repos — conservés ici faute de
meilleur emplacement), évolution future.

**Conséquence technique** : toutes les références entrantes depuis les 7
fichiers patchés, qui pointaient vers des numéros de sous-section précis de
l'ancienne version (§2 à §9), ont été corrigées pour pointer vers §2 (la table
de synthèse) de la nouvelle version — un seul point d'ancrage stable plutôt
que des références fragiles à une structure qui a changé. Correction
appliquée par script de substitution ciblé (une entrée par fichier/citation),
vérifiée par grep qu'aucune référence à une section >5 ne subsiste dans les
fichiers actifs.

**Choix assumé** : les entrées historiques de ce journal (ci-dessous,
antérieures à cette entrée) n'ont pas été rétro-corrigées — elles continuent
de citer les numéros de section de la version originale de
`16-securite-transverse.md`, ce qui est cohérent avec le principe déjà
appliqué (le journal est un compte-rendu fidèle de l'état des specs au moment
où chaque entrée a été écrite, pas un document à maintenir à jour
rétroactivement).

**Point de vigilance méthodologique ajouté** : lors de la création d'un
composant "transverse" à partir d'une revue thématique (ici sécurité), écrire
d'abord la version synthèse/index, patcher les fichiers propriétaires avec le
détail réel, *puis seulement* remplir le composant transverse avec ce qui
reste réellement sans propriétaire — plutôt que d'écrire le détail complet
dans le composant transverse avant de le dupliquer dans les fichiers
propriétaires. Ajouté dans `meta.md` §3.9.

---

### 2026-07-31 — Revue de sécurité dédiée, création de 16-securite-transverse.md

**Déclencheur** : demande explicite de l'utilisateur d'une relecture des
specs avec un focus sécurité (fraude sur les modèles, vol de données
personnelles/identité).

**Constat méthodologique préalable** : aucune des relectures croisées menées
jusqu'ici n'avait de focus sécurité explicite — la discipline appliquée
vérifiait la cohérence interne (nommage, enums, numérotation, complétude des
mécanismes), pas les propriétés de sécurité (injection, CSRF, fraude,
protection des données). Ce n'est pas une négligence de la méthode
précédente : c'est un axe de relecture distinct, qui n'avait simplement pas
encore été appliqué. Ajouté comme apprentissage dans `meta.md`.

**Findings et actions** :

1. **Injection de prompt indirecte via `monitoring_signals`** (critique,
   jamais traité) — mitigation ajoutée : délimitation stricte du contenu
   externe dans le prompt, instruction système explicite anti-injection.
   Documenté dans `16-securite-transverse.md` §2, référencé depuis
   `01-veille.md` §5 et `03-generation-article.md` §2.
2. **Absence de validation `state` sur le flow OAuth** (critique, CSRF sur
   l'autorisation) — mitigation ajoutée dans `14-configuration-secrets.md`
   §4.2 et `16-securite-transverse.md` §4.
3. **Isolation du contexte LLM non garantie explicitement** (critique, risque
   de fuite cross-tenant via le prompt plutôt que via la base) — principe
   explicite ajouté dans `03-generation-article.md` §2 et
   `16-securite-transverse.md` §5.
4. **Absence de quota sur `/runs/trigger`** et **absence de quota par
   utilisateur sur la clé de recherche web partagée** (important, risque de
   fraude/abus de coût) — quotas ajoutés dans `11-backend-api.md` §3.5,
   `01-veille.md` §5, détaillés dans `16-securite-transverse.md` §3.
5. **RGPD reporté à tort en "évolution future"** — requalifié en prérequis
   minimal v1 dans `13-auth-multi-tenant.md` §4.4 (un mécanisme simple, même
   manuel, doit exister dès le lancement, l'automatisation self-service
   restant future).
6. **Révocation locale d'un credential OAuth sans révocation côté
   fournisseur** — corrigé dans `14-configuration-secrets.md` §4.3.
7. **Rate limiting limité aux endpoints `/auth/*`** — étendu à l'ensemble de
   l'API dans `11-backend-api.md` §2 et `16-securite-transverse.md` §8.
8. **Absence de journal d'audit sécurité** (distinct de `reviews`/
   `corrections`, qui portent sur la qualité du contenu, pas la sécurité du
   compte) — nouvelle table `audit_log` ajoutée à `09-stockage.md` §5.5.
9. **Bonnes pratiques complémentaires** (XSS, chiffrement au repos, SSRF,
   notification de connexion inhabituelle) — ajoutées en §9 de
   `16-securite-transverse.md`, avec relai dans `12-frontend-web.md` pour la
   sanitization.

**Modification de schéma et renumérotation** : l'ajout de `audit_log` en
`09-stockage.md` §5.5 a décalé la numérotation de toutes les tables
suivantes (`sources` 5.5→5.6, ..., `corrections` 5.17→5.18). **Incident
corrigé en cours de manipulation** : une première tentative de renumérotation
incrémentale (script partant du point d'insertion) a doublé le décalage sur
certaines lignes à cause d'un chevauchement de motif regex — détecté
immédiatement par vérification (`grep`), corrigé par une renumérotation
complète en une seule passe (compteur séquentiel sur tout le fichier) plutôt
que par un patch incrémental. Toutes les références croisées `§5.x` dans les
11 fichiers composants concernés ont ensuite été corrigées par un script de
substitution à mapping unique (évitant le même risque de double-décalage),
puis vérifiées automatiquement une à une contre la structure réelle de
`09-stockage.md`. Les entrées historiques de ce journal n'ont volontairement
**pas** été rétro-corrigées (elles restent un compte-rendu fidèle de l'état
des specs au moment où elles ont été écrites).

**Vérifié (passe finale)** :
1. Les 16 fichiers listés dans `index.md` existent tous.
2. Numérotation continue dans `16-securite-transverse.md` (1 à 11) et dans
   `09-stockage.md` (5.1 à 5.18).
3. Aucune référence `§5.x` cassée dans l'ensemble du corpus (vérifié par
   script comparant chaque référence à la structure réelle du fichier cible).
4. `index.md` mis à jour : composant 16 ajouté à la liste, aux composants
   transverses (§3), et à l'ordre de lecture recommandé (§6).

**Action** : corpus étendu à 16 fichiers, cohérent de bout en bout après
correction de l'incident de renumérotation.

---

### 2026-07-31 — Rédaction de 12-frontend-web.md et 15-deploiement.md, corpus complet

**Déclencheur** : rédaction des deux derniers fichiers composants (interface
utilisateur et déploiement), complétant les 15 composants listés dans
`index.md`.

**Point non résolu, signalé explicitement (comblé à la rédaction)** : le
mécanisme permettant à un unique cron Scaleway de déclencher un run **par
utilisateur** (évoqué de façon informelle dans `10-orchestration-jobs.md` §2 :
"le même cron") n'avait pas de mécanisme concret documenté — même type de
trou que celui déjà rencontré pour le cycle de vie des prompts. Comblé dans
`15-deploiement.md` §3 avec un pattern de job "dispatcher" : un cron léger
interroge les utilisateurs éligibles et déclenche une exécution distincte par
utilisateur via l'API Scaleway Serverless Jobs, en réutilisant le même
mécanisme que le déclenchement manuel (`/runs/trigger`).

**Vérifié** (passe de cohérence globale sur les 15 fichiers) :
1. Numérotation continue dans les deux derniers fichiers.
2. Toutes les routes citées dans `12-frontend-web.md` (`/me/theme`,
   `/credentials/llm`, `/me/default-llm-provider`, `/editorial-topics`,
   `/llm-usage/summary`, `/corrections`, etc.) existent exactement telles
   quelles dans `11-backend-api.md`.
3. Balayage complet du dossier `specs/` : aucune référence à un fichier
   composant inexistant ou mal orthographié (vérifié par script comparant
   chaque lien `NN-nom.md` cité à la liste réelle des fichiers).
4. Aucune occurrence résiduelle de `veille_signals`/`thematique_*` en dehors
   de l'exemple pédagogique volontairement conservé dans `meta.md`.
5. Cohérence confirmée entre `01-veille.md` §5 et `15-deploiement.md` §2 sur
   le traitement du secret d'infrastructure de recherche web (hors modèle
   `credential_references` par utilisateur, provisionné au déploiement).

**Action** : `index.md` §7 mis à jour pour refléter la complétude du corpus
(15/15 fichiers composants rédigés), avec un rappel des points qui méritent
une attention particulière avant transmission à Claude Code.

**Bilan de la session de rédaction** : sur les 15 fichiers composants, environ
une dizaine d'incohérences ou de trous ont été détectés et corrigés — la
majorité par relecture croisée systématique (grep, vérification de
numérotation), certains uniquement grâce à la relecture attentive de
l'utilisateur (convention de langue sur `thematique`/`veille_signals`, absence
de métriques article, mécanisme de versionning de prompt, mécanisme de
dispatch du cron). Ce dernier point confirme la limite déjà notée dans
`meta.md` §3.5 : la relecture automatisée détecte bien les contradictions et
les défauts de numérotation, mais pas les omissions de mécanisme ou les
manques de couverture par rapport aux exigences d'origine — la relecture
humaine reste nécessaire en complément, pas en remplacement.

---

### 2026-07-31 — Rédaction de 10-orchestration-jobs.md

**Déclencheur** : rédaction du composant d'assemblage, dernier maillon
technique du pipeline avant les composants d'interface
(`12-frontend-web.md`) et de déploiement (`15-deploiement.md`).

**Décision de conception structurante** : l'étape `human_review` n'est pas un
job qui reste ouvert en attente d'une action humaine — les Serverless Jobs
Scaleway sont pensés pour des exécutions bornées. Le job s'arrête après avoir
positionné `runs.status = waiting_review`, et c'est `11-backend-api.md`,
lorsqu'il reçoit la dernière action de revue nécessaire, qui déclenche un
**nouveau** job pour l'étape de publication — plutôt qu'un unique job
maintenu en vie. Cette décision découle directement de la nature "task
oriented, run to completion" des Serverless Jobs Scaleway identifiée lors du
choix de stack initial (recherche Scaleway effectuée en tout début de
session) — cohérence maintenue entre un choix d'infrastructure fait tôt et
une décision de séquencement prise beaucoup plus tard.

**Vérifié** :
1. Numérotation continue (1 à 9).
2. Les 6 étapes du tableau de séquencement (§3) utilisent exactement les
   valeurs `current_step` de la table de correspondance de
   `09-stockage.md` §4 — vérifié par comparaison directe, aucune valeur
   divergente.
3. Les transitions de `runs.status` utilisées correspondent exactement à
   l'enum `run_status` centralisé (`pending`, `running`, `waiting_review`,
   `completed`, `failed`) — aucune valeur inventée.
4. Le nombre de tentatives de retry pour la publication (3, avec backoff) est
   identique à celui déjà énoncé dans `06-publication-api.md` §4 — pas de
   redéfinition divergente.
5. La règle "un run actif à la fois par utilisateur" est cohérente avec la
   règle 409 déjà posée côté `11-backend-api.md` §5 pour le déclenchement
   manuel — les deux se renforcent (défense en profondeur) sans se
   contredire.

**Trouvé** : aucune incohérence.

**Action** : aucune correction nécessaire. Le corpus des 15 composants
détaillés est désormais complet à l'exception de `12-frontend-web.md` et
`15-deploiement.md`.

---

### 2026-07-31 — Trou de spec comblé : cycle de vie des versions de prompt

**Déclencheur** : question de l'utilisateur — comment est créée la première
version de prompt, et comment en crée-t-on une nouvelle ? Aucun fichier
n'avait encore précisé le mécanisme concret (qui, comment, via quel canal).

**Analyse** : `03-generation-article.md` §5 affirmait qu'une nouvelle version
devait être créée en cas d'évolution, sans jamais préciser le mécanisme. Un
oubli du même type que celui déjà repéré pour les métriques d'article
(cf. entrée précédente "absence de métriques article") : une affirmation de
principe sans le détail opérationnel qui la rend actionnable pour Claude Code.

**Décision de conception actée** : `prompt_versions` est une ressource
partagée entre utilisateurs, gérée par l'équipe produit, pas par les
utilisateurs finaux ni via un endpoint HTTP public (cohérent avec l'absence de
rôle `admin` en v1, `13-auth-multi-tenant.md` §7). Les prompts vivent comme
fichiers versionnés dans le dépôt de code (source de vérité), synchronisés en
base par migration Alembic ; l'activation d'une nouvelle version passe par une
commande interne dédiée (CLI), pas par l'application elle-même.

**Action** : `03-generation-article.md` §5 réécrit en profondeur (nouvelle
section "Cycle de vie des versions de prompt", 4 sous-sections : source de
vérité, création v1, création d'une nouvelle version, contrainte d'unicité de
la version active). Évolution future ajoutée en §8 (interface d'administration
une fois le rôle `admin` introduit).

**Point de vigilance méthodologique** : ce type de trou (principe énoncé sans
mécanisme concret) n'est détectable ni par grep de contradiction, ni par
vérification de numérotation — seule une lecture questionnant "comment cela
se fait-il concrètement ?" sur chaque affirmation de principe le révèle. Une
note complémentaire est ajoutée dans `meta.md` §3.5 à ce sujet.

---

### 2026-07-31 — Rédaction de 07-mesure-performance.md et 08-post-mortem.md

**Déclencheur** : rédaction de la boucle de feedback finale (mesure et
amélioration continue), suite logique après `06-publication-api.md`.

**Modification de cohérence sur 11-backend-api.md** : les endpoints
`POST /articles/{id}/review` et `POST /social-posts/{id}/review` ont été
précisés pour accepter optionnellement `correction_type`/`summary`, condition
nécessaire pour que `08-post-mortem.md` puisse créer un enregistrement
`corrections` au moment même de la revue (plutôt que via une analyse a
posteriori séparée). Décision de conception : cette saisie reste **optionnelle**
en v1, pour ne pas alourdir le flux de revue humaine (cf.
`08-post-mortem.md` §5).

**Incohérence détectée et corrigée pendant la rédaction** : la table de
correspondance fichier/valeur technique de `09-stockage.md` §4 associe
`08-post-mortem.md` à la valeur `post_mortem`, ce qui pouvait laisser croire à
une étape de pipeline automatisée équivalente aux autres composants. Or
`08-post-mortem.md` explicite que la boucle est pilotée manuellement en v1,
sans étape cron dédiée. **Corrigé** : ajout d'une clarification explicite —
la valeur `post_mortem` est réservée pour un usage futur (notamment si
l'évolution "analyse automatique par LLM" est implémentée), pas utilisée comme
étape de pipeline actuelle.

**Vérifié** :
1. Numérotation continue dans les deux fichiers.
2. Valeur `component = performance_measurement` cohérente avec la table de
   correspondance de `09-stockage.md` §4.
3. Enum `correction_type` utilisé dans `08-post-mortem.md` identique à celui
   centralisé dans `09-stockage.md` §4 (`ton`, `fait_errone`, `structure`,
   `accroche`, `sourcing`, `autre`).
4. Distinction explicite actée entre `metrics` (engagement du contenu publié)
   et `llm_calls` (coût de production) dans `07-mesure-performance.md` §5 —
   pas de fusion de ces deux préoccupations dans une même table, conforme au
   schéma déjà posé dans `09-stockage.md`.
5. Toutes les tables référencées (`metrics`, `corrections`, `reviews`,
   `publications`) existent.

**Action** : fichiers livrés cohérents après correction. Le corpus des 15
composants approche sa complétude — restent `10-orchestration-jobs.md`,
`12-frontend-web.md`, `15-deploiement.md`.

---

### 2026-07-31 — Rédaction de 05-revue-humaine.md et 06-publication-api.md

**Déclencheur** : rédaction de la gate de validation et de la publication,
suite logique après la chaîne de génération.

**Décisions de conception actées en cours de rédaction** :
1. **Cascade de rejet** : le rejet d'un article entraîne le rejet automatique
   de tous les `social_posts` qui en dérivent (ils perdent leur pertinence).
2. **Édition = approbation implicite** : l'action `edited` sur un article ou un
   post applique le contenu corrigé et fait passer directement le statut à
   `approved`, sans exiger une seconde action `approved` explicite — choix fait
   pour limiter les frictions côté utilisateur, à documenter comme comportement
   attendu (pas une simplification silencieuse).
3. **Limitation v1 explicitement documentée** : l'édition de l'article
   n'entraîne pas de régénération automatique des posts sociaux déjà générés à
   partir de la version initiale — risque de dérive de cohérence signalé à
   l'utilisateur comme limitation connue, pas comme un oubli, avec régénération
   automatique notée en évolution future.
4. **Clarification sémantique de `runs.status = completed`** : ce statut
   signifie que l'orchestration a traversé le pipeline sans erreur technique,
   **pas** que le contenu a été publié — un rejet humain conduit aussi à
   `completed`. Cette distinction est documentée explicitement pour éviter une
   mauvaise lecture des tableaux de bord futurs (`12-frontend-web.md`).
5. **Défense en profondeur** : `06-publication-api.md` revérifie
   `content_status = approved` au moment de l'exécution réelle, même si
   `11-backend-api.md` l'a déjà vérifié à la requête HTTP — utile en cas
   d'exécution asynchrone où l'état pourrait changer entre-temps.

**Vérifié** :
1. Numérotation continue dans les deux fichiers.
2. Toutes les valeurs de statut utilisées (`approved`/`rejected`/`edited` pour
   `reviews.action` et `content_status`, `pending`/`published`/`failed` pour
   `publication_status`, `waiting_review`/`completed` pour `run_status`)
   correspondent aux enums centralisés dans `09-stockage.md` §4.
3. Tables référencées (`reviews`, `publications`, `social_posts`, `articles`)
   toutes existantes.
4. Valeurs `component` (`human_review`, `publication`) cohérentes avec la table
   de correspondance ajoutée dans `09-stockage.md` §4 — **erreur trouvée et
   corrigée** : `05-revue-humaine.md` ne mentionnait pas sa valeur technique
   `human_review` dans sa section Interfaces, contrairement au pattern déjà
   suivi par `06-publication-api.md`. Ajouté avant livraison.

**Action** : fichiers livrés cohérents après correction.

---

### 2026-07-31 — Anglicisation des valeurs `component`/`current_step`, renommage `veille_signals`

**Déclencheur** : l'utilisateur signale `veille_signals` comme identifiant
technique franglais.

**Action 1** : renommage systématique `veille_signals` → `monitoring_signals`
et `veille_signal_id` → `monitoring_signal_id` dans l'ensemble du dossier
`specs/` (6 fichiers impactés), vérifié par grep de non-régression.

**Analyse complémentaire** : détection de deux valeurs supplémentaires
potentiellement concernées, de nature différente — `component = 'veille'` /
`'declinaison_sociale'` (valeurs de champ, pas de tokens composés
franco-anglais). Distinction proposée à l'utilisateur entre identifiant composé
mélangeant les langues (`veille_signals`, un vrai problème) et valeur
entièrement en français fonctionnant comme du vocabulaire métier (a priori
acceptable selon la convention posée précédemment, `meta.md` §3.6). L'utilisateur
a tranché pour une anglicisation complète, y compris de ces valeurs.

**Action 2** : ajout d'une table de correspondance explicite dans
`09-stockage.md` §4 entre le nom de fichier composant (resté en français,
cohérent avec la convention de nommage documentaire) et la valeur technique
`component`/`current_step` (désormais en anglais) :
`monitoring`, `editorial_calendar`, `article_generation`, `social_repurposing`,
`human_review`, `publication`, `performance_measurement`, `post_mortem`,
`orchestration`. Corrigé dans `09-stockage.md` (3 occurrences),
`03-generation-article.md` (1) et `04-declinaison-sociale.md` (1). Vérifié
qu'aucune ancienne valeur française résiduelle ne subsiste dans un contexte de
valeur de champ (les références de fichiers/composants en prose, elles, restent
volontairement en français).

**Point de vigilance ajouté** : `05-revue-humaine.md`, `06-publication-api.md`,
`07-mesure-performance.md`, `08-post-mortem.md` et `10-orchestration-jobs.md`
(non encore rédigés) devront utiliser ces valeurs anglaises exactes
(`human_review`, `publication`, `performance_measurement`, `post_mortem`,
`orchestration`) partout où ils mentionnent `component`/`current_step` — pas
de nouvelle variante introduite à la rédaction.

---

### 2026-07-31 — Rédaction de 01-veille.md, 02-calendrier-editorial.md, 03-generation-article.md, 04-declinaison-sociale.md

**Déclencheur** : rédaction de la chaîne de génération complète, dans l'ordre
recommandé par `index.md` §6.

**Décision d'architecture actée en cours de rédaction** : la recherche web est
réalisée par une intégration dédiée dans `01-veille.md` (API de recherche
tierce), indépendamment du fournisseur LLM. Conséquence positive pour la
cohérence : `03-generation-article.md` n'a pas besoin de garantir une capacité
de recherche web homogène entre fournisseurs dans son interface d'abstraction
LLM — elle reçoit un contexte déjà constitué et produit du texte, ce qui est une
capacité commune à tous les fournisseurs considérés. Ce point avait été identifié
comme risque potentiel lors de l'ajout du principe multi-fournisseur
(cf. entrée du 2026-07-31 sur la généralisation LLM) ; il est maintenant résolu
par construction plutôt que laissé en suspens.

**Point non résolu, signalé explicitement (pas une incohérence, un choix
d'implémentation encore ouvert)** : `01-veille.md` §5 introduit un besoin de
credential "infrastructure" (clé d'API de recherche web) qui **ne suit pas** le
modèle `credential_references` par utilisateur défini dans
`09-stockage.md`/`14-configuration-secrets.md`. Décision prise sur le moment
(pas une incohérence à corriger, un choix de conception explicite) : ce
credential est géré comme un secret d'infrastructure global via Secret Manager,
hors du schéma multi-tenant, provisionné au déploiement. À documenter dans
`15-deploiement.md` quand ce fichier sera rédigé — point de vigilance ajouté.

**Vérifié** :
1. Numérotation des sections continue dans les 4 fichiers, sans trou ni doublon.
2. Toutes les tables et numéros de section `§5.x` cités (`sources` §5.5,
   `monitoring_signals` §5.6, `editorial_topics` §5.7, `articles` §5.10,
   `article_sources` §5.11, `social_posts` §5.12, `llm_calls` §5.13,
   `credential_references` §5.4) pointent vers les bonnes tables dans
   `09-stockage.md` — vérifié par recomparaison systématique avec la table des
   matières réelle du fichier.
3. Les valeurs de statut utilisées (`a_traiter`/`planifie`/`traite`,
   `draft`) correspondent aux enums centralisés.

**Trouvé** : une erreur de référence croisée dans `04-declinaison-sociale.md`
§4 — le texte renvoyait vers "§4 de ce fichier" pour l'interface d'abstraction
LLM, alors que cette interface est définie dans `03-generation-article.md` §4,
pas dans le fichier courant. **Corrigé** avant livraison.

**Action** : fichiers livrés cohérents après correction. Point de vigilance
ajouté pour `15-deploiement.md` (provisionnement du secret de recherche web) et
pour `10-orchestration-jobs.md` (doit orchestrer l'échec explicite en cas de
credential LLM utilisateur invalide, sans fallback automatique en v1, comme
précisé dans `03-generation-article.md` §6).

---

### 2026-07-31 — Incohérence détectée par l'utilisateur : endpoint `/me/thematique` en français

**Déclencheur** : relecture de `11-backend-api.md` par l'utilisateur, qui note
que cet endpoint (et les champs associés) rompt avec la convention "identifiants
techniques en anglais" respectée partout ailleurs.

**Analyse** : incohérence de nommage introduite dès `09-stockage.md`
(`thematique_label`, `thematique_scope`), propagée ensuite dans
`13-auth-multi-tenant.md` et `11-backend-api.md`. Le grep de cohérence effectué
lors de la rédaction de ces fichiers avait vérifié l'existence des champs et la
cohérence des valeurs, mais pas la **convention linguistique de nommage** — un
type de vérification qui n'était pas encore explicite dans la discipline
appliquée jusqu'ici.

**Convention clarifiée (et déjà respectée ailleurs, à formaliser)** :
- Identifiants techniques (tables, champs, routes d'API) → **anglais**.
- Valeurs métier/enum (ex. `tech_numerique`, `actualite_chaude`, `fait_errone`)
  → **français**, car ce sont des valeurs métier propres à un contexte
  francophone, pas des identifiants de code. `tech_numerique` (valeur de
  `theme_scope`) est donc conservé tel quel — cohérent avec les autres valeurs
  d'enum déjà en français dans `09-stockage.md` (`source_category`,
  `correction_type`).

**Action** : renommage systématique (`sed` sur l'ensemble du dossier `specs/`) :
- `thematique_label` → `theme_label`
- `thematique_scope` → `theme_scope`
- `/me/thematique` → `/me/theme`

Fichiers impactés et corrigés : `09-stockage.md`, `11-backend-api.md`,
`13-auth-multi-tenant.md`, `coherence-log.md` (occurrences historiques dans les
entrées précédentes). Vérifié par grep qu'aucune occurrence technique
résiduelle en français ne subsiste.

**Point ouvert clos.**

---

### 2026-07-31 — Incohérence détectée par l'utilisateur : absence de métriques article

**Déclencheur** : relecture de `11-backend-api.md` par l'utilisateur, qui note
l'absence d'un endpoint `/articles/{id}/metrics` symétrique à
`/social-posts/{id}/metrics`.

**Analyse** : incohérence réelle mais qui remonte plus loin que la rédaction de
`11-backend-api.md` — elle vient de `09-stockage.md`, où la table `metrics` est
structurellement rattachée à `publication_id` (donc uniquement aux posts sociaux
publiés via API). L'article lui-même n'a jamais eu de mécanisme de "publication"
défini dans le système (pas de blog/CMS identifié, pas d'intégration Analytics),
alors que la phase de brainstorm initiale (tout début de la session) mentionnait
pourtant des métriques d'article (temps de lecture, taux de scroll, backlinks).
Ce point n'avait pas été retranscrit comme un manque explicite lors de la
rédaction de `09-stockage.md` — la relecture croisée effectuée à l'époque a
vérifié la cohérence interne du schéma, mais pas sa complétude par rapport aux
exigences formulées en tout début de conversation. **Limite de la méthode de
relecture actuelle identifiée** : le grep de cohérence détecte les
contradictions entre fichiers, mais pas les omissions par rapport à des
exigences formulées loin en amont dans la conversation — à traiter comme point
de vigilance méthodologique (voir `meta.md`).

**Décision (arbitrage utilisateur)** : les métriques de performance de l'article
lui-même restent hors scope v1, faute de mécanisme de diffusion/collecte défini.
Documenté comme évolution future explicite.

**Action** :
- `09-stockage.md` §5.16 (`metrics`) : ajout d'une note de périmètre explicite.
- `11-backend-api.md` §3.10 : ajout d'une note "absence volontaire" de
  l'endpoint correspondant, avec renvoi vers §7.
- `11-backend-api.md` §7 : ajout de l'évolution future détaillée (nécessite de
  définir la plateforme de diffusion de l'article avant toute collecte
  automatique).

**Point ouvert clos.**

---

### 2026-07-31 — Rédaction de 11-backend-api.md

**Déclencheur** : rédaction du composant backend, suite logique après
`13-auth-multi-tenant.md` (qui annonçait la dépendance `get_current_user` à
documenter ici) et `14-configuration-secrets.md`.

**Vérifié** :
1. Numérotation des sections continue (1 à 7), pas de trou ni doublon.
2. Toutes les valeurs de statut mentionnées dans les descriptions d'endpoints
   (`a_traiter`/`planifie`/`traite` pour `editorial_topics`, `approved`/
   `rejected`/`edited` pour l'action de revue, `pending`/`published`/`failed`
   pour `publication_status`, `approved` pour `content_status`, `running` pour
   `run_status`) correspondent exactement aux enums centralisés dans
   `09-stockage.md` §4 et au détail des tables §5 — aucune valeur inventée.
2bis. Distinction vérifiée entre `reviews.action = edited` (une action de revue)
   et `content_status` (qui n'a pas de valeur `edited`) — pas de confusion entre
   les deux enums dans le texte rédigé.
3. Toutes les tables référencées (`article_sources`, `monitoring_signals`,
   `editorial_topics`, `reviews`, `publications`, `llm_calls`, `corrections`,
   `user_llm_configs`) existent bien dans `09-stockage.md`.
4. La promesse faite dans `13-auth-multi-tenant.md` §5 ("documenté dans
   `11-backend-api.md` comment `get_current_user` est appliqué à chaque
   endpoint") est tenue : section 4 du présent fichier couvre ce point, y
   compris la règle 404-plutôt-que-403 pour ne pas confirmer l'existence d'une
   ressource d'un autre tenant.

**Trouvé** : aucune incohérence.

**Action** : aucune correction nécessaire.

**Point de vigilance ajouté pour la suite** : `05-revue-humaine.md` et
`06-publication-api.md` devront rester alignés avec les contrats d'endpoints
définis ici (`POST /articles/{id}/review`, `POST /social-posts/{id}/publish`),
notamment sur la règle "publication uniquement si `content_status = approved`,
409 sinon" — ne pas la redéfinir différemment dans ces fichiers.

---

### 2026-07-31 — Rédaction de 13-auth-multi-tenant.md et 14-configuration-secrets.md

**Déclencheur** : rédaction des deux composants transverses "fondations"
(identité/session, credentials), prévus juste après `09-stockage.md` dans l'ordre
d'implémentation.

**Modification préalable de 09-stockage.md** : ajout de la table `auth_sessions`
(§5.2, manquante jusqu'ici — aucun composant n'avait encore eu besoin de modéliser
les sessions). Renumérotation en cascade des sections 5.3 à 5.16 → 5.4 à 5.17,
effectuée par script pour éviter une erreur manuelle. Vérifié après coup qu'aucune
référence textuelle à un ancien numéro de section ne subsistait ailleurs dans le
fichier.

**Incohérence détectée pendant la rédaction (auto-corrigée)** : `14-configuration-secrets.md`
passait directement de la section "1. Rôle" à "3. Types de credentials couverts",
la section "2. Principes" ayant été omise à la rédaction. Détecté par relecture
systématique de la numérotation (`grep "^## [0-9]"`) avant livraison. **Corrigé** :
section 2 ajoutée (principes d'isolation, de non-persistance des secrets, et de
traçabilité du statut), cohérente avec le contenu déjà écrit dans les sections
suivantes.

**Vérifié** :
1. Toutes les tables citées (`users`, `auth_sessions`, `user_llm_configs`,
   `credential_references`) existent bien dans `09-stockage.md`.
2. Les valeurs de statut utilisées dans `14-configuration-secrets.md`
   (`valid`, `expired`, `revoked`) correspondent exactement à celles définies
   dans `09-stockage.md` §5.4 (`credential_references.status`) — pas de valeur
   inventée en cours de rédaction.
3. La convention de nommage `purpose` (`llm_<provider>`, `<platform>_oauth`)
   proposée dans `14-configuration-secrets.md` est dérivable des enums
   `llm_provider` et `social_platform` définis dans `09-stockage.md` §4 — pas de
   nomenclature parallèle introduite.
4. Les liens et numéros de composants (13, 14) correspondent exactement à la
   table des composants de `index.md`.

**Trouvé** : deux erreurs (numérotation de sections dans les deux fichiers),
toutes deux détectées et corrigées avant livraison. Aucune incohérence de fond
(schéma de données, contrats entre composants) détectée.

**Action** : fichiers livrés cohérents. Point de vigilance conservé pour la
suite : `11-backend-api.md` devra documenter précisément comment la dépendance
d'authentification (`get_current_user`) est appliquée à chaque endpoint, comme
annoncé dans `13-auth-multi-tenant.md` §5.

---

### 2026-07-31 — Ajout du suivi de consommation/coût LLM dans 09-stockage.md

**Déclencheur** : demande d'ajout d'un suivi de la consommation en tokens et,
éventuellement, des coûts d'API associés.

**Modification** : ajout de la table `llm_calls` (§5.12), journalisant un
enregistrement par appel LLM effectif (tokens in/out, coût estimé, fournisseur,
modèle, composant appelant, run et contenu concerné).

**Incohérence détectée pendant l'édition (auto-corrigée)** : le remplacement de
texte pour insérer `llm_calls` a fait sauter par erreur le header
`### 5.12 \`reviews\`` (devenu orphelin de titre). Détecté par relecture
immédiate du fichier après édition, avant livraison. **Corrigé** : header
restauré et renuméroté en `### 5.13`, toutes les sections suivantes
(`publications`, `metrics`, `corrections`) renumérotées en conséquence
(5.14 → 5.16). Vérifié ensuite par script (`grep` + `sort -n | uniq -c`) que la
séquence 5.1 à 5.16 est complète, sans trou ni doublon.

**Vérifié** :
- Cohérence entre la liste des domaines (§3) et le détail des tables (§5) :
  `llm_calls` bien référencée dans les deux.
- Schéma relationnel simplifié (§6) et index recommandés (§7) mis à jour pour
  inclure `llm_calls`.
- Nouveau point de vigilance ajouté en §9 : `03-generation-article.md` et
  `04-declinaison-sociale.md` devront chacun logger un enregistrement `llm_calls`
  par appel réel (pas d'agrégation), condition nécessaire pour que
  `07-mesure-performance.md` puisse calculer un coût par contenu/semaine/utilisateur.

**Action** : fichier corrigé et re-livré, cohérent de bout en bout.

---

### 2026-07-31 — Rédaction de 09-stockage.md

**Déclencheur** : premier fichier composant détaillé rédigé (schéma PostgreSQL
multi-tenant), servant de référence de nommage pour tous les fichiers suivants.

**Vérifié** :
1. Les 15 liens `components/*.md` listés dans `index.md` (section 5) correspondent
   exactement aux noms de fichiers utilisés en interne dans `09-stockage.md`
   (section 9, "Points de vigilance pour les composants consommateurs").
2. Cohérence du concept de thématique : `index.md` définit la thématique comme un
   attribut de l'utilisateur (v1 : une thématique par utilisateur, périmètre
   restreint `tech_numerique`). `09-stockage.md` traduit ça en deux colonnes sur
   `users` (`theme_label`, `theme_scope`), sans introduire de table
   séparée qui aurait suggéré une relation many-to-many — cohérent avec le choix v1.
3. Les enums potentiellement partagés entre composants (`run_status`,
   `content_status`, `publication_status`, `llm_provider`, `social_platform`,
   `source_category`, `correction_type`) ont été centralisés dans une seule section
   (§4) de `09-stockage.md`, pour éviter toute redéfinition divergente dans les
   fichiers composants à venir.
4. Le principe "pas de secret en base" (posé implicitement lors de l'échange sur
   Scaleway Secret Manager) est respecté : `credential_references` ne stocke qu'un
   identifiant de secret (`secret_manager_ref`), jamais de valeur.

**Trouvé** : aucune incohérence avec `index.md`.

**Action** : aucune correction nécessaire. Points de vigilance formalisés dans
`09-stockage.md` §9, à recontrôler à chaque nouveau fichier composant rédigé.

**Nouveau point de vigilance ajouté** : le champ `article_sources` est une table de
jointure, pas une simple colonne — `01-veille.md` et `03-generation-article.md`
devront tous deux la référencer de façon cohérente pour tracer quels signaux de
veille ont nourri quel article.

---

### 2026-07-31 — Généralisation LLM multi-fournisseur dans index.md

**Déclencheur** : ajout du principe "fournisseur LLM paramétrable" dans `index.md`
(principes directeurs, stack, composants 3 et 14).

**Vérifié** : recherche de toutes les occurrences de "Anthropic"/"API Anthropic" dans
`index.md` pour m'assurer qu'aucune mention ne présentait Anthropic comme fournisseur
unique/en dur, en contradiction avec le nouveau principe d'abstraction.

**Trouvé** :
- Objectif du système (section 1) : mentionnait encore "génération assistée par
  l'API Anthropic" — incohérent avec le principe d'abstraction introduit juste après.
- Schéma de flux (section 3), étape `generation-article` : mentionnait "appel API
  Anthropic" — même incohérence.

**Action** : les deux occurrences corrigées pour refléter l'interface d'abstraction
multi-fournisseur, avec Anthropic comme fournisseur par défaut v1 (formulation
alignée sur les principes directeurs et le tableau de stack).

**Mentions conservées volontairement** (validées avec l'utilisateur) : les
références à Anthropic comme fournisseur par défaut en v1 dans les principes
directeurs, le tableau de stack, et les descriptions des composants 3 et 14 —
cohérentes avec le principe "Anthropic par défaut, autres fournisseurs
branchables ensuite".

---

## Points ouverts

*(aucun point ouvert à ce stade)*

## Points de vigilance à surveiller pour la suite

À vérifier systématiquement lors de la rédaction des prochains fichiers composants :

- **Contrat de sortie `generation-article` → entrée `declinaison-sociale`** : le
  format exact de l'article produit (champs, structure) doit être identique à ce que
  `declinaison-sociale` déclare consommer.
- **Enums de statut partagés** : les statuts utilisés par `revue-humaine`
  (ex. brouillon / en revue / validé / rejeté), `orchestration-jobs` (ex. étape en
  cours / terminée / échouée) et `publication-api` (ex. en attente / publié / échec)
  doivent être définis une seule fois dans `stockage` et réutilisés à l'identique
  partout ailleurs — pas de redéfinition divergente dans un fichier composant.
- **Nom des tables/entités** : dès que `09-stockage.md` sera écrit, tous les fichiers
  composants ultérieurs (et `index.md` si besoin) devront utiliser exactement les
  mêmes noms de tables/entités, pas de synonymes (ex. ne pas dire "sujet" dans un
  fichier et "topic" dans un autre pour désigner la même entité).
- **Interface d'abstraction LLM** : le contrat exact (méthodes, paramètres, format de
  réponse) doit être défini une seule fois — probablement dans
  `03-generation-article.md` — et réutilisé sans variation dans `14-configuration-secrets.md`
  et `10-orchestration-jobs.md`.
- **Granularité "par utilisateur" vs "par thématique"** : `index.md` introduit la
  thématique comme un attribut de l'utilisateur (v1 : un utilisateur = une
  thématique). À vérifier que `09-stockage.md`, `02-calendrier-editorial.md` et
  `01-veille.md` respectent bien ce même modèle (pas de notion implicite de
  "plusieurs thématiques par utilisateur" qui contredirait ce choix v1).
- **Numérotation des sections/sous-sections** : après chaque édition qui insère
  ou déplace une section (dans un fichier composant ou dans `09-stockage.md`),
  vérifier systématiquement par script (`grep -n "^## "` ou `"^### "` + tri) que
  la séquence est continue, sans trou ni doublon, avant de livrer le fichier —
  deux erreurs de ce type ont déjà été commises et corrigées lors de la
  rédaction (cf. entrées du 2026-07-31).
