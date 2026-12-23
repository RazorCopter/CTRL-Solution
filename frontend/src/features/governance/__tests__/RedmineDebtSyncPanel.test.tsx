/* eslint-disable @typescript-eslint/require-await -- mock asincroni del bridge */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/Toast";
import type { RedmineIssue, RedmineIssuesResult } from "@/lib/redmineBridge";

import { RedmineDebtSyncPanel } from "../RedmineDebtSyncPanel";
import type { Debt } from "../types";

const bridge = vi.hoisted(() => ({
  fetchRedmineIssues:
    vi.fn<(p: { limit?: number; offset?: number }) => Promise<RedmineIssuesResult>>(),
  pingRedmineBridge: vi.fn(),
}));

const paging = vi.hoisted(() => ({ maxIssues: undefined as number | undefined }));

vi.mock("@/lib/redmineIssuesPaging", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/redmineIssuesPaging")>();
  return {
    ...original,
    // permette di simulare il tetto di sicurezza senza renderizzare 2000 righe
    fetchAllRedmineIssues: (q: Parameters<typeof original.fetchAllRedmineIssues>[0]) =>
      original.fetchAllRedmineIssues(q, { maxIssues: paging.maxIssues }),
  };
});

vi.mock("@/lib/redmineBridge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/redmineBridge")>();
  return {
    ...original,
    fetchRedmineIssues: bridge.fetchRedmineIssues,
    pingRedmineBridge: bridge.pingRedmineBridge,
  };
});

function makeDebt(over: Partial<Debt> & { id: string }): Debt {
  return {
    project: "p1",
    project_code: "SOL-1",
    project_name: "Progetto Uno",
    control_code: null,
    external_id: "",
    description: "Debito CTRL",
    owner: "o1",
    owner_name: "Mario Rossi",
    due_date: "2027-01-01",
    status: "APERTO",
    closed_at: null,
    overdue: false,
    days_to_due: 100,
    bucket: "OLTRE",
    version: 1,
    severity: "MEDIA",
    category: "DATI",
    origin_kind: "MANUAL",
    ...over,
  };
}

function setBridgeIssues(all: RedmineIssue[]) {
  bridge.fetchRedmineIssues.mockImplementation(
    async (p: { limit?: number; offset?: number }): Promise<RedmineIssuesResult> => {
      const offset = p.offset ?? 0;
      const limit = p.limit ?? 25;
      return {
        ok: true,
        url: "x",
        total_count: all.length,
        offset,
        limit,
        issues: all.slice(offset, offset + limit),
      };
    },
  );
}

interface ApiCall {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}

let calls: ApiCall[];
let debts: Debt[];

function stubApi(extra: { projects?: unknown[]; persons?: unknown[] } = {}) {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = (
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url
      ).replace("/api/v1", "");
      const method = (init?.method ?? "GET").toUpperCase();
      const body =
        typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : null;
      calls.push({ method, path, body });
      let payload: unknown = {};
      if (path.startsWith("/auth/redmine-settings")) {
        payload = {
          base_url: "https://rm.test",
          debt_project: "debito",
          debt_tracker_id: "9",
        };
      } else if (method === "GET" && path.startsWith("/debts")) {
        payload = debts;
      } else if (path.startsWith("/projects")) {
        payload = extra.projects ?? [];
      } else if (path.startsWith("/registry/persons")) {
        payload = extra.persons ?? [];
      } else if (method === "PATCH" && path.startsWith("/debts/")) {
        const id = path.split("/")[2];
        debts = debts.map((d) =>
          d.id === id ? ({ ...d, ...body, version: d.version + 1 } as Debt) : d,
        );
        payload = debts.find((d) => d.id === id);
      } else if (method === "POST" && path.endsWith("/close")) {
        const id = path.split("/")[2];
        debts = debts.map((d) => (d.id === id ? { ...d, status: "CHIUSO" as const } : d));
        payload = debts.find((d) => d.id === id);
      } else if (method === "POST" && path === "/debts") {
        payload = makeDebt({ id: "new" });
      }
      return Promise.resolve(
        new Response(JSON.stringify(payload), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    }),
  );
}

function renderPanel(canManage = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ToastProvider>
          <RedmineDebtSyncPanel canManage={canManage} />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function loadAll(user: ReturnType<typeof userEvent.setup>, status: "*" | "open" = "*") {
  await user.selectOptions(screen.getByLabelText("Stato ticket Redmine"), status);
  await user.click(screen.getByRole("button", { name: /Interroga Redmine/ }));
  await screen.findByText(/Recuperati/);
}

beforeEach(() => {
  calls = [];
  paging.maxIssues = undefined;
  debts = [];
  bridge.fetchRedmineIssues.mockReset();
  bridge.pingRedmineBridge.mockReset();
  bridge.pingRedmineBridge.mockResolvedValue({ installed: true });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("RedmineDebtSyncPanel", () => {
  it("con >100 issue legge tutte le pagine e le confronta tutte", async () => {
    const all: RedmineIssue[] = Array.from({ length: 130 }, (_, i) => ({
      id: i + 1,
      subject: `Ticket ${i + 1}`,
      due_date: "2027-01-01",
    }));
    setBridgeIssues(all);
    debts = [makeDebt({ id: "d130", external_id: "#130" })];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    expect(bridge.fetchRedmineIssues.mock.calls.map(([p]) => p.offset)).toEqual([0, 100]);
    expect(screen.getByText("Recuperati 130 di 130 ticket da Redmine")).toBeInTheDocument();
    // il debito sull'seconda pagina (#130) è stato abbinato: 1 allineato, 129 solo Redmine
    expect(screen.getByRole("button", { name: /Allineati/ })).toHaveTextContent("1");
    expect(screen.getByRole("button", { name: /Solo su Redmine/ })).toHaveTextContent("129");
    expect(screen.queryByText(/Caricamento incompleto/)).not.toBeInTheDocument();
  });

  it("avvisa e nasconde «Solo in CTRL» se il caricamento supera il tetto", async () => {
    const all: RedmineIssue[] = Array.from({ length: 450 }, (_, i) => ({
      id: i + 1,
      subject: `T${i + 1}`,
    }));
    paging.maxIssues = 200;
    setBridgeIssues(all);
    debts = [makeDebt({ id: "dx", external_id: "#99999" })];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    expect(await screen.findByText(/Caricamento incompleto/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Solo in CTRL/ })).toHaveTextContent("n/d");
    expect(screen.queryByText(/Azione suggerita/)).not.toBeInTheDocument();
  });

  it("«Solo in CTRL»: azione suggerita (solo testo/link, nessuna scrittura su Redmine)", async () => {
    setBridgeIssues([{ id: 1, subject: "Uno", due_date: "2027-01-01" }]);
    debts = [
      makeDebt({ id: "d1", external_id: "#1" }),
      makeDebt({ id: "d2", external_id: "#555" }),
    ];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    expect(screen.getByText(/Debito non presente su Redmine — crearlo su Redmine/)).toBeVisible();
    const link = screen.getByRole("link", { name: /Nuova issue su Redmine/ });
    expect(link).toHaveAttribute(
      "href",
      "https://rm.test/projects/debito/issues/new?issue[tracker_id]=9",
    );
    expect(calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });

  it("con filtro «Solo aperti» il bucket «Solo in CTRL» non è affidabile (n/d)", async () => {
    setBridgeIssues([{ id: 1, subject: "Uno", due_date: "2027-01-01" }]);
    debts = [makeDebt({ id: "d2", external_id: "#555" })];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user, "open");
    expect(screen.getByRole("button", { name: /Solo in CTRL/ })).toHaveTextContent("n/d");
  });

  it("«Allinea tutti» aggiorna le scadenze con source=REDMINE, chiude e svuota i disallineati", async () => {
    setBridgeIssues([
      { id: 1, subject: "Scadenza diversa", due_date: "2026-01-10" }, // passata
      { id: 2, subject: "Chiuso su Redmine", status: { id: 5, name: "Chiuso" } },
      { id: 3, subject: "Riaperto", due_date: "2027-01-01" },
    ]);
    debts = [
      makeDebt({ id: "d1", external_id: "#1", version: 4 }),
      makeDebt({ id: "d2", external_id: "#2" }),
      makeDebt({ id: "d3", external_id: "#3", status: "CHIUSO" }),
    ];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    expect(screen.getByRole("button", { name: /Disallineati/ })).toHaveTextContent("3");
    expect(screen.getByText(/non viene riaperto/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Allinea tutti da Redmine/ }));

    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Disallineati/ })).toHaveTextContent("1"),
    );
    const patch = calls.find((c) => c.method === "PATCH" && c.path === "/debts/d1");
    expect(patch?.body).toMatchObject({
      due_date: "2026-01-10",
      source: "REDMINE",
      expected_version: 4,
    });
    const close = calls.find((c) => c.method === "POST" && c.path === "/debts/d2/close");
    expect(close?.body).toEqual({ note: "Chiuso su Redmine #2" });
    // D4: il debito chiuso in CTRL non viene riaperto
    expect(calls.some((c) => c.path.startsWith("/debts/d3") && c.method !== "GET")).toBe(false);
  });

  it("«Allinea da Redmine» sulla singola riga", async () => {
    setBridgeIssues([{ id: 1, subject: "Scadenza diversa", due_date: "2027-06-01" }]);
    debts = [makeDebt({ id: "d1", external_id: "#1" })];
    stubApi();
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    await user.click(screen.getByRole("button", { name: "Allinea da Redmine il ticket #1" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({
        due_date: "2027-06-01",
        source: "REDMINE",
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Allineati/ })).toHaveTextContent("1"),
    );
  });

  it("senza capability gli allineamenti non sono disponibili", async () => {
    setBridgeIssues([{ id: 1, subject: "X", due_date: "2027-06-01" }]);
    debts = [makeDebt({ id: "d1", external_id: "#1" })];
    stubApi();
    const user = userEvent.setup();
    renderPanel(false);
    await loadAll(user);
    expect(screen.queryByRole("button", { name: /Allinea (da|tutti)/ })).not.toBeInTheDocument();
  });

  it("import: preserva la scadenza passata di Redmine e invia source=REDMINE", async () => {
    setBridgeIssues([
      {
        id: 10,
        subject: "Debito scaduto",
        due_date: "2020-02-03",
        custom_fields: [
          { id: 1, name: "Codice Progetto (PPM)", value: "PPM1" },
          { id: 2, name: "Owner della Remediation", value: "Mario Rossi" },
          { id: 3, name: "Categoria Debito", value: "Sicurezza" },
        ],
      },
    ]);
    stubApi({
      projects: [{ id: "p1", code: "SOL-1", name: "Progetto Uno", demand_id: "PPM1" }],
      persons: [{ id: "o1", full_name: "Mario Rossi" }],
    });
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    const importBtn = await screen.findByRole("button", { name: /Importa/ });
    await waitFor(() => expect(importBtn).toBeEnabled());
    await user.click(importBtn);
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path === "/debts")).toBe(true),
    );
    const post = calls.find((c) => c.method === "POST" && c.path === "/debts");
    expect(post?.body).toMatchObject({
      external_id: "#10",
      due_date: "2020-02-03",
      source: "REDMINE",
      category: "SICUREZZA",
    });
    expect(String(post?.body?.description)).not.toMatch(/Scadenza originale/);
  });

  it("import bloccato se Redmine non ha una scadenza", async () => {
    setBridgeIssues([
      {
        id: 11,
        subject: "Senza scadenza",
        custom_fields: [
          { id: 1, name: "Codice Progetto (PPM)", value: "PPM1" },
          { id: 2, name: "Owner della Remediation", value: "Mario Rossi" },
        ],
      },
    ]);
    stubApi({
      projects: [{ id: "p1", code: "SOL-1", name: "Progetto Uno", demand_id: "PPM1" }],
      persons: [{ id: "o1", full_name: "Mario Rossi" }],
    });
    const user = userEvent.setup();
    renderPanel();
    await loadAll(user);

    const row = (await screen.findByText("Senza scadenza")).closest("tr") as HTMLElement;
    expect(within(row).getByText(/import bloccato/)).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: /Importa/ })).toBeDisabled();
  });
});
