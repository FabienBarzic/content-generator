# Composant 13 — Auth multi-tenant

## 1. Rôle {#role}

Gérer l'identité des utilisateurs (inscription, connexion, sessions) et garantir
l'isolation stricte des données entre tenants à chaque requête traitée par
`backend-api`. Ce composant est un prérequis pour tous les autres : aucun
composant applicatif ne doit pouvoir accéder aux données d'un utilisateur sans
passer par le contexte d'authentification qu'il établit.

## 2. Périmètre v1 {#perimetre-v1}

- Un seul rôle applicatif : `user`. Pas de rôle admin/plateforme en v1 (noté comme
  évolution future en section 7).
- Un utilisateur = un compte = une thématique (cohérent avec `index.md` et
  `09-stockage.md`, table `users`).
- Authentification par email/mot de passe uniquement en v1. Pas de SSO
  (Google/Microsoft) prévu à ce stade — évolution future possible sans
  remettre en cause le schéma (le champ `password_hash` resterait nullable
  dans ce cas, à traiter le moment venu).

## 3. Modèle de données mobilisé {#modele-de-donnees-mobilise}

Ce composant s'appuie exclusivement sur les tables définies dans
`09-stockage.md` :
- `users` (table `users` de `09-stockage.md`) : identité, thématique, fournisseur LLM par défaut
- `auth_sessions` (table `auth_sessions` de `09-stockage.md`) : sessions actives, matérialisées par un refresh token
  haché

Aucune nouvelle table n'est introduite par ce composant.

## 4. Cycle de vie du compte {#cycle-de-vie-du-compte}

### 4.1 Inscription / onboarding {#inscription-onboarding}

1. Saisie email + mot de passe (frontend `12-frontend-web.md`).
2. Hash du mot de passe côté backend (Argon2id recommandé ; bcrypt acceptable en
   alternative), jamais de mot de passe en clair stocké ni loggé.
3. Étape de configuration de la thématique : saisie de `theme_label` en
   langage naturel, `theme_scope` fixé à `tech_numerique` en v1 (l'utilisateur
   ne choisit pas le scope, il est imposé par la restriction v1 — cf. `index.md#objectif-du-systeme`).
4. Étape de configuration du fournisseur LLM par défaut et de sa credential
   associée — délègue immédiatement à `14-configuration-secrets.md` (création
   d'une `credential_reference` puis d'un `user_llm_configs`) avant de considérer
   l'onboarding complet.
5. Un compte n'est utilisable pour lancer un run (`orchestration-jobs`) que si
   l'onboarding est complet (thématique définie + au moins un `user_llm_configs`
   actif avec credential valide).

### 4.2 Connexion {#connexion}

1. Vérification email/mot de passe.
2. Émission d'un **access token** (JWT, courte durée — 15 min recommandé) et d'un
   **refresh token** (longue durée — 30 jours recommandé), ce dernier haché et
   enregistré dans `auth_sessions`.
3. Transmission au frontend via cookies `httpOnly`, `Secure`, `SameSite=Strict` —
   pas de stockage du token en `localStorage`/`sessionStorage` côté navigateur,
   pour limiter l'exposition en cas de faille XSS.

### 4.3 Renouvellement de session {#renouvellement-de-session}

- L'access token expiré est renouvelé via le refresh token, à condition que la
  session correspondante dans `auth_sessions` ne soit ni expirée
  (`expires_at`) ni révoquée (`revoked_at IS NULL`).
- Rotation du refresh token à chaque renouvellement (ancien invalidé, nouveau
  émis) pour limiter l'impact d'un vol de refresh token.

### 4.4 Déconnexion / révocation {#deconnexion-revocation}

- Déconnexion explicite : `revoked_at` renseigné sur la session courante.
- Déconnexion globale ("déconnecter tous les appareils") : `revoked_at` renseigné
  sur toutes les sessions actives de l'utilisateur.
- Suppression de compte (RGPD) : un mécanisme — même simple, manuel côté
  support au départ — de suppression de compte et de purge des données doit
  exister **dès la v1**, pas seulement en évolution future : des données
  personnelles d'utilisateurs européens sont traitées dès le lancement (email,
  contenu généré, tokens OAuth). Une purge automatisée en self-service reste
  une évolution future (#evolution-future-hors-v1), mais l'absence totale de mécanisme ne l'est pas.
  Cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse) et #isolation-multi-tenant (évolution future).

### 4.5 Réinitialisation de mot de passe {#reinitialisation-de-mot-de-passe}

- Flux standard : demande par email → lien à usage unique et durée de vie courte
  (1h recommandé) → saisie nouveau mot de passe → invalidation de toutes les
  sessions actives (`auth_sessions.revoked_at`) par mesure de précaution.

## 5. Isolation multi-tenant {#isolation-multi-tenant}

**Principe non négociable** : chaque requête traitée par `backend-api` doit
résoudre le `user_id` **exclusivement à partir du contexte d'authentification**
(claim du JWT vérifié), jamais à partir d'un paramètre fourni par le client
(body, query string, header non signé).

Mécanisme recommandé pour FastAPI :
- Une dépendance (`Depends`) `get_current_user` qui décode et vérifie le JWT,
  charge l'utilisateur, et l'injecte dans chaque endpoint.
- Toute requête vers `stockage` (via SQLAlchemy) doit systématiquement filtrer
  sur `user_id = current_user.id` pour les tables qui portent cette colonne —
  pas d'exception, y compris pour des requêtes de debug ou d'administration
  temporaires.
- Aucune requête ne doit accepter un `user_id` en paramètre d'entrée pour
  déterminer les données à renvoyer (seul le token fait foi).

Ce mécanisme est un prérequis explicite pour `11-backend-api.md`, qui doit
documenter comment cette dépendance est appliquée à chaque endpoint.

## 6. Sécurité complémentaire {#securite-complementaire}

- **Rate limiting** sur les endpoints de connexion et de réinitialisation de mot
  de passe (protection brute force), à mettre en œuvre au niveau `backend-api`
  ou en amont (reverse proxy / Scaleway).
- **Verrouillage progressif** après un nombre défini de tentatives de connexion
  échouées (ex. 5 tentatives → verrouillage temporaire de 15 min) — paramètre à
  documenter dans `11-backend-api.md`.
- **HTTPS obligatoire** de bout en bout (imposé par le déploiement, cf.
  `15-deploiement.md`).
- **Pas de secret d'authentification en log applicatif** (mot de passe, JWT,
  refresh token en clair).
- **Journal d'audit** : les événements de connexion (`login_success`,
  `login_failure`), de demande de réinitialisation
  (`password_reset_requested`), et de gestion de session sont écrits dans
  `audit_log` (`09-stockage.md`, table `audit_log`, détail dans
  `16-securite-transverse.md#synthese-des-risques-et-mitigations`, table de synthèse).

## 7. Évolution future (hors v1) {#evolution-future-hors-v1}

- Rôle `admin` plateforme, pour du support utilisateur ou de la modération, avec
  accès restreint et audité aux données d'un tenant.
- SSO (Google, Microsoft).
- Authentification à deux facteurs (2FA).
- Suppression de compte self-service avec purge RGPD automatisée.

## 8. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`11-backend-api.md`** : consomme la dépendance d'authentification pour
  chaque endpoint, applique le filtrage `user_id` systématique.
- **`12-frontend-web.md`** : écrans de connexion, inscription, onboarding,
  réinitialisation de mot de passe ; gestion des cookies de session côté client.
- **`14-configuration-secrets.md`** : déclenché en fin d'onboarding pour la
  configuration du premier fournisseur LLM.
- **`09-stockage.md`** : tables `users`, `auth_sessions`.
