import { describe, expect, it } from "vitest";

import type { Session } from "@/features/auth/session";
import {
  canAdminister,
  canDecideBoard,
  canManageRegistry,
  canReadPortfolio,
  canReopenProject,
  canRunImports,
  canTriageIntake,
  canViewAggregateEffort,
  canViewTeamEffort,
  hasCapability,
} from "@/lib/permissions";

const base: Session = {
  id: 1,
  username: "u",
  full_name: "U",
  email: "",
  roles: [],
  capabilities: [],
  is_admin: false,
  can_write: false,
};

describe("permissions (specchio di backend/core/capabilities.py)", () => {
  it("senza sessione nessuna capability", () => {
    expect(hasCapability(null, "portfolio.read")).toBe(false);
    expect(canReadPortfolio(null)).toBe(false);
  });

  it("Monitoraggio: sola lettura", () => {
    const s = { ...base, capabilities: ["portfolio.read", "reports.generate", "exports.run"] };
    expect(canReadPortfolio(s)).toBe(true);
    expect(canManageRegistry(s)).toBe(false);
    expect(canRunImports(s)).toBe(false);
    expect(canAdminister(s)).toBe(false);
  });

  it("Lead gestisce le anagrafiche ma non import e amministrazione", () => {
    const s = { ...base, capabilities: ["portfolio.read", "registry.manage"] };
    expect(canManageRegistry(s)).toBe(true);
    expect(canRunImports(s)).toBe(false);
  });

  it("Admin", () => {
    const s = { ...base, capabilities: ["imports.run", "privileges.manage"] };
    expect(canRunImports(s)).toBe(true);
    expect(canAdminister(s)).toBe(true);
  });

  it("la decisione del Board è del Lead (board.decide), non dell'architetto (IL-030)", () => {
    const architect = { ...base, capabilities: ["portfolio.read", "board.record"] };
    const lead = { ...base, capabilities: ["portfolio.read", "board.record", "board.decide"] };
    expect(canDecideBoard(architect)).toBe(false);
    expect(canDecideBoard(lead)).toBe(true);
  });

  it("M6+: Monitoraggio vede solo effort aggregato (IL-043), triage e team sono del Lead, reopen solo Admin", () => {
    const mon = { ...base, capabilities: ["portfolio.read", "effort.view_aggregate"] };
    const lead = {
      ...base,
      capabilities: [
        "portfolio.read",
        "intake.triage",
        "effort.view_aggregate",
        "effort.view_team",
      ],
    };
    const admin = { ...base, capabilities: ["projects.reopen"] };
    expect(canViewAggregateEffort(mon)).toBe(true);
    expect(canViewTeamEffort(mon)).toBe(false);
    expect(canTriageIntake(mon)).toBe(false);
    expect(canViewTeamEffort(lead)).toBe(true);
    expect(canTriageIntake(lead)).toBe(true);
    expect(canReopenProject(lead)).toBe(false);
    expect(canReopenProject(admin)).toBe(true);
  });
});
