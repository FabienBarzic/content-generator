# Composant 16 — Sécurité transverse

## 1. Rôle {#role}

Ce fichier est une **synthèse**, pas une nouvelle source de détail : chaque
mitigation listée ci-dessous est spécifiée en détail dans le fichier
composant concerné (c'est là qu'elle doit être lue et implémentée). Ce
document sert de vue d'ensemble pour vérifier que la sécurité a bien été
traitée comme un axe transverse, et regroupe les quelques points qui
n'appartiennent naturellement à aucun composant unique.

## 2. Synthèse des risques et mitigations {#synthese-des-risques-et-mitigations}

| Risque | Sévérité | Mitigation (résumé) | Détail |
|---|---|---|---|
| Injection de prompt indirecte via le contenu de veille | Critique | Contenu externe strictement délimité, jamais interprété comme instruction | `01-veille.md#securite-contenu-externe-non-fiable`, `03-generation-article.md#principes` |
| CSRF sur le flow OAuth (absence de `state`) | Critique | `state` aléatoire, signé, à usage unique, vérifié au callback | `14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` |
| Fuite de données cross-tenant via le contexte du prompt | Critique | Contexte de génération strictement scopé au `user_id` du run, vérifié par des tests d'isolation dédiés | `03-generation-article.md#principes`, `17-pratiques-ingenierie.md#tests-d-isolation-multi-tenant` |
| Abus de coût via déclenchement manuel illimité | Important | Quota de runs manuels par utilisateur/période | `11-backend-api.md#runs-orchestration` |
| Abus de la clé de recherche web partagée | Important | Quota de requêtes par utilisateur/run | `01-veille.md#securite-contenu-externe-non-fiable` |
| Révocation OAuth locale sans révocation côté fournisseur | Important | Appel explicite à l'endpoint de révocation de la plateforme | `14-configuration-secrets.md#revocation-manuelle` |
| RGPD non traité avant v1+ | Important | Suppression de compte (même manuelle) exigée dès v1 | `13-auth-multi-tenant.md#deconnexion-revocation` |
| Rate limiting limité aux endpoints d'authentification | Important | Étendu à l'ensemble de l'API | `11-backend-api.md#principes` |
| Absence de traçabilité des événements de sécurité | Important | Table `audit_log` dédiée (distincte de `reviews`/`corrections`) | `09-stockage.md`, table `audit_log` |
| Contenu généré affiché sans échappement (XSS) | Bonne pratique | Sanitization systématique au rendu | `12-frontend-web.md#principes` |

## 3. Principes transverses (ne se rattachent à aucun fichier unique) {#principes-transverses-ne-se-rattachent-a-aucun}

- **Défense en profondeur** : plusieurs mitigations de ce corpus se
  recoupent volontairement (ex. quota applicatif *et* alerte sur
  consommation anormale des `llm_calls`) — ne pas supprimer une protection
  au prétexte qu'une autre couvre déjà le même risque en théorie.
- **Moindre privilège** sur tous les accès techniques (IAM Scaleway vers
  Secret Manager, credentials LLM/OAuth) — principe déjà décliné localement
  dans `14-configuration-secrets.md#securite`, rappelé ici comme fil conducteur
  de l'ensemble du système, pas seulement de ce composant.

## 4. Points sans propriétaire naturel unique {#points-sans-proprietaire-naturel-unique}

Ces points n'ont pas de fichier composant auquel les rattacher clairement —
ils restent documentés ici :

- **SSRF** : si une évolution de `01-veille.md` va au-delà de l'API de
  recherche tierce pour fetcher directement des pages web, restreindre les
  cibles réseau accessibles (pas d'accès aux plages d'adresses internes).
- **Chiffrement au repos** : à vérifier et documenter explicitement comme
  prérequis de configuration pour PostgreSQL et Secret Manager
  (`15-deploiement.md`), plutôt que supposé implicitement acquis par défaut.

## 5. Évolution future (hors v1) {#evolution-future-hors-v1}

- Détection d'anomalie plus fine sur la consommation LLM (au-delà d'un seuil
  fixe, cf. table #synthese-des-risques-et-mitigations).
- 2FA (cf. `13-auth-multi-tenant.md#evolution-future-hors-v1`).
- Notification de connexion inhabituelle (nouvel appareil/IP).
- Purge RGPD automatisée en self-service (au-delà du mécanisme manuel de
  départ, cf. `13-auth-multi-tenant.md#evolution-future-hors-v1`).
