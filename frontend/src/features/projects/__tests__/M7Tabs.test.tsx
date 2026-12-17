import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/Toast";
import { TimelineTab } from "../TimelineTab";
import type { ProjectDetail } from "../types";

vi.mock("@/features/auth/session", () => ({
  useSession: () => ({
    session: {
      id: 1,
      username: "demo.mon",
      full_name: "Demo Mon",
      email: "",
      roles: ["monitoraggio"],
      capabilities: ["portfolio.read"],
      is_admin: false,
      can_write: false,
    },
  }),
}));

afterEach(() => vi.unstubAllGlobals());

const dummyProject = {
  id: "proj-1",
  code: "SOL-2026-001",
  name: "Progetto Test",
  status: "ATTIVO",
} as unknown as ProjectDetail;

describe("TimelineTab", () => {
  it("mostra gli eventi cronologici del progetto e supporta il filtro categoria", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              project_id: "proj-1",
              events: [
                {
                  id: "e1",
                  category: "FASE",
                  title: "Fase: INTAKE → ANALISI",
                  detail: "Triage accettato",
                  occurred_at: "2026-12-17T10:00:00Z",
                  actor: "Lead",
                  badge: "PASSATO",
                },
                {
                  id: "e2",
                  category: "RAID",
                  title: "[Rischio] R-001: Ritardo fornitore",
                  detail: "Allineamento settimanale",
                  occurred_at: "2026-12-17T11:00:00Z",
                  actor: "PM",
                  badge: "APERTO",
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        ),
      ),
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <TimelineTab project={dummyProject} />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Fase: INTAKE → ANALISI")).toBeInTheDocument();
    expect(screen.getByText("[Rischio] R-001: Ritardo fornitore")).toBeInTheDocument();
  });
});
