import { describe, expect, it } from "vitest";

import type { Debt } from "@/features/governance/types";

import type { RedmineIssue } from "./redmineBridge";
import {
  buildAlignmentPlan,
  buildRedmineNewIssueUrl,
  closeNote,
  computeReconciliation,
  getRedmineDueDate,
  importBlockReason,
  isOnlyCtrlReliable,
  isRedmineClosed,
  mapCategory,
  mapSeverity,
  mapSeverityStrict,
  parseRedmineDate,
  planIsEmpty,
} from "./redmineDebtSync";

function issue(over: Partial<RedmineIssue> & { id: number }): RedmineIssue {
  return { subject: `Ticket ${over.id}`, status: { id: 1, name: "In lavorazione" }, ...over };
}

function cf(name: string, value: string) {
  return { id: Math.abs(name.length * 7), name, value };
}

function debt(over: Partial<Debt> & { id: string }): Debt {
  return {
    project: "p1",
    project_code: "SOL-1",
    project_name: "Progetto",
    control_code: null,
    external_id: "",
    description: "",
    owner: "o1",
    owner_name: "Owner",
    due_date: "2026-12-31",
    status: "APERTO",
    closed_at: null,
    overdue: false,
    days_to_due: 10,
    bucket: "OLTRE",
    version: 1,
    severity: "MEDIA",
    category: "DATI",
    ...over,
  };
}

describe("mapSeverity / mapSeverityStrict", () => {
  it("usa l'indice di valutazione prima della priorità", () => {
    const i = issue({
      id: 1,
      priority: { id: 1, name: "Bassa" },
      custom_fields: [cf("Indice di Valutazione", "Critico")],
    });
    expect(mapSeverity(i)).toBe("CRITICA");
  });

  it("mappa alta/urgente, bassa/non alta e default MEDIA", () => {
    expect(mapSeverity(issue({ id: 1, priority: { id: 1, name: "Urgente" } }))).toBe("ALTA");
    expect(mapSeverity(issue({ id: 2, priority: { id: 1, name: "Bassa" } }))).toBe("BASSA");
    expect(mapSeverity(issue({ id: 3, priority: { id: 1, name: "Normale" } }))).toBe("MEDIA");
  });

  it("senza indicazioni: strict = null, mapSeverity = MEDIA", () => {
    const i = issue({ id: 4 });
    expect(mapSeverityStrict(i)).toBeNull();
    expect(mapSeverity(i)).toBe("MEDIA");
  });
});

describe("mapCategory", () => {
  it.each([
    ["Documentale", "DOCUMENTALE"],
    ["Sicurezza", "SICUREZZA"],
    ["Dati", "DATI"],
    ["Integrazione", "INTEGRAZIONE"],
    ["Performance", "OPERATIVO"],
    ["Architettura", "ARCHITETTURALE"],
  ])("%s -> %s", (raw, expected) => {
    const i = issue({ id: 1, custom_fields: [cf("Categoria Debito", raw)] });
    expect(mapCategory(i)).toBe(expected);
  });

  it("custom field mancante o sconosciuto -> stringa vuota", () => {
    expect(mapCategory(issue({ id: 1 }))).toBe("");
    expect(mapCategory(issue({ id: 2, custom_fields: [cf("Categoria Debito", "Boh")] }))).toBe("");
  });

  it("accetta l'alias 'Categoria e Tipologia Debito'", () => {
    const i = issue({ id: 1, custom_fields: [cf("Categoria e Tipologia Debito", "Sicurezza")] });
    expect(mapCategory(i)).toBe("SICUREZZA");
  });
});

describe("isRedmineClosed", () => {
  it("riconosce stato chiuso/risolto/closed e closed_on", () => {
    expect(isRedmineClosed(issue({ id: 1, status: { id: 5, name: "Chiuso" } }))).toBe(true);
    expect(isRedmineClosed(issue({ id: 2, status: { id: 5, name: "Closed" } }))).toBe(true);
    expect(isRedmineClosed(issue({ id: 3, status: { id: 5, name: "Risolto" } }))).toBe(true);
    expect(isRedmineClosed(issue({ id: 4, closed_on: "2026-01-02T10:00:00Z" }))).toBe(true);
  });

  it("issue aperta", () => {
    expect(isRedmineClosed(issue({ id: 1 }))).toBe(false);
    expect(isRedmineClosed(issue({ id: 2, status: undefined }))).toBe(false);
  });
});

describe("parseRedmineDate / getRedmineDueDate", () => {
  it("ISO e dd/mm/yyyy", () => {
    expect(parseRedmineDate("2026-03-05")).toBe("2026-03-05");
    expect(parseRedmineDate("2026-03-05T10:00:00Z")).toBe("2026-03-05");
    expect(parseRedmineDate("05/03/2026")).toBe("2026-03-05");
    expect(parseRedmineDate(" 05/03/2026 ")).toBe("2026-03-05");
  });

  it("vuoti o non validi -> null", () => {
    expect(parseRedmineDate(null)).toBeNull();
    expect(parseRedmineDate(undefined)).toBeNull();
    expect(parseRedmineDate("")).toBeNull();
    expect(parseRedmineDate("domani")).toBeNull();
  });

  it("preferisce il custom field «Chiusura prevista Remediation» a due_date", () => {
    const i = issue({
      id: 1,
      due_date: "2026-01-01",
      custom_fields: [cf("Chiusura prevista Remediation", "15/02/2026")],
    });
    expect(getRedmineDueDate(i)).toBe("2026-02-15");
  });

  it("ripiega su due_date; null se assente", () => {
    expect(getRedmineDueDate(issue({ id: 1, due_date: "2026-01-01" }))).toBe("2026-01-01");
    expect(getRedmineDueDate(issue({ id: 2 }))).toBeNull();
  });
});

describe("importBlockReason", () => {
  it("blocca l'import senza scadenza Redmine", () => {
    expect(importBlockReason(issue({ id: 77 }))).toMatch(/#77.*scadenza/);
  });

  it("consente l'import con scadenza, anche passata (nessun +30gg)", () => {
    expect(importBlockReason(issue({ id: 1, due_date: "2020-01-01" }))).toBeNull();
  });
});

describe("buildRedmineNewIssueUrl", () => {
  it("compone l'URL di nuova issue senza scrivere nulla", () => {
    expect(buildRedmineNewIssueUrl("https://rm.example/", "debito-tecnico")).toBe(
      "https://rm.example/projects/debito-tecnico/issues/new",
    );
    expect(buildRedmineNewIssueUrl("https://rm.example", "p", "12")).toBe(
      "https://rm.example/projects/p/issues/new?issue[tracker_id]=12",
    );
  });
});

describe("computeReconciliation", () => {
  it("separa solo-Redmine, allineati, disallineati e solo-CTRL", () => {
    const issues = [
      issue({ id: 1, due_date: "2026-12-31" }), // allineato
      issue({ id: 2, due_date: "2027-01-31" }), // scadenza diversa
      issue({ id: 3, due_date: "2026-12-31" }), // solo Redmine
      issue({ id: 4, status: { id: 5, name: "Chiuso" }, due_date: "2026-12-31" }), // stato diverso
    ];
    const debts = [
      debt({ id: "d1", external_id: "#1" }),
      debt({ id: "d2", external_id: "2" }),
      debt({ id: "d4", external_id: "#4" }),
      debt({ id: "d9", external_id: "#999" }), // solo CTRL (aperto)
      debt({ id: "d10", external_id: "#1000", status: "CHIUSO" }), // solo CTRL ma chiuso: escluso
    ];
    const r = computeReconciliation(issues, debts);
    expect(r.matched.map((m) => m.issue.id)).toEqual([1]);
    expect(r.onlyRedmine.map((i) => i.id)).toEqual([3]);
    expect(r.mismatched.map((m) => m.issue.id)).toEqual([2, 4]);
    expect(r.mismatched[0]!.reasons[0]).toMatch(/Scadenza diversa/);
    expect(r.mismatched[1]!.reasons[0]).toMatch(/Stato diverso/);
    expect(r.onlyCtrl.map((d) => d.id)).toEqual(["d9"]);
  });

  it("data dd/mm/yyyy equivalente alla data ISO CTRL -> allineato", () => {
    const issues = [
      issue({ id: 1, custom_fields: [cf("Chiusura prevista Remediation", "31/12/2026")] }),
    ];
    const r = computeReconciliation(issues, [debt({ id: "d1", external_id: "#1" })]);
    expect(r.matched).toHaveLength(1);
    expect(r.mismatched).toHaveLength(0);
  });

  it("senza scadenza su Redmine non genera disallineamento di data", () => {
    const r = computeReconciliation(
      [issue({ id: 1 })],
      [debt({ id: "d1", external_id: "#1", due_date: "2026-05-05" })],
    );
    expect(r.matched).toHaveLength(1);
  });

  it("scadenza di un debito CTRL chiuso non crea disallineamento se Redmine è chiuso", () => {
    const r = computeReconciliation(
      [issue({ id: 1, status: { id: 5, name: "Chiuso" }, due_date: "2020-01-01" })],
      [debt({ id: "d1", external_id: "#1", status: "CHIUSO" })],
    );
    expect(r.matched).toHaveLength(1);
  });

  it("debito solo-CTRL senza external_id è nel bucket solo-CTRL", () => {
    const r = computeReconciliation([], [debt({ id: "d1", external_id: "" })]);
    expect(r.onlyCtrl.map((d) => d.id)).toEqual(["d1"]);
  });

  it("scadenza passata su Redmine e diversa in CTRL -> disallineato con piano di allineamento", () => {
    const r = computeReconciliation(
      [issue({ id: 1, due_date: "2020-01-01" })],
      [debt({ id: "d1", external_id: "#1" })],
    );
    expect(r.mismatched).toHaveLength(1);
    expect(r.mismatched[0]!.plan.patch.due_date).toBe("2020-01-01");
  });
});

describe("buildAlignmentPlan", () => {
  it("Redmine chiuso e CTRL aperto -> chiusura, nota dedicata", () => {
    const i = issue({ id: 12, status: { id: 5, name: "Chiuso" } });
    const plan = buildAlignmentPlan(i, debt({ id: "d1" }));
    expect(plan).toEqual({ patch: {}, close: true, reopenBlocked: false });
    expect(closeNote(i)).toBe("Chiuso su Redmine #12");
    expect(planIsEmpty(plan)).toBe(false);
  });

  it("Redmine aperto e CTRL chiuso -> nessuna riapertura (D4), solo avviso", () => {
    const plan = buildAlignmentPlan(issue({ id: 1 }), debt({ id: "d1", status: "CHIUSO" }));
    expect(plan).toEqual({ patch: {}, close: false, reopenBlocked: true });
    expect(planIsEmpty(plan)).toBe(true);
  });

  it("entrambi aperti -> aggiorna scadenza, severità e categoria diverse", () => {
    const i = issue({
      id: 1,
      due_date: "2027-03-01",
      priority: { id: 1, name: "Urgente" },
      custom_fields: [cf("Categoria Debito", "Sicurezza")],
    });
    const plan = buildAlignmentPlan(i, debt({ id: "d1", severity: "MEDIA", category: "DATI" }));
    expect(plan.patch).toEqual({
      due_date: "2027-03-01",
      severity: "ALTA",
      category: "SICUREZZA",
    });
  });

  it("non sovrascrive severità/categoria quando Redmine non le fornisce", () => {
    const plan = buildAlignmentPlan(
      issue({ id: 1, due_date: "2027-03-01" }),
      debt({ id: "d1", severity: "CRITICA", category: "DATI" }),
    );
    expect(plan.patch).toEqual({ due_date: "2027-03-01" });
  });
});

describe("isOnlyCtrlReliable", () => {
  it("richiede caricamento completo e nessun filtro di stato", () => {
    expect(isOnlyCtrlReliable({ complete: true, statusFilter: "*" })).toBe(true);
    expect(isOnlyCtrlReliable({ complete: false, statusFilter: "*" })).toBe(false);
    expect(isOnlyCtrlReliable({ complete: true, statusFilter: "open" })).toBe(false);
  });
});
