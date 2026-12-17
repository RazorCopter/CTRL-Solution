import { expect, test } from "@playwright/test";

import { expectAccessible, login, seedProject, switchUser } from "./helpers";

/**
 * E2E M8.B3 · Registrazione effort (/effort e tab Effort su progetto), Carico Team Lead (IL-043)
 * e tab «Pipeline & Carico» su Home /.
 */
test.describe("M8 · Effort & Cruscotto Pipeline/Carico", () => {
  test("Architect registra effort -> Lead verifica Carico Team e Pipeline & Carico", async ({
    page,
  }) => {
    await login(page, "demo.architect");
    const { project } = await seedProject(page, "Progetto Effort E2E");

    await page.goto(`/progetti/${project.id}?tab=effort`);
    await page.getByRole("button", { name: /Registra ore/i }).click();
    await page.getByRole("button", { name: /^Salva$/i }).click();
    await expect(page.getByText("Effort registrato")).toBeVisible();
    await expectAccessible(page, "progetto · effort");

    await switchUser(page, "demo.lead");
    await page.goto("/effort");
    await page.getByRole("button", { name: /Carico Team/i }).click();
    await expect(page.getByText(/non una valutazione/i)).toBeVisible();
    await expectAccessible(page, "effort · carico team");

    await page.goto("/");
    await page.getByRole("tab", { name: "Pipeline & Carico" }).click();
    await expect(page.getByText("Pipeline progetti per fase")).toBeVisible();
    await expectAccessible(page, "home · pipeline e carico");
  });
});
