import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Profile = components["schemas"]["ProfileResponse"];
export type ThemeUpdate = components["schemas"]["ThemeUpdate"];
export type DefaultProviderUpdate =
  components["schemas"]["DefaultProviderUpdate"];

export const profileApi = {
  updateTheme: (body: ThemeUpdate) => unwrap(api.PATCH("/me/theme", { body })),

  updateDefaultProvider: (body: DefaultProviderUpdate) =>
    unwrap(api.PATCH("/me/default-llm-provider", { body })),

  deleteAccount: (body: { password: string }) =>
    unwrap(api.DELETE("/me", { body })),
};
