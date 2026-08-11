import createClient from "openapi-fetch";

import { ApiError, type ErrorResponseBody } from "./error";
import type { paths } from "./schema";

/**
 * Client HTTP unique, typé depuis le schéma OpenAPI généré
 * (`17-pratiques-ingenierie.md#dry`) — jamais d'appel `fetch` brut ailleurs
 * dans le code applicatif.
 *
 * `baseUrl: "/api"` : le frontend et le backend partagent la même origine
 * du point de vue du navigateur (`next.config.ts`, réécriture vers
 * `BACKEND_INTERNAL_URL`) — jamais d'URL absolue vers le backend ici, sinon
 * la politique de cookies `SameSite=Strict` déjà en place
 * (`13-auth-multi-tenant.md#connexion`) cesserait de s'appliquer.
 *
 * N'est appelé que depuis des Client Components (jalon 10,
 * `specs/coherence-log.md`) : toute la récupération de données passe par le
 * navigateur, jamais par un rendu serveur qui devrait rejouer manuellement
 * les cookies de la requête entrante.
 */
export const api = createClient<paths>({ baseUrl: "/api" });

interface FetchResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/**
 * Convertit le résultat `{data, error}` d'openapi-fetch en valeur ou en
 * `ApiError` levée — point de passage unique pour ne pas retester `error`
 * à chaque appel. Le succès se lit sur `response.ok`, jamais sur la
 * présence de `data` : un `204 No Content` (logout, suppression, revue de
 * confirmation) est un succès sans corps, pas une réponse vide anormale.
 */
export async function unwrap<T>(result: Promise<FetchResult<T>>): Promise<T> {
  const { data, error, response } = await result;
  if (!response.ok) {
    throw new ApiError(
      response.status,
      (error as ErrorResponseBody | undefined) ?? {
        error_code: "unknown_error",
        message: `Erreur inattendue (${response.status}).`,
      },
    );
  }
  return data as T;
}
