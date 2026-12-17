import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/Toast";
import { EffortPage } from "../EffortPage";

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
      can_write: mockCaps.includes("effort.log_own"),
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
      <MemoryRouter>
        <ToastProvider>
          <EffortPage />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("EffortPage (IL-043)", () => {
  it("nasconde 'Carico Team' ad Architect (senza effort.view_team)", async () => {
    mockCaps = ["portfolio.read", "effort.log_own", "effort.view_aggregate"];
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    renderPage();
    expect(await screen.findByText("Nessuna registrazione effort.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Registra effort/i })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Carico Team/i })).toBeNull();
  });

  it("mostra 'Carico Team' al Lead con effort.view_team", async () => {
    mockCaps = ["portfolio.read", "effort.log_own", "effort.view_aggregate", "effort.view_team"];
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    renderPage();
    expect(await screen.findByRole("button", { name: /Carico Team/i })).toBeVisible();
  });
});
