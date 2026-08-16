import { expect, test } from "@playwright/test";

import {
  completeOnboardingViaApi,
  registerAndLogin,
  triggerRunAndGetDraft,
  uniqueUser,
} from "./support/api";

/**
 * Parcours critique 2/3 (`12-frontend-web.md#revue-humaine-parcours`) :
 * compte, thématique, credential LLM et génération sont seedés par API
 * (`e2e/support/api.ts`) — ce qui est sous test ici, c'est la séquence de
 * revue elle-même (article puis posts, approbation/édition/rejet, cascade),
 * pas la génération qui la précède.
 *
 * Le titre canon ("Comment les agents IA transforment le quotidien des
 * équipes tech") vient de la complétion LLM programmée dans
 * `backend/app/services/dispatch_fixtures.py` — déterministe d'un run à
 * l'autre.
 */
const CANNED_ARTICLE_TITLE =
  "Comment les agents IA transforment le quotidien des équipes tech";

test("approuver l'article, éditer un post, terminer la séquence de revue", async ({
  page,
  context,
}) => {
  const user = uniqueUser("review-approve");
  await registerAndLogin(context.request, user);
  await completeOnboardingViaApi(context.request);
  const { articleId } = await triggerRunAndGetDraft(context.request);

  await page.goto("/review");
  await page.getByText(CANNED_ARTICLE_TITLE).click();
  await expect(page).toHaveURL(`/review/${articleId}`);

  await expect(
    page.getByRole("heading", { name: CANNED_ARTICLE_TITLE }),
  ).toBeVisible();
  await expect(page.getByText("Sources citées (1)")).toBeVisible();
  await page.getByRole("button", { name: "Approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Post LinkedIn" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Éditer" }).click();
  await page
    .getByRole("textbox")
    .fill("Version éditée du post LinkedIn pour le test E2E.");
  await page.getByRole("button", { name: "Enregistrer et approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Post Twitter/X" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Approuver" }).click();

  await expect(
    page.getByRole("heading", { name: "Revue terminée" }),
  ).toBeVisible();
});

test("rejeter l'article déclenche la cascade sur ses posts sociaux", async ({
  page,
  context,
}) => {
  const user = uniqueUser("review-reject");
  await registerAndLogin(context.request, user);
  await completeOnboardingViaApi(context.request);
  const { articleId } = await triggerRunAndGetDraft(context.request);

  await page.goto(`/review/${articleId}`);
  await expect(
    page.getByRole("heading", { name: CANNED_ARTICLE_TITLE }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Rejeter" }).click();
  await page.getByRole("button", { name: "Confirmer le rejet" }).click();

  await expect(
    page.getByRole("heading", { name: "Article rejeté" }),
  ).toBeVisible();
  await expect(page.getByText(/automatiquement été rejetés/)).toBeVisible();

  // Cascade : les deux posts sociaux dérivés doivent avoir suivi l'article
  // en rejet, la file de revue de cet utilisateur doit donc être vide.
  await page.getByRole("link", { name: "Retour à la file de revue" }).click();
  await expect(page).toHaveURL("/review");
  await expect(page.getByText("Rien à revoir pour le moment")).toBeVisible();
});
