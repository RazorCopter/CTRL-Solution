import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider } from "@/components/Toast";
import { ProjectLifecycleBar } from "../LifecyclePanel";
import type { ProjectDetail } from "../types";

afterEach(() => vi.unstubAllGlobals());

const project = {
  id: "proj-1",
  code: "SOL-2026-001",
  name: "Progetto Test",
  status: "ATTIVO",
  lifecycle_phase: "REALIZZAZIONE",
} as unknown as ProjectDetail;

function renderBar(canPass: boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            project_id: "proj-1",
            lifecycle_phase: "REALIZZAZIONE",
            triage_status: "ACCETTATA",
            version: 3,
            can_advance: true,
            can_override_gates: false,
            transitions: [],
            gates: [],
            assignments: [],
            next_gate: {
              gate_code: "G4_BUILD",
              can_pass: canPass,
              overridable: true,
              blocking: canPass ? [] : ["Eseguire almeno una sessione di verifica."],
              items: [
                {
                  key: "executed_session",
                  label: "Almeno una sessione di controllo eseguita",
                  ok: canPass,
                  detail: canPass ? "" : "Eseguire almeno una sessione di verifica.",
                  blocking: true,
                },
                {
                  key: "integrations_censite",
                  label: "Integrazioni del progetto censite",
                  ok: false,
                  detail: "Nessuna integrazione censita.",
                  blocking: false,
                },
              ],
            },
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
          <ProjectLifecycleBar project={project} />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Checklist gate: item non bloccanti", () => {
  it("mostra l'item informativo come avviso e il gate resta superabile", async () => {
    renderBar(true);
    fireEvent.click(await screen.findByRole("button", { name: /Avanza a Test/i }));

    expect(await screen.findByText("Integrazioni del progetto censite")).toBeInTheDocument();
    expect(screen.getByText(/Avviso \(non bloccante\)/)).toBeInTheDocument();
    expect(screen.getByLabelText("Avviso non bloccante")).toBeInTheDocument();
    // Gate verde: nessun riquadro "non ancora soddisfatto", conferma abilitata
    expect(screen.queryByText(/Gate non ancora soddisfatto/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Conferma avanzamento/i })).toBeEnabled();
  });

  it("un item bloccante non soddisfatto non è reso come avviso", async () => {
    renderBar(false);
    fireEvent.click(await screen.findByRole("button", { name: /Avanza a Test/i }));

    expect(await screen.findByText(/Gate non ancora soddisfatto/)).toBeInTheDocument();
    // Un solo avviso (l'item informativo), non quello bloccante
    expect(screen.getAllByText(/Avviso \(non bloccante\)/)).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Conferma avanzamento/i })).toBeDisabled();
  });
});
