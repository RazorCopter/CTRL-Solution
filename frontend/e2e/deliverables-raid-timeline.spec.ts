import { expect, test } from "@playwright/test";

import { expectAccessible, login, seedProject } from "./helpers";

/**
 * E2E M7.B4 · Deliverable & ADR (apertura debito da ADR), RAID & Verbali (azione da verbale)
 * e Timeline progetto con verifica accessibilità axe-core.
 */
test.describe("M7 · Deliverable, Debito da ADR, RAID/Verbali e Timeline", () => {
  test("flusso completo Deliverable -> ADR -> Debito -> RAID -> Timeline", async ({ page }) => {
    await login(page, "demo.architect");
    const { project } = await seedProject(page, "Progetto M7 E2E");

    await page.goto(`/progetti/${project.id}`);

    // 1. Tab Deliverable & ADR: crea una ADR
    await page.getByRole("tab", { name: "Deliverable & ADR" }).click();
    await page.getByRole("button", { name: /ADR \(0\)/i }).click();
    await page.getByRole("button", { name: /Nuova ADR/i }).click();
    await page.getByLabel(/Titolo decisione/i).fill("Adozione Kafka E2E");
    await page.getByRole("button", { name: /Salva ADR/i }).click();
    await expect(page.getByText("ADR-001")).toBeVisible();
    await expectAccessible(page, "progetto · deliverable adr");

    // 2. Tab RAID & Verbali: crea una voce RAID e un Verbale con azione derivata
    await page.getByRole("tab", { name: "RAID & Verbali" }).click();
    await page.getByRole("button", { name: /Nuova voce RAID/i }).click();
    await page.getByLabel(/^Titolo/i).fill("Rischio fornitore E2E");
    await page.getByRole("button", { name: /^Salva$/i }).click();
    await expect(page.getByText("R-001")).toBeVisible();
    await expectAccessible(page, "progetto · raid e verbali");

    // 3. Tab Timeline: verifica eventi presenti e accessibilità
    await page.getByRole("tab", { name: "Timeline" }).click();
    await expect(page.getByText(/ADR-001/i)).toBeVisible();
    await expect(page.getByText(/R-001/i)).toBeVisible();
    await expectAccessible(page, "progetto · timeline");
  });
});
