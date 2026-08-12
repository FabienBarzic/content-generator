# Générateur de contenu marketing IA

Implémentation en cours. Backend (stockage, auth, chaîne de génération, revue
humaine, publication, mesure, orchestration) et frontend web sont en place ;
voir `specs/coherence-log.md` pour l'avancement détaillé par jalon.

## Pour reprendre ce projet

1. Lire `CLAUDE.md` (instructions pour Claude Code).
2. Lire `specs/index.md` (vue d'ensemble et liste des composants).
3. `specs/coherence-log.md` documente l'historique des arbitrages — utile
   pour comprendre le *pourquoi* de certains choix, pas seulement le *quoi*.

## Développement local

### Prérequis

- Docker (base PostgreSQL locale)
- [uv](https://docs.astral.sh/uv/) (dépendances Python)
- Python 3.11+
- Node.js 25+ (frontend)

### Démarrage

```bash
# 1. Configuration — ne jamais committer .env
cp .env.example .env

# 2. Base de données
docker compose up -d

# 3. Dépendances backend
cd backend
uv sync

# 4. Migrations
uv run alembic upgrade head

# 5. API
uv run uvicorn app.main:app --reload
```

`GET http://localhost:8000/health` doit répondre
`{"status": "ok", "database": "ok"}`. Le schéma OpenAPI — contrat de référence
du frontend — est servi sur `/openapi.json`, la documentation interactive sur
`/docs`.

### Qualité

Les mêmes commandes que la CI, à lancer depuis `backend/` :

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict app
uv run pytest
```

Aucune de ces vérifications n'est optionnelle avant merge
(`specs/components/15-deploiement.md#ci-cd`).

Les tests créent, migrent et détruisent leur propre base
(`app_dev_test`) à chaque exécution : les migrations Alembic sont donc
vérifiées par la suite de tests elle-même, pas seulement au déploiement.

## Frontend web

Next.js, même origine que le backend en production (routage par chemin,
`/api/*`) — en développement, `next.config.ts` proxy `/api/*` vers le backend
local via `rewrites()`, ce qui évite toute configuration CORS et laisse les
cookies de session `SameSite=Strict` fonctionner tels quels
(`specs/components/13-auth-multi-tenant.md#connexion`).

```bash
cd frontend
npm install

# Types générés depuis le contrat OpenAPI du backend — jamais retapés à la
# main (specs/components/17-pratiques-ingenierie.md#dry). Nécessite `uv sync`
# déjà fait côté backend ; aucune base de données requise pour cette étape.
npm run generate:api-types

npm run dev
```

`http://localhost:3000` sert le frontend ; le backend doit tourner en
parallèle sur `http://localhost:8000` (démarrage ci-dessus).

### Qualité

```bash
npm run lint
npm run format:check
npm run typecheck   # regénère aussi les types de routes Next (`next typegen`)
npm run build
```

### Tests E2E (Playwright)

Réservés aux 3 parcours critiques — onboarding, revue humaine (approbation /
édition / rejet, cascade incluse), publication après validation
(`specs/components/17-pratiques-ingenierie.md#tests-end-to-end-playwright`) —
jamais un test par écran.

```bash
cd frontend
npx playwright install --with-deps chromium   # une seule fois
npm run test:e2e
```

La suite démarre elle-même un backend et un frontend dédiés
(`playwright.config.ts`, section `webServer`) contre une base PostgreSQL
`app_e2e` réinitialisée (drop/create/migrate) à chaque exécution
(`backend/scripts/reset_e2e_database.py`). Le backend y tourne en
`APP_ENV=local` : `dispatch()` (recherche web + LLM) et la publication
basculent alors automatiquement sur des doublures
(`backend/app/services/dispatch_fixtures.py`,
`backend/app/services/publication_doubles.py`) — la suite exerce le vrai
pipeline de bout en bout (déclenchement de run, génération, revue,
publication) sans jamais joindre un fournisseur LLM, un moteur de recherche
ou une plateforme sociale réels
(`specs/components/17-pratiques-ingenierie.md#interface-llm-mockable`).

## Structure

```
backend/
  app/          modèles, logique métier, API et jobs — un seul package
  alembic/      migrations de schéma
  prompts/      versions de prompt (source de vérité), une par composant
  tests/        harnais + tests
specs/          source de vérité fonctionnelle et technique
```

Le backend et les jobs d'orchestration partagent le même package `app` : ils
manipulent les mêmes modèles et la même interface LLM
(`specs/components/17-pratiques-ingenierie.md#dry`).

### Versions de prompt

Chaque fichier de `backend/prompts/{component}/vN.md` est la source de vérité
d'une version de prompt ; `prompt_versions` en est une copie synchronisée en
base, insérée `is_active = false` par une migration Alembic au déploiement
(`specs/components/03-generation-article.md#cycle-de-vie-des-versions-de-prompt`).
L'activer (ou revenir à une version antérieure) se fait par une commande
interne, jamais par un endpoint HTTP :

```bash
cd backend
uv run python -m app.cli.activate_prompt_version article_generation v2
```
