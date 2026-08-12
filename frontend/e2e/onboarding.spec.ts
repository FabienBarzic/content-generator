import { expect, test } from "@playwright/test";

import { uniqueUser } from "./support/api";

/**
 * Parcours critique 1/3 (`12-frontend-web.md#onboarding-parcours`) : les 4
 * etapes de l'assistant, entierement pilotees par l'interface — la seule
 * partie de la suite E2E ou aucune precondition n'est seedee par API,
 * l'onboarding lui-meme etant ce qui est teste.
 */
test("un nouvel utilisateur termine l'onboarding et atteint le tableau de bord", async ({
  page,
}) => {
  const user = uniqueUser("onboarding");

  await page.goto("/register");
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Mot de passe").fill(user.password);
  await page.getByRole("button", { name: "Créer mon compte" }).click();

  await expect(page).toHaveURL(/\/onboarding/);

  // Etape 1/4 : thematique. `CardTitle` rend un `<div>`, pas un heading
  // (`src/components/ui/card.tsx`) — `getByText` et non `getByRole("heading")`.
  await expect(page.getByText("Quelle est votre thématique ?")).toBeVisible();
  await page
    .getByLabel("Thématique")
    .fill("IA générative pour les équipes tech");
  await page.getByRole("button", { name: "Continuer" }).click();

  // Etape 2/4 : credential LLM (fournisseur Anthropic deja selectionne par
  // defaut — seul fournisseur reellement branche en v1).
  await expect(page.getByText("Fournisseur LLM")).toBeVisible();
  await page.getByLabel("Clé API").fill("e2e-fake-key");
  await page.getByRole("button", { name: "Valider et continuer" }).click();

  // Etape 3/4 : reseaux sociaux, optionnelle — jamais visitee via OAuth reel
  // dans ce test (`connectSocialPlatform` dans `human-review`/`publication`
  // seed cette etape par API quand elle est necessaire).
  await expect(page.getByText("Réseaux sociaux")).toBeVisible();
  await page.getByRole("button", { name: "Passer cette étape" }).click();

  // Etape 4/4 : confirmation.
  await expect(page.getByText("Tout est prêt")).toBeVisible();
  await page.getByRole("button", { name: "Aller au tableau de bord" }).click();

  await expect(page).toHaveURL("/");
  await expect(
    page.getByRole("link", { name: "Tableau de bord" }),
  ).toBeVisible();
  await expect(page.getByText(user.email)).toBeVisible();
});
