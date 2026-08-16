import { expect, test } from "@playwright/test";

import {
  completeOnboardingViaApi,
  connectSocialPlatform,
  registerAndLogin,
  triggerRunAndGetDraft,
  uniqueUser,
} from "./support/api";

/**
 * Parcours critique 3/3 (`06-publication-api.md`) : approuver le dernier
 * contenu d'un run déclenche `resume()` de façon synchrone côté backend
 * (`app/routers/social_posts.py`, `is_run_fully_reviewed`) — la publication
 * est donc déjà tentée (avec le publisher factice,
 * `app/services/publication_doubles.py`) au moment où la réponse HTTP de la
 * dernière revue revient, sans sondage nécessaire côté test.
 *
 * Les credentials OAuth LinkedIn/Twitter sont seedés par API
 * (`connectSocialPlatform`, doublure `StubOAuthClient` sous `APP_ENV=local`)
 * : sans eux, la publication échoue avec « Aucun credential valide », ce que
 * ce test vérifie indirectement en s'assurant du statut « Publié ».
 */
const CANNED_ARTICLE_TITLE =
  "Comment les agents IA transforment le quotidien des équipes tech";

test("approuver l'article et ses posts publie sur les plateformes connectées", async ({
  page,
  context,
}) => {
  const user = uniqueUser("publication");
  await registerAndLogin(context.request, user);
  await completeOnboardingViaApi(context.request);
  await connectSocialPlatform(context.request, "linkedin");
  await connectSocialPlatform(context.request, "twitter");
  const { articleId, linkedinPostId, twitterPostId } =
    await triggerRunAndGetDraft(context.request);

  await page.goto(`/review/${articleId}`);
  await expect(
    page.getByRole("heading", { name: CANNED_ARTICLE_TITLE }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Post LinkedIn" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Post Twitter/X" }),
  ).toBeVisible();
  // Dernière revue du run : déclenche `resume()` avant même que cette
  // réponse HTTP ne revienne (voir la docstring de module ci-dessus).
  await page.getByRole("button", { name: "Approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Revue terminée" }),
  ).toBeVisible();

  await page.goto(`/posts/${linkedinPostId}`);
  await expect(page.getByText("Publié", { exact: true })).toBeVisible();
  await expect(page.getByText(/Identifiant externe/)).toBeVisible();

  await page.goto(`/posts/${twitterPostId}`);
  await expect(page.getByText("Publié", { exact: true })).toBeVisible();
});
