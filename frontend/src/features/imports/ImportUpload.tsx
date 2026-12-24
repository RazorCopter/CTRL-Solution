import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Loader2, ShieldCheck, Upload } from "lucide-react";
import { useRef, useState } from "react";

import { Button, Input } from "@/components/Controls";
import { Modal } from "@/components/Modal";
import { StatusBadge } from "@/components/StatusBadge";
import { api } from "@/lib/api";
import { todayIso } from "@/lib/dates";
import { errorMessage } from "@/features/projects/queries";
import { cn } from "@/lib/utils";

export interface PreviewResult {
  file_hash: string;
  as_of: string;
  confirm_hash: string;
  report: {
    projects: number;
    sheets: {
      sheet: string;
      action: string;
      project?: string;
      sessions_imported: number;
      distinta_sd_id?: number | null;
      subproject?: string;
      match?: string;
    }[];
    counters: Record<string, number>;
    anomalies_total: number;
    anomalies_by_rule: Record<string, number>;
    catalog?: {
      code: string;
      created: boolean;
      controls: number;
      changes?: {
        base?: string;
        added?: string[];
        removed?: string[];
        changed?: { code: string }[];
      };
    };
  };
  anomalies: { rule: string; severity: string; sheet: string; message: string }[];
}

/** Come lo sheet è stato agganciato al progetto (IMP-19). */
const MATCH_LABEL: Record<string, string> = {
  distinta: "per Distinta",
  sheet: "per nome sheet",
  new: "nuovo",
  ambiguous: "ambiguo",
  conflict: "in conflitto",
};

const ACTION_LABEL: Record<string, { label: string; tone: string }> = {
  created: { label: "Nuovo progetto", tone: "border-ok/30 bg-ok-subtle text-ok" },
  updated: { label: "Aggiornato", tone: "border-warn/30 bg-warn-subtle text-warn" },
  unchanged: { label: "Invariato", tone: "border-border bg-muted text-muted-foreground" },
  ignored_managed_in_app: {
    label: "Ignorato: gestito in app",
    tone: "border-accent/30 bg-accent-subtle text-accent",
  },
  skipped_conflict: {
    label: "Non importato: aggancio Distinta",
    tone: "border-danger/30 bg-danger-subtle text-danger",
  },
};

function Counter({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-lg border border-border bg-sunken p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className={cn("mt-2 text-2xl font-semibold tabular-nums", tone)}>{value}</p>
    </div>
  );
}

/** Upload → anteprima (nessuna scrittura) → applicazione con hash di conferma (IL-008). */
export function ImportUpload() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [asOf, setAsOf] = useState(todayIso());
  const [confirming, setConfirming] = useState(false);

  const preview = useMutation({
    mutationFn: () => {
      const body = new FormData();
      if (file) body.append("file", file);
      body.append("as_of", asOf);
      return api.post<PreviewResult>("/imports/batches/preview", body);
    },
  });
  const apply = useMutation({
    mutationFn: (p: PreviewResult) =>
      api.post("/imports/batches/apply", {
        file_hash: p.file_hash,
        as_of: p.as_of,
        confirm_hash: p.confirm_hash,
      }),
    onSuccess: async () => {
      setConfirming(false);
      preview.reset();
      setFile(null);
      if (input.current) input.current.value = "";
      await Promise.all(
        ["batches", "anomalies", "projects", "project"].map((key) =>
          queryClient.invalidateQueries({ queryKey: [key] }),
        ),
      );
    },
  });
  const result = preview.data;
  const c = result?.report.counters ?? {};

  return (
    <section
      className="space-y-4 rounded-xl border border-border bg-card p-6 shadow-subtle"
      aria-label="Nuovo import"
    >
      <div>
        <h2 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
          <Upload className="size-5 text-accent" aria-hidden /> Nuovo import
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Carica l&apos;Excel dei controlli: vedrai un&apos;anteprima senza che nulla venga scritto.
          L&apos;import si applica solo dopo conferma e si può annullare (rollback). I progetti già
          gestiti in app non vengono aggiornati.
        </p>
      </div>
      <form
        className="flex flex-wrap items-end gap-4 rounded-lg border border-border bg-sunken p-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (file) preview.mutate();
        }}
      >
        <label className="space-y-1 text-sm">
          <span className="font-medium">File Excel (.xlsx)</span>
          <Input
            ref={input}
            type="file"
            accept=".xlsx"
            className="block"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              preview.reset();
            }}
          />
        </label>
        <label className="space-y-1 text-sm">
          <span className="font-medium">Data di riferimento</span>
          <Input
            type="date"
            max={todayIso()}
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
            className="block"
          />
        </label>
        <Button type="submit" variant="secondary" disabled={!file || preview.isPending}>
          {preview.isPending ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <FileSpreadsheet className="size-4" aria-hidden />
          )}
          Anteprima
        </Button>
      </form>
      {preview.isError && (
        <p
          role="alert"
          className="rounded-lg border border-danger/30 bg-danger-subtle p-3 text-sm text-danger"
        >
          {errorMessage(preview.error)}
        </p>
      )}

      {result && (
        <div className="space-y-5 border-t border-border pt-5" data-testid="import-preview">
          <h3 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
            Anteprima · nessuna scrittura sul database
          </h3>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <Counter label="Progetti nel file" value={result.report.projects} />
            <Counter label="Nuovi" value={c.projects_created ?? 0} tone="text-ok" />
            <Counter label="Aggiornati" value={c.projects_updated ?? 0} tone="text-warn" />
            <Counter label="Invariati" value={c.projects_unchanged ?? 0} />
            <Counter
              label="Ignorati (gestiti in app)"
              value={c.projects_managed_in_app_skipped ?? 0}
              tone="text-accent"
            />
          </div>
          {result.report.catalog && (
            <p
              className={cn(
                "rounded-lg border p-3 text-sm",
                result.report.catalog.created
                  ? "border-warn/30 bg-warn-subtle text-warn"
                  : "border-border bg-sunken text-muted-foreground",
              )}
              data-testid="import-catalog"
            >
              {result.report.catalog.created ? (
                <>
                  Il foglio «Controlli Template» differisce dal catalogo{" "}
                  {result.report.catalog.changes?.base}: all&apos;applicazione verrà pubblicata la
                  versione <strong>{result.report.catalog.code}</strong> (
                  {result.report.catalog.controls} controlli
                  {result.report.catalog.changes?.changed?.length
                    ? `; modificati ${result.report.catalog.changes.changed.map((c) => c.code).join(", ")}`
                    : ""}
                  {result.report.catalog.changes?.removed?.length
                    ? `; non più previsti ${result.report.catalog.changes.removed.join(", ")}`
                    : ""}
                  {result.report.catalog.changes?.added?.length
                    ? `; nuovi ${result.report.catalog.changes.added.join(", ")}`
                    : ""}
                  ).
                </>
              ) : (
                <>
                  Catalogo controlli: <strong>{result.report.catalog.code}</strong> (
                  {result.report.catalog.controls} controlli).
                </>
              )}
            </p>
          )}
          <div
            className="overflow-auto rounded-lg border border-border"
            role="region"
            aria-label="Esiti per sheet dell'anteprima"
            tabIndex={0}
          >
            <table className="w-full min-w-[34rem] text-sm">
              <thead className="bg-muted text-left text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2">
                    Sheet
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Distinta / sotto-progetto
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Esito
                  </th>
                  <th scope="col" className="px-3 py-2">
                    Progetto
                  </th>
                  <th scope="col" className="px-3 py-2 text-right">
                    Sessioni
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {result.report.sheets.map((s) => {
                  const meta = ACTION_LABEL[s.action] ?? {
                    label: s.action,
                    tone: "border-border bg-muted",
                  };
                  return (
                    <tr key={s.sheet}>
                      <td className="px-3 py-2">{s.sheet}</td>
                      <td className="px-3 py-2">
                        {s.distinta_sd_id ? (
                          <span className="font-mono">{s.distinta_sd_id}</span>
                        ) : (
                          <span className="text-muted-foreground">–</span>
                        )}
                        {s.subproject ? ` · ${s.subproject}` : ""}
                        {s.match && (
                          <span className="ml-2 text-xs text-muted-foreground">
                            ({MATCH_LABEL[s.match] ?? s.match})
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={cn(
                            "rounded-full border px-2 py-0.5 text-xs font-medium",
                            meta.tone,
                          )}
                        >
                          {meta.label}
                        </span>
                      </td>
                      <td className="px-3 py-2 font-mono">{s.project ?? "–"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{s.sessions_imported}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-sunken px-3 py-2.5 text-sm">
            <span className="font-medium">{result.report.anomalies_total} anomalie:</span>
            {Object.entries(result.report.anomalies_by_rule).map(([rule, count]) => (
              <span
                key={rule}
                className="rounded-full border border-border bg-muted px-2 py-0.5 font-mono text-xs"
              >
                {rule} × {count}
              </span>
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-end gap-3">
            <Button type="button" variant="primary" onClick={() => setConfirming(true)}>
              <ShieldCheck className="size-4" aria-hidden /> Applica import…
            </Button>
          </div>
          {confirming && (
            <Modal
              open
              onOpenChange={(v) => !v && !apply.isPending && setConfirming(false)}
              title="Conferma l'import"
              description="L'import scrive sul database. Potrai annullarlo (rollback) finché non ne esegui uno più recente e finché i progetti non vengono modificati da interfaccia."
            >
              <dl className="space-y-1 rounded-lg border border-border bg-sunken p-3 text-sm">
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">File</dt>
                  <dd className="truncate">{file?.name}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">Data di riferimento</dt>
                  <dd>{result.as_of}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">Hash di conferma</dt>
                  <dd className="font-mono" data-testid="confirm-hash">
                    {result.confirm_hash.slice(0, 16)}…
                  </dd>
                </div>
              </dl>
              {apply.isError && (
                <p
                  role="alert"
                  className="mt-3 rounded-lg border border-danger/30 bg-danger-subtle p-3 text-sm text-danger"
                >
                  {errorMessage(apply.error)}
                </p>
              )}
              <div className="mt-5 flex justify-end gap-3">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={apply.isPending}
                  onClick={() => setConfirming(false)}
                >
                  Annulla
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  disabled={apply.isPending}
                  onClick={() => apply.mutate(result)}
                >
                  {apply.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{" "}
                  Applica import
                </Button>
              </div>
            </Modal>
          )}
        </div>
      )}
      {apply.isSuccess && (
        <p
          role="status"
          className="flex items-center gap-2 rounded-lg border border-ok/30 bg-ok-subtle p-3 text-sm text-ok"
        >
          <StatusBadge status="APPLIED" /> Import applicato.
        </p>
      )}
    </section>
  );
}
