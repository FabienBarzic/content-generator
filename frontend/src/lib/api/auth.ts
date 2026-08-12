import { api, unwrap } from "./client";

/**
 * Wrappers typés des endpoints `/auth/*` et `/me` — seul point d'accès à ces
 * routes, jamais de `fetch` direct depuis un composant.
 */
export const authApi = {
  register: (body: { email: string; password: string }) =>
    unwrap(api.POST("/auth/register", { body })),

  login: (body: { email: string; password: string }) =>
    unwrap(api.POST("/auth/login", { body })),

  logout: () => unwrap(api.POST("/auth/logout")),

  requestPasswordReset: (body: { email: string }) =>
    unwrap(api.POST("/auth/password-reset/request", { body })),

  confirmPasswordReset: (body: { token: string; password: string }) =>
    unwrap(api.POST("/auth/password-reset/confirm", { body })),

  me: () => unwrap(api.GET("/me")),
};
