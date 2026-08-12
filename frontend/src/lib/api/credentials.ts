import { api, unwrap } from "./client";
import type { components } from "./schema";

export type Credential = components["schemas"]["CredentialResponse"];
export type LLMCredentialRequest =
  components["schemas"]["LLMCredentialRequest"];
export type LLMProviderValue = components["schemas"]["LLMProvider"];
export type SocialPlatformValue = components["schemas"]["SocialPlatform"];

export const credentialsApi = {
  list: () => unwrap(api.GET("/credentials")),

  createLlm: (body: LLMCredentialRequest) =>
    unwrap(api.POST("/credentials/llm", { body })),

  startOAuth: (platform: SocialPlatformValue) =>
    unwrap(
      api.POST("/credentials/oauth/{platform}/start", {
        params: { path: { platform } },
      }),
    ),

  revoke: (credentialId: string) =>
    unwrap(
      api.DELETE("/credentials/{credential_id}", {
        params: { path: { credential_id: credentialId } },
      }),
    ),
};
