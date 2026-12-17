import { expect, test } from "@playwright/test";

import { expectAccessible, login, switchUser } from "./helpers";

/**
 * E2E M6.B3 · Intake & Triage G1 -> Scheda progetto con Stepper Fasi, Gate override Lead e
 * Anagrafica Applicazioni / CI.
 */
test.describe("M6 · Intake, Triage G1, Fasi e Applicazioni CI", () => {
  test("Architect apre intake -> Lead esegue triage G1 -> verifica fasi e accessibilità", async ({
    page,
  }) => {
    // 1. Lead crea una Applicazione / CI in /anagrafiche
    await login(page, "demo.lead");
    await page.goto("/anagrafiche");
    await page.getByRole("tab", { name: "Applicazioni / CI" }).click();
    await page.getByRole("button", { name: "Nuovo" }).click();
    await page.getByLabel(/Codice CI \/ APM/i).fill("APM-E2E-01");
    await page.getByLabel(/Nome applicazione/i).fill("Portale E2E");
    await page.getByRole("button", { name: "Salva" }).click();
    await expect(page.getByText("APM-E2E-01")).toBeVisible();

    // 2. Architect invia una richiesta in /intake
    await switchUser(page, "demo.architect");
    await page.goto("/intake");
    await expectAccessible(page, "intake · coda");
    await page.getByRole("button", { name: /Nuova richiesta intake/i }).click();
    await page.getByLabel(/Nome progetto/i).fill("Progetto Intake E2E");
    await page.getByLabel(/ID Demand/i).fill("DEM-E2E-99");
    await page.getByRole("button", { name: /APM-E2E-01/i }).click();
    await page.getByRole("button", { name: /Invia richiesta/i }).click();
    await expect(page.getByText("Progetto Intake E2E")).toBeVisible();

    // 3. Lead esegue triage G1 (accetta con owner + data prima verifica)
    await switchUser(page, "demo.lead");
    await page.goto("/intake");
    const row = page.locator("tr", { hasText: "Progetto Intake E2E" });
    await row.getByRole("button", { name: "Triage" }).click();
    await page.getByLabel(/Solution Architect Owner/i).selectOption({ index: 1 });
    await page.getByRole("button", { name: /Conferma triage/i }).click();
    await expect(page.getByText(/Intake accettato/i)).toBeVisible();

    // 4. Apri progetto: verifica fase Analisi, Applicazione CI e avanzamento gate G2 con riserva Lead
    await page.goto("/progetti");
    await page.getByRole("link", { name: "Progetto Intake E2E" }).click();
    await expect(page.getByText("APM-E2E-01")).toBeVisible();
    await expect(page.getByRole("button", { name: /Avanza a Solution Design/i })).toBeVisible();
    await expectAccessible(page, "progetto · stepper fasi");

    await page.getByRole("button", { name: /Avanza a Solution Design/i }).click();
    await page.getByLabel(/Approva con riserva/i).check();
    await page.getByLabel(/Motivazione override/i).fill("Avvio design urgente E2E");
    await page.getByRole("button", { name: /Conferma avanzamento/i }).click();
    await expect(page.getByText("Fase avanzata con successo")).toBeVisible();
    await expect(page.getByRole("button", { name: /Avanza a Realizzazione/i })).toBeVisible();
  });
});
