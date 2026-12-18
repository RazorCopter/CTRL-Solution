import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/Toast";
import { IntakePage } from "../IntakePage";

let mockCaps: string[] = [];

vi.mock("@/features/auth/session", () => ({
  useSession: () => ({
    session: {
      id: 1,
      username: "demo.user",
      full_name: "Demo User",
      email: "",
      roles: [],
      capabilities: mockCaps,
      is_admin: false,
      can_write: mockCaps.includes("intake.submit"),
    },
  }),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  mockCaps = [];
});

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/intake?tab=progetti"]}>
        <ToastProvider>
          <IntakePage />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function stubIntake(rows: unknown[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify(rows), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    ),
  );
}

describe("IntakePage", () => {
  it("mostra la coda intake; nasconde 'Nuova richiesta' e 'Triage' a Monitoraggio", async () => {
    mockCaps = ["portfolio.read"];
    stubIntake([
      {
        id: "p1",
        code: "SOL-2026-101",
        demand_id: "DEM-101",
        name: "Nuovo CRM Rete",
        status: "BOZZA",
        lifecycle_phase: "INTAKE",
        triage_status: "DA_VALUTARE",
        intake_priority: "ALTA",
        change_office_name: "Rete di Vendita IT",
        golive_planned_date: null,
      },
    ]);

    renderPage();
    expect(await screen.findByText("Nuovo CRM Rete")).toBeInTheDocument();
    expect(screen.getByText("DEM-101")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Nuova richiesta intake/i })).toBeNull();
    const dataRow = screen.getAllByRole("row")[1]!;
    expect(within(dataRow).queryByRole("button", { name: /^Triage$/i })).toBeNull();
  });

  it("mostra 'Nuova richiesta' ad Architect e 'Triage' al Lead", async () => {
    mockCaps = ["portfolio.read", "intake.submit", "intake.triage"];
    stubIntake([
      {
        id: "p1",
        code: "SOL-2026-101",
        demand_id: "DEM-101",
        name: "Nuovo CRM Rete",
        status: "BOZZA",
        lifecycle_phase: "INTAKE",
        triage_status: "DA_VALUTARE",
        intake_priority: "ALTA",
        change_office_name: "Rete di Vendita IT",
        golive_planned_date: null,
      },
    ]);

    renderPage();
    expect(await screen.findByText("Nuovo CRM Rete")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Nuova richiesta intake/i })).toBeVisible();
    const dataRow = screen.getAllByRole("row")[1]!;
    expect(within(dataRow).getByRole("button", { name: /^Triage$/i })).toBeVisible();
  });
});
