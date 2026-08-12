import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

const BACKEND_ROOT = path.resolve(__dirname, "..", "backend");

const FRONTEND_PORT = 3100;
const BACKEND_PORT = 8020;
// `localhost` et non `127.0.0.1` : le serveur de developpement Next 16
// bloque par defaut les requetes vers ses ressources `/_next/static/*` dont
// l'origine ne correspond pas a l'hote qu'il considere « local »
// (`allowedDevOrigins`) — `127.0.0.1` en fait partie, une suite pilotee avec
// cette IP echoue donc silencieusement au chargement des chunks JS.
const BACKEND_URL = `http://localhost:${BACKEND_PORT}`;
const FRONTEND_URL = `http://localhost:${FRONTEND_PORT}`;
// Port 5433 : alignement avec `docker-compose.yml` (developpement local, un
// PostgreSQL natif occupe deja 5432 sur ce poste). La CI expose son service
// Postgres sur le port standard 5432 — surchargeable via `E2E_DATABASE_URL`
// plutot que suppose identique aux deux endroits (`.github/workflows/ci.yml`).
const DATABASE_URL =
  process.env.E2E_DATABASE_URL ??
  "postgresql://postgres:postgres@localhost:5433/app_e2e";

/**
 * Suite E2E reservee aux 3 parcours critiques
 * (`17-pratiques-ingenierie.md#tests-end-to-end-playwright`) : onboarding,
 * revue humaine avec cascade de rejet, publication apres validation — jamais
 * un test par ecran.
 *
 * Les deux `webServer` tournent contre un backend **reel**, jamais contre un
 * mock HTTP : `dispatch()` (recherche web + LLM) et la publication basculent
 * automatiquement sur des doublures des que `APP_ENV=local`
 * (`app/services/dispatch_fixtures.py`, `app/services/publication_doubles.py`,
 * `app/services/providers.py`) — jamais d'appel reseau reel, sans jamais
 * mocker la couche HTTP que ces tests verifient justement.
 *
 * La base `app_e2e` est reinitialisee (drop/create/migrate) **avant** que le
 * backend ne demarre a chaque execution — chainee dans la meme commande
 * shell que `uvicorn`, pas dans un `globalSetup` separe, pour eliminer toute
 * course entre la reinitialisation et le premier appel accepte par le
 * serveur (`backend/scripts/reset_e2e_database.py`).
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: "html",
  timeout: 30_000,

  use: {
    baseURL: FRONTEND_URL,
    trace: "retain-on-failure",
  },

  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],

  webServer: [
    {
      command:
        "uv run python scripts/reset_e2e_database.py && " +
        `uv run uvicorn app.main:app --host 127.0.0.1 --port ${BACKEND_PORT}`,
      cwd: BACKEND_ROOT,
      url: `${BACKEND_URL}/health`,
      timeout: 60_000,
      // Toujours une base neuve : reutiliser un backend deja demarre
      // sauterait la reinitialisation et ferait heriter l'etat (comptes,
      // runs) d'une execution precedente.
      reuseExistingServer: false,
      env: {
        APP_ENV: "local",
        DATABASE_URL,
        FRONTEND_BASE_URL: FRONTEND_URL,
      },
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      command: `npx next dev --port ${FRONTEND_PORT}`,
      cwd: __dirname,
      url: FRONTEND_URL,
      timeout: 60_000,
      reuseExistingServer: !process.env.CI,
      env: {
        BACKEND_INTERNAL_URL: BACKEND_URL,
      },
      stdout: "pipe",
      stderr: "pipe",
    },
  ],
});
