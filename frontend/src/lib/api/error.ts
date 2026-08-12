import type { components } from "./schema";

// `ErrorResponse` provient du schema genere (`11-backend-api.md#principes`,
// injecte sur chaque routeur via `app/errors.py:ERROR_RESPONSES` depuis le
// jalon 10) : la forme du corps d'erreur n'est donc plus retapee a la main
// cote frontend (`17-pratiques-ingenierie.md#dry`).
export type ErrorResponseBody = components["schemas"]["ErrorResponse"];

/**
 * Erreur homogene renvoyee par le backend — voir `backend/app/errors.py`.
 * `status` est le code HTTP reel de la reponse, `errorCode` la valeur
 * stable de `error_code` (ex. `"run_already_active"`) que l'UI peut tester
 * pour adapter son message, distinct du texte `message` deja localise.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;

  constructor(status: number, body: ErrorResponseBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = body.error_code;
  }
}

/** Vrai si `error` est un `ApiError` portant ce `error_code` precis. */
export function isApiErrorCode(error: unknown, code: string): boolean {
  return error instanceof ApiError && error.errorCode === code;
}
