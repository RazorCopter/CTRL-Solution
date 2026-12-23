/* eslint-disable @typescript-eslint/require-await -- mock asincroni del bridge */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RedmineIssue, RedmineIssuesResult } from "@/lib/redmineBridge";

import { RedmineTicketsPanel } from "../RedmineTicketsPanel";

const bridge = vi.hoisted(() => ({
  fetchRedmineIssues:
    vi.fn<(p: { limit?: number; offset?: number }) => Promise<RedmineIssuesResult>>(),
  pingRedmineBridge: vi.fn(),
}));

vi.mock("@/lib/redmineBridge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/redmineBridge")>();
  return {
    ...original,
    fetchRedmineIssues: bridge.fetchRedmineIssues,
    pingRedmineBridge: bridge.pingRedmineBridge,
  };
});

beforeEach(() => {
  bridge.fetchRedmineIssues.mockReset();
  bridge.pingRedmineBridge.mockReset();
  bridge.pingRedmineBridge.mockResolvedValue({ installed: true });
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({ base_url: "https://rm.test", sa_project: "sa", sa_tracker_id: "3" }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    ),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("RedmineTicketsPanel", () => {
  it("con >100 ticket itera gli offset e li carica tutti", async () => {
    const all: RedmineIssue[] = Array.from({ length: 230 }, (_, i) => ({
      id: i + 1,
      subject: `Richiesta ${i + 1}`,
      updated_on: "2026-01-01T10:00:00Z",
    }));
    bridge.fetchRedmineIssues.mockImplementation(
      async (p: { limit?: number; offset?: number }): Promise<RedmineIssuesResult> => ({
        ok: true,
        url: "x",
        total_count: all.length,
        offset: p.offset ?? 0,
        limit: p.limit ?? 25,
        issues: all.slice(p.offset ?? 0, (p.offset ?? 0) + (p.limit ?? 25)),
      }),
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <RedmineTicketsPanel />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Richiesta 230")).toBeInTheDocument();
    expect(bridge.fetchRedmineIssues.mock.calls.map(([p]) => p.offset)).toEqual([0, 100, 200]);
    expect(screen.getAllByText("230").length).toBeGreaterThan(0); // KPI «Ticket su Redmine»
    expect(screen.queryByText(/Elenco parziale/)).not.toBeInTheDocument();
  });
});
