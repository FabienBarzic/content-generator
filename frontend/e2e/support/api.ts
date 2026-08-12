import type { APIRequestContext, APIResponse } from "@playwright/test";

/**
 * Points de seed pour les tests E2E — jamais de mock HTTP : chaque appel
 * touche le vrai backend, dont `dispatch()`/`resume()` basculent eux-memes
 * sur des doublures LLM/recherche/publication des que `APP_ENV=local`
 * (`backend/app/services/dispatch_fixtures.py`). Ce module ne fait que
 * poser les preconditions (compte, thematique, credentials) plus vite qu'en
 * repassant par chaque ecran — les parcours eux-memes restent testes via
 * l'interface dans les fichiers `*.spec.ts`.
 */

export interface SeededUser {
  email: string;
  password: string;
}

let sequence = 0;

export function uniqueUser(prefix: string): SeededUser {
  sequence += 1;
  return {
    email: `${prefix}-${Date.now()}-${sequence}@example.com`,
    password: "SuperSecretPassword123",
  };
}

function assertOk(response: APIResponse, label: string): void {
  if (!response.ok()) {
    throw new Error(`${label} a echoue : HTTP ${response.status()}`);
  }
}

export async function registerAndLogin(
  request: APIRequestContext,
  user: SeededUser,
): Promise<void> {
  assertOk(
    await request.post("/api/auth/register", { data: user }),
    "inscription",
  );
  assertOk(await request.post("/api/auth/login", { data: user }), "connexion");
}

export async function completeOnboardingViaApi(
  request: APIRequestContext,
  themeLabel = "IA générative pour les équipes tech",
): Promise<void> {
  assertOk(
    await request.patch("/api/me/theme", { data: { theme_label: themeLabel } }),
    "definition de la thematique",
  );
  assertOk(
    await request.post("/api/credentials/llm", {
      data: {
        provider: "anthropic",
        api_key: "e2e-fake-key",
        model_name: "claude-sonnet-5",
      },
    }),
    "creation du credential LLM",
  );
}

type SocialPlatform = "linkedin" | "twitter";

export async function connectSocialPlatform(
  request: APIRequestContext,
  platform: SocialPlatform,
): Promise<void> {
  const startResponse = await request.post(
    `/api/credentials/oauth/${platform}/start`,
  );
  assertOk(startResponse, `demarrage OAuth ${platform}`);
  const { authorization_url } = (await startResponse.json()) as {
    authorization_url: string;
  };
  const state = new URL(authorization_url).searchParams.get("state");
  if (!state) {
    throw new Error(`state manquant dans authorization_url (${platform})`);
  }
  assertOk(
    await request.get(
      `/api/credentials/oauth/${platform}/callback?code=e2e-code&state=${state}`,
    ),
    `callback OAuth ${platform}`,
  );
}

export interface TriggeredRun {
  articleId: string;
  linkedinPostId: string;
  twitterPostId: string;
}

interface SocialPostSummary {
  id: string;
  platform: SocialPlatform;
}

/**
 * Declenche un run et attend sa reponse — `POST /runs/trigger` bloque
 * jusqu'a `waiting_review` en environnement `APP_ENV=local`
 * (`SynchronousJobDispatcher`, doublures activees) : aucun sondage necessaire,
 * l'article et ses posts existent deja des que cet appel revient.
 */
export async function triggerRunAndGetDraft(
  request: APIRequestContext,
): Promise<TriggeredRun> {
  assertOk(await request.post("/api/runs/trigger"), "declenchement du run");

  const articlesResponse = await request.get("/api/articles?status=draft");
  assertOk(articlesResponse, "liste des articles en brouillon");
  const { items } = (await articlesResponse.json()) as {
    items: Array<{ id: string }>;
  };
  const article = items[0];
  if (!article) {
    throw new Error("Aucun article en brouillon apres declenchement du run.");
  }

  const postsResponse = await request.get(
    `/api/articles/${article.id}/social-posts`,
  );
  assertOk(postsResponse, "liste des posts sociaux");
  const posts = (await postsResponse.json()) as SocialPostSummary[];
  const linkedin = posts.find((post) => post.platform === "linkedin");
  const twitter = posts.find((post) => post.platform === "twitter");
  if (!linkedin || !twitter) {
    throw new Error(
      "Posts LinkedIn/Twitter manquants apres declenchement du run.",
    );
  }

  return {
    articleId: article.id,
    linkedinPostId: linkedin.id,
    twitterPostId: twitter.id,
  };
}
