# Générateur de contenu marketing IA

Implémentation en cours. Le jalon 0 (environnement de développement local,
migrations, harnais de tests, CI) est posé ; le schéma de données arrive au
jalon 1.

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
