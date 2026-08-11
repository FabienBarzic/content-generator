#!/usr/bin/env node
// Regenere `src/lib/api/schema.d.ts` depuis le schema OpenAPI du backend.
//
// `17-pratiques-ingenierie.md#dry` : le schema OpenAPI est le contrat de
// reference entre backend et frontend — ces types ne doivent jamais etre
// retapes a la main. Deux etapes :
//   1. `backend/app/cli/export_openapi_schema.py` ecrit le schema dans
//      `frontend/openapi/schema.json`, sans demarrer de serveur ni joindre
//      une base de donnees (construit uniquement depuis les routes/modeles
//      Pydantic deja charges).
//   2. `openapi-typescript` transforme ce schema en types TypeScript purs
//      (`schema.d.ts`), consommes par `openapi-fetch` (`src/lib/api/client.ts`).
//
// Ecrit en Node plutot qu'en script shell : portable entre le Git Bash et
// PowerShell utilises en developpement, et entre les runners CI.

import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const frontendRoot = path.resolve(fileURLToPath(import.meta.url), "..", "..");
const backendRoot = path.resolve(frontendRoot, "..", "backend");
const schemaPath = path.join(frontendRoot, "openapi", "schema.json");
const typesPath = path.join(frontendRoot, "src", "lib", "api", "schema.d.ts");

console.log("1/2 — export du schema OpenAPI depuis le backend...");
execFileSync(
  "uv",
  ["run", "python", "-m", "app.cli.export_openapi_schema", schemaPath],
  { cwd: backendRoot, stdio: "inherit" },
);

console.log("2/2 — generation des types TypeScript...");
const openapiTypescriptCli = path.join(
  frontendRoot,
  "node_modules",
  "openapi-typescript",
  "bin",
  "cli.js",
);
execFileSync(
  process.execPath,
  [openapiTypescriptCli, schemaPath, "--output", typesPath],
  { cwd: frontendRoot, stdio: "inherit" },
);

console.log(`Types a jour : ${path.relative(frontendRoot, typesPath)}`);
