# Composant 14 — Configuration & secrets

## 1. Rôle {#role}

Gérer le cycle de vie des credentials nécessaires au système — clés API des
fournisseurs LLM et tokens OAuth des plateformes sociales — pour chaque
utilisateur, en s'appuyant sur Scaleway Secret Manager comme unique lieu de
stockage de la valeur du secret. La base applicative (`09-stockage.md`) ne
conserve jamais qu'une **référence** vers le secret, jamais sa valeur.

## 2. Principes {#principes}

- **Aucune valeur de secret en base applicative, jamais.** `credential_references`
  (cf. `09-stockage.md`, table `credential_references`) ne stocke qu'un `secret_manager_ref`, jamais une
  clé API ou un token en clair.
- **Isolation par utilisateur** : chaque credential est scopé à un `user_id`, y
  compris pour un même fournisseur — pas de credential partagé entre
  utilisateurs, même si plusieurs utilisateurs choisissent le même fournisseur
  LLM.
- **Traçabilité du statut** : tout credential a un statut explicite (`valid`,
  `expired`, `revoked`) qui conditionne son utilisation par les composants
  consommateurs — aucun composant ne doit tenter d'utiliser un credential dont
  le statut n'est pas `valid`.

## 3. Types de credentials couverts {#types-de-credentials-couverts}

| `purpose` (valeur stockée dans `credential_references.purpose`) | Nature | Fournisseur |
|---|---|---|
| `llm_anthropic` | Clé API | Anthropic |
| `llm_openai` | Clé API | OpenAI |
| `llm_deepseek` | Clé API | DeepSeek |
| `llm_mistral` | Clé API | Mistral |
| `linkedin_oauth` | Token OAuth2 (access + refresh) | LinkedIn |
| `twitter_oauth` | Token OAuth2 (access + refresh) | Twitter/X |

**Convention de nommage** : `purpose` suit le pattern `llm_<provider>` pour les
fournisseurs LLM (où `<provider>` correspond exactement à une valeur de l'enum
`llm_provider` défini dans `09-stockage.md#enums-centralises`) et `<platform>_oauth` pour les
réseaux sociaux (où `<platform>` correspond exactement à une valeur de l'enum
`social_platform`). Cette convention doit être respectée pour tout nouveau
fournisseur ajouté, afin de garder `purpose` dérivable automatiquement des enums
existants plutôt que d'introduire une nomenclature parallèle.

## 4. Cycle de vie d'un credential {#cycle-de-vie-d-un-credential}

### 4.1 Clés API LLM (Anthropic, OpenAI, DeepSeek, Mistral) {#cles-api-llm-anthropic-openai-deepseek-mistral}

1. L'utilisateur saisit une clé API dans le frontend (à l'onboarding via
   `13-auth-multi-tenant.md`, ou ultérieurement depuis les paramètres).
2. Le backend effectue un **appel de validation minimal** (ex. requête légère à
   l'API du fournisseur) avant sauvegarde, pour détecter immédiatement une clé
   invalide plutôt qu'à la prochaine génération hebdomadaire.
3. Si valide : le backend écrit la clé dans Scaleway Secret Manager sous un
   identifiant structuré (voir #convention-de-nommage-cote-secret-manager), reçoit une référence, et crée
   l'enregistrement `credential_references` (`status = valid`) puis, si
   applicable, le `user_llm_configs` correspondant.
4. La clé en clair n'est à aucun moment persistée en base applicative ni écrite
   en log — elle ne transite en clair que le temps de l'appel de validation et
   de l'écriture dans Secret Manager.

### 4.2 Tokens OAuth (LinkedIn, Twitter/X) {#tokens-oauth-linkedin-twitter-x}

1. Flow OAuth2 standard initié depuis le frontend : redirection vers la
   plateforme, autorisation par l'utilisateur, callback vers le backend avec un
   code d'autorisation. **Sécurité obligatoire** : un paramètre `state`
   aléatoire, signé et à usage unique est généré avant la redirection, et
   strictement vérifié au callback — sinon rejet explicite et entrée
   `audit_log` (`event_type = oauth_callback_rejected`). Détail de la
   mitigation résumée dans `16-securite-transverse.md#synthese-des-risques-et-mitigations` (table de synthèse).
2. Le backend échange ce code contre un access token + refresh token auprès de
   la plateforme.
3. Les deux tokens sont écrits dans Secret Manager (une seule entrée secret
   regroupant access + refresh, ou deux entrées séparées — choix
   d'implémentation à trancher dans le code, sans impact sur le schéma
   `credential_references` qui ne référence qu'un `secret_manager_ref` par
   `purpose`).
4. `credential_references` est créé avec `status = valid`.
5. **Renouvellement** : lorsque l'access token expire, le composant appelant
   (`06-publication-api.md` ou `07-mesure-performance.md`) déclenche un
   rafraîchissement via le refresh token, et la valeur en Secret Manager est
   mise à jour silencieusement (sans changer le `secret_manager_ref`, sans
   action utilisateur).
6. Si le refresh token lui-même est expiré ou révoqué côté plateforme :
   `credential_references.status` passe à `expired`. Le run correspondant
   (`orchestration-jobs`) doit alors s'arrêter proprement à l'étape
   `publication-api` avec un message clair, et le frontend doit inviter
   l'utilisateur à reconnecter son compte.

### 4.3 Révocation manuelle {#revocation-manuelle}

- L'utilisateur peut révoquer un credential depuis les paramètres du frontend.
- Action : suppression du secret dans Secret Manager, `status = revoked` dans
  `credential_references`. **Pour les credentials OAuth**, appel explicite à
  l'endpoint de révocation de la plateforme concernée (LinkedIn/Twitter) —
  la seule mise à jour du statut en base ne suffit pas : sans cet appel, le
  token reste valide côté fournisseur malgré la révocation apparente côté
  application (cf. `16-securite-transverse.md#synthese-des-risques-et-mitigations`, table de synthèse).
- Toute tentative d'usage ultérieur doit échouer explicitement plutôt que
  silencieusement.

## 5. Accès en runtime {#acces-en-runtime}

- Les composants consommateurs (`03-generation-article.md`,
  `04-declinaison-sociale.md`, `06-publication-api.md`,
  `07-mesure-performance.md`) ne reçoivent **jamais** la valeur du secret en
  paramètre d'appel applicatif classique : ils demandent au module
  `configuration-secrets` de résoudre un `credential_reference_id` en valeur
  utilisable, au moment de l'appel, via l'API Secret Manager.
- La valeur récupérée ne doit pas être mise en cache au-delà de la durée du
  run en cours, et jamais persistée sur disque ou en base.
- Aucun log applicatif ne doit contenir la valeur d'un secret, y compris en cas
  d'erreur (les messages d'erreur doivent être nettoyés/tronqués avant
  journalisation).

## 6. Convention de nommage côté Secret Manager {#convention-de-nommage-cote-secret-manager}

Format recommandé : `user/{user_id}/{purpose}` (ex.
`user/3f2a.../llm_anthropic`), pour garantir l'isolement logique par utilisateur
et faciliter l'audit/la purge en cas de suppression de compte.

## 7. Sécurité {#securite}

- Principe du moindre privilège : les credentials Scaleway (IAM) utilisés par le
  backend pour accéder à Secret Manager sont scopés au strict nécessaire
  (lecture/écriture des secrets applicatifs, rien de plus).
- Rotation recommandée pour les clés API LLM saisies manuellement : rappel
  périodique à l'utilisateur (email ou notification frontend) si un credential
  n'a pas été renouvelé depuis une durée longue (ex. 12 mois) — évolution
  proche, à affiner.
- Toute erreur d'authentification renvoyée par un fournisseur (401/403) lors
  d'un appel doit déclencher automatiquement le passage de
  `credential_references.status` à `expired`, sans attendre une action
  utilisateur — **sauf pour un credential OAuth disposant d'un refresh
  token** (§4.2 ci-dessus) : un 401/403 y déclenche d'abord une tentative de
  rafraîchissement (`#tokens-oauth-linkedin-twitter-x`, point 5), `expired`
  n'intervenant que si ce rafraîchissement échoue lui-même (point 6) ou
  qu'aucun refresh token n'est disponible. Pour les credentials sans
  mécanisme de rafraîchissement (clés API LLM), cette règle s'applique donc
  directement, sans étape intermédiaire.

## 8. Interfaces avec les autres composants {#interfaces-avec-les-autres-composants}

- **`09-stockage.md`** : tables `credential_references`, `user_llm_configs`.
- **`13-auth-multi-tenant.md`** : déclenche la configuration du premier
  credential LLM en fin d'onboarding.
- **`03-generation-article.md` / `04-declinaison-sociale.md`** : résolvent un
  credential LLM au moment de l'appel au modèle.
- **`06-publication-api.md`** : résout les credentials OAuth LinkedIn/Twitter au
  moment de la publication.
- **`07-mesure-performance.md`** : résout les credentials OAuth pour interroger
  les API d'engagement.
- **`12-frontend-web.md`** : écrans de gestion des credentials (ajout,
  révocation, statut visible : valide/expiré/révoqué).
- **`15-deploiement.md`** : provisionnement de l'accès IAM du backend à
  Secret Manager.
