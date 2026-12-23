import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Input, Select } from "@/components/Controls";
import { useToast } from "@/components/Toast";
import { errorMessage, usePersons } from "@/features/projects/queries";
import type { ProjectRow } from "@/features/projects/types";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { getCustomField, pingRedmineBridge, type RedmineIssue } from "@/lib/redmineBridge";
import {
  buildRedmineNewIssueUrl,
  closeNote,
  computeReconciliation,
  getRedmineDueDate,
  importBlockReason,
  isOnlyCtrlReliable,
  mapCategory,
  mapSeverity,
  planIsEmpty,
  type MismatchRow,
} from "@/lib/redmineDebtSync";
import { fetchAllRedmineIssues, REDMINE_MAX_ISSUES } from "@/lib/redmineIssuesPaging";
import { useList } from "@/lib/useList";
import { cn } from "@/lib/utils";

import type { Debt } from "./types";

interface UserRedmineSettings {
  base_url: string;
  debt_project: string;
  debt_tracker_id?: string;
}

type SyncBucket = "ALL" | "ONLY_REDMINE" | "MISMATCH" | "MATCHED" | "ONLY_CTRL";

export function RedmineDebtSyncPanel({ canManage }: { canManage: boolean }) {
  const qc = useQueryClient();
  const { toast } = useToast();

  const settings = useQuery({
    queryKey: ["redmine-settings"],
    queryFn: () => api.get<UserRedmineSettings>("/auth/redmine-settings"),
  });
  const debts = useList<Debt>("debts", "/debts");
  const projects = useList<ProjectRow>("projects", "/projects");
  const persons = usePersons();

  const [issues, setIssues] = useState<RedmineIssue[] | null>(null);
  const [totalCount, setTotalCount] = useState(0);
  const [complete, setComplete] = useState(false);
  const [loadedStatus, setLoadedStatus] = useState("open");
  const [aligningId, setAligningId] = useState<string | null>(null);
  const [aligningAll, setAligningAll] = useState(false);
  const [statusFilter, setStatusFilter] = useState("open");
  const [bucket, setBucket] = useState<SyncBucket>("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [manualProjectByIssue, setManualProjectByIssue] = useState<Record<number, string>>({});
  const [manualOwnerByIssue, setManualOwnerByIssue] = useState<Record<number, string>>({});
  const [importingId, setImportingId] = useState<number | null>(null);

  const baseUrl = (settings.data?.base_url || "https://redmine.gbm.lan").replace(/\/+$/, "");
  const debtProject = settings.data?.debt_project || "gestione-debito-tecnico";
  const debtTrackerId = (settings.data?.debt_tracker_id || "").trim();

  const loadFromRedmine = async () => {
    setLoading(true);
    setError(null);
    try {
      const ping = await pingRedmineBridge(2500);
      if (!ping?.installed) {
        setError(
          "Estensione Redmine Bridge non rilevata su questa scheda. Se l'hai appena installata o ricaricata in Edge/Chrome, premi F5 per ricaricare CTRL Solution; altrimenti installala da Impostazioni personali -> Wizard installazione.",
        );
        return;
      }
      const res = await fetchAllRedmineIssues({
        project_id: debtProject,
        tracker_id: debtTrackerId || undefined,
        status_id: statusFilter,
      });
      setIssues(res.issues);
      setTotalCount(res.totalCount);
      setComplete(res.complete);
      setLoadedStatus(statusFilter);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore durante la lettura da Redmine.");
    } finally {
      setLoading(false);
    }
  };

  const projectByPpm = useMemo(() => {
    const map = new Map<string, ProjectRow>();
    for (const p of projects.data ?? []) {
      if (p.demand_id) map.set(p.demand_id.trim().toLowerCase(), p);
    }
    return map;
  }, [projects.data]);

  const reconciliation = useMemo(
    () => (issues ? computeReconciliation(issues, debts.data ?? []) : null),
    [issues, debts.data],
  );
  const onlyCtrlReliable = isOnlyCtrlReliable({ complete, statusFilter: loadedStatus });
  const newIssueUrl = buildRedmineNewIssueUrl(baseUrl, debtProject, debtTrackerId);

  const importDebt = useMutation({
    mutationFn: async ({
      issue,
      projectId,
      ownerId,
    }: {
      issue: RedmineIssue;
      projectId: string;
      ownerId: string;
    }) => {
      // Redmine è il master: la scadenza si preserva così com'è (anche se già passata).
      const blocked = importBlockReason(issue);
      if (blocked) throw new Error(blocked);
      const rmDue = getRedmineDueDate(issue) as string;
      setImportingId(issue.id);
      const remediation = getCustomField(issue, "Remediation");
      const ownerRm = getCustomField(issue, "Owner della Remediation", "Owner del Debito");
      const ppm = getCustomField(issue, "Codice Progetto (PPM)");
      const desc = [
        issue.subject,
        ppm ? `PPM: ${ppm}` : "",
        ownerRm ? `Owner Redmine: ${ownerRm}` : "",
      ]
        .filter(Boolean)
        .join(" · ");

      return api.post<Debt>("/debts", {
        project: projectId,
        owner: ownerId,
        origin_kind: "MANUAL",
        external_id: `#${issue.id}`,
        category: mapCategory(issue),
        severity: mapSeverity(issue),
        description: desc,
        remediation_plan: remediation || "",
        due_date: rmDue,
        source: "REDMINE",
      });
    },
    onSuccess: async (_created, vars) => {
      await qc.invalidateQueries({ queryKey: ["/debts"] });
      await qc.invalidateQueries({ queryKey: ["debts"] });
      toast({ title: `Debito #${vars.issue.id} importato in CTRL Solution`, tone: "ok" });
    },
    onError: (err) => toast({ title: errorMessage(err), tone: "danger" }),
    onSettled: () => setImportingId(null),
  });

  /** Allinea un debito CTRL alla issue Redmine (master): PATCH con source=REDMINE e/o chiusura. */
  const alignRow = async ({ issue, debt, plan }: MismatchRow) => {
    if (Object.keys(plan.patch).length > 0) {
      await api.patch<Debt>(`/debts/${debt.id}`, {
        ...plan.patch,
        source: "REDMINE",
        expected_version: debt.version,
      });
    }
    if (plan.close) {
      await api.post(`/debts/${debt.id}/close`, { note: closeNote(issue) });
    }
  };

  const refreshDebts = async () => {
    await qc.invalidateQueries({ queryKey: ["/debts"] });
    await qc.invalidateQueries({ queryKey: ["debts"] });
  };

  const alignOne = async (row: MismatchRow) => {
    setAligningId(row.debt.id);
    try {
      await alignRow(row);
      toast({ title: `Debito #${row.issue.id} allineato a Redmine`, tone: "ok" });
    } catch (err) {
      toast({ title: errorMessage(err), tone: "danger" });
    } finally {
      await refreshDebts();
      setAligningId(null);
    }
  };

  const alignAll = async (rows: MismatchRow[]) => {
    const todo = rows.filter((r) => !planIsEmpty(r.plan));
    if (todo.length === 0) return;
    setAligningAll(true);
    let ok = 0;
    const failed: string[] = [];
    for (const row of todo) {
      try {
        await alignRow(row);
        ok += 1;
      } catch (err) {
        failed.push(`#${row.issue.id}: ${errorMessage(err)}`);
      }
    }
    await refreshDebts();
    setAligningAll(false);
    toast({
      title:
        failed.length === 0
          ? `Allineati ${ok} debiti a Redmine`
          : `Allineati ${ok} su ${todo.length}. Errori: ${failed.join(" · ")}`,
      tone: failed.length === 0 ? "ok" : "danger",
    });
  };

  const q = search.trim().toLowerCase();
  const matchSearchIssue = (issue: RedmineIssue) => {
    if (!q) return true;
    const ppm = getCustomField(issue, "Codice Progetto (PPM)").toLowerCase();
    return (
      String(issue.id).includes(q) || issue.subject.toLowerCase().includes(q) || ppm.includes(q)
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-4">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Quadratura Debito Tecnico con Redmine (<code>{debtProject}</code>)
          </h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Confronta i ticket Redmine tramite <code>#ID</code> e abbina automaticamente i progetti
            tramite <strong>Codice Progetto (PPM)</strong> ↔ <code>demand_id</code>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Stato ticket Redmine"
            className="w-36"
          >
            <option value="open">Solo aperti</option>
            <option value="*">Tutti gli stati</option>
            <option value="closed">Solo chiusi</option>
          </Select>
          <Button variant="primary" disabled={loading} onClick={() => void loadFromRedmine()}>
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden />
            {loading ? "Interrogazione…" : issues ? "Aggiorna da Redmine" : "Interroga Redmine"}
          </Button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger"
        >
          {error}
        </div>
      )}

      {reconciliation && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {(
              [
                [
                  "ONLY_REDMINE",
                  "Solo su Redmine",
                  reconciliation.onlyRedmine.length,
                  "text-accent",
                ],
                ["MISMATCH", "Disallineati", reconciliation.mismatched.length, "text-danger"],
                ["MATCHED", "Allineati", reconciliation.matched.length, "text-ok"],
                [
                  "ONLY_CTRL",
                  "Solo in CTRL (aperti)",
                  onlyCtrlReliable ? String(reconciliation.onlyCtrl.length) : "n/d",
                  "text-muted-foreground",
                ],
              ] as const
            ).map(([key, label, count, tone]) => (
              <button
                key={key}
                type="button"
                onClick={() => setBucket(bucket === key ? "ALL" : key)}
                className={cn(
                  "rounded-xl border bg-card p-4 text-left transition-colors",
                  bucket === key
                    ? "border-accent ring-1 ring-accent"
                    : "border-border hover:bg-elevated",
                )}
              >
                <p className="text-xs text-muted-foreground">{label}</p>
                <p className={cn("mt-1 text-2xl font-semibold tabular-nums", tone)}>{count}</p>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <Input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca per #ID, oggetto o PPM…"
              className="w-64"
            />
            <span className="text-xs text-muted-foreground">
              Recuperati {issues?.length ?? 0} di {totalCount} ticket da Redmine
            </span>
          </div>

          {!complete && (
            <div
              role="alert"
              className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm text-foreground"
            >
              <AlertTriangle className="mr-1.5 inline size-4 text-warn" aria-hidden />
              Caricamento incompleto: letti {issues?.length ?? 0} ticket su {totalCount} (tetto di
              sicurezza {REDMINE_MAX_ISSUES}). Il confronto è parziale: il bucket «Solo in CTRL» non
              viene mostrato.
            </div>
          )}
          {complete && loadedStatus !== "*" && (
            <p className="text-xs text-muted-foreground">
              Il bucket «Solo in CTRL» è calcolato solo con «Tutti gli stati»: con il filtro attuale
              un debito il cui ticket è chiuso su Redmine risulterebbe erroneamente assente.
            </p>
          )}

          {(bucket === "ALL" || bucket === "ONLY_REDMINE") && (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Solo su Redmine ({reconciliation.onlyRedmine.filter(matchSearchIssue).length})
              </h3>
              <div className="overflow-auto rounded-xl border border-border bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Oggetto / Categoria</th>
                      <th className="px-3 py-2">PPM / Progetto CTRL</th>
                      <th className="px-3 py-2">Owner / Scadenza</th>
                      <th className="px-3 py-2 text-right">Azione</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {reconciliation.onlyRedmine.filter(matchSearchIssue).length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-3 py-6 text-center text-muted-foreground">
                          Nessun debito presente solo su Redmine.
                        </td>
                      </tr>
                    ) : (
                      reconciliation.onlyRedmine.filter(matchSearchIssue).map((issue) => {
                        const ppm = getCustomField(issue, "Codice Progetto (PPM)");
                        const autoProj = ppm ? projectByPpm.get(ppm.toLowerCase()) : undefined;
                        const selectedProjectId =
                          autoProj?.id || manualProjectByIssue[issue.id] || "";
                        const rmDue = getRedmineDueDate(issue);
                        const cat = getCustomField(issue, "Categoria Debito");
                        const owner = getCustomField(
                          issue,
                          "Owner della Remediation",
                          "Owner del Debito",
                        );
                        const matchedOwner = owner
                          ? (persons.data ?? []).find(
                              (p) =>
                                p.full_name.trim().toLowerCase() === owner.trim().toLowerCase(),
                            )
                          : undefined;
                        const selectedOwnerId =
                          matchedOwner?.id || manualOwnerByIssue[issue.id] || "";
                        return (
                          <tr key={issue.id} className="hover:bg-elevated">
                            <td className="whitespace-nowrap px-3 py-2 font-mono">
                              <a
                                href={`${baseUrl}/issues/${issue.id}`}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-accent hover:underline"
                              >
                                #{issue.id} <ExternalLink className="size-3" aria-hidden />
                              </a>
                            </td>
                            <td className="max-w-sm px-3 py-2">
                              <p className="font-medium text-foreground">{issue.subject}</p>
                              <p className="text-2xs text-muted-foreground">
                                {issue.status?.name || "–"} {cat ? `· ${cat}` : ""}
                              </p>
                            </td>
                            <td className="px-3 py-2">
                              {ppm && (
                                <p className="font-mono text-2xs text-muted-foreground">
                                  PPM {ppm}
                                </p>
                              )}
                              {autoProj ? (
                                <Link
                                  to={`/progetti/${autoProj.id}`}
                                  className="font-medium text-ok hover:underline"
                                >
                                  {autoProj.code} · {autoProj.name}
                                </Link>
                              ) : (
                                <Select
                                  value={selectedProjectId}
                                  onChange={(e) =>
                                    setManualProjectByIssue((prev) => ({
                                      ...prev,
                                      [issue.id]: e.target.value,
                                    }))
                                  }
                                  aria-label={`Progetto per ticket #${issue.id}`}
                                  className="mt-1 h-7 w-48 text-xs"
                                >
                                  <option value="">Abbina progetto…</option>
                                  {(projects.data ?? []).map((p) => (
                                    <option key={p.id} value={p.id}>
                                      {p.code} · {p.name}
                                    </option>
                                  ))}
                                </Select>
                              )}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2">
                              <p>{owner || "–"}</p>
                              {!matchedOwner && (
                                <Select
                                  value={selectedOwnerId}
                                  onChange={(e) =>
                                    setManualOwnerByIssue((prev) => ({
                                      ...prev,
                                      [issue.id]: e.target.value,
                                    }))
                                  }
                                  aria-label={`Owner per ticket #${issue.id}`}
                                  className="mt-1 h-7 w-44 text-xs"
                                >
                                  <option value="">Seleziona owner…</option>
                                  {(persons.data ?? []).map((p) => (
                                    <option key={p.id} value={p.id}>
                                      {p.full_name}
                                    </option>
                                  ))}
                                </Select>
                              )}
                              {rmDue ? (
                                <p className="text-2xs tabular-nums text-muted-foreground">
                                  {formatDate(rmDue)}
                                </p>
                              ) : (
                                <p
                                  className="text-2xs text-danger"
                                  title={importBlockReason(issue) ?? ""}
                                >
                                  Senza scadenza su Redmine: import bloccato
                                </p>
                              )}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-right">
                              {canManage ? (
                                <Button
                                  variant="primary"
                                  disabled={
                                    !selectedProjectId ||
                                    !selectedOwnerId ||
                                    !rmDue ||
                                    importingId === issue.id
                                  }
                                  onClick={() =>
                                    importDebt.mutate({
                                      issue,
                                      projectId: selectedProjectId,
                                      ownerId: selectedOwnerId,
                                    })
                                  }
                                >
                                  {importingId === issue.id ? (
                                    <Loader2 className="size-3.5 animate-spin" aria-hidden />
                                  ) : (
                                    <Download className="size-3.5" aria-hidden />
                                  )}
                                  Importa
                                </Button>
                              ) : (
                                <span className="text-2xs text-muted-foreground">Sola lettura</span>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {(bucket === "ALL" || bucket === "MISMATCH") && reconciliation.mismatched.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-danger">
                  Disallineati ({reconciliation.mismatched.length})
                </h3>
                {canManage && (
                  <Button
                    variant="primary"
                    disabled={
                      aligningAll ||
                      aligningId !== null ||
                      reconciliation.mismatched.every((r) => planIsEmpty(r.plan))
                    }
                    onClick={() => void alignAll(reconciliation.mismatched)}
                  >
                    {aligningAll ? (
                      <Loader2 className="size-3.5 animate-spin" aria-hidden />
                    ) : (
                      <RefreshCw className="size-3.5" aria-hidden />
                    )}
                    Allinea tutti da Redmine
                  </Button>
                )}
              </div>
              <div className="overflow-auto rounded-xl border border-danger/30 bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Progetto CTRL</th>
                      <th className="px-3 py-2">Oggetto</th>
                      <th className="px-3 py-2">Disallineamento</th>
                      <th className="px-3 py-2 text-right">Azione</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {reconciliation.mismatched.map((row) => {
                      const { issue, debt, reasons, plan } = row;
                      return (
                        <tr key={issue.id} className="hover:bg-elevated">
                          <td className="px-3 py-2 font-mono">
                            <a
                              href={`${baseUrl}/issues/${issue.id}`}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-accent hover:underline"
                            >
                              #{issue.id} <ExternalLink className="size-3" aria-hidden />
                            </a>
                          </td>
                          <td className="px-3 py-2">
                            <Link
                              to={`/progetti/${debt.project}`}
                              className="font-mono text-accent hover:underline"
                            >
                              {debt.project_code}
                            </Link>
                          </td>
                          <td className="px-3 py-2">{issue.subject}</td>
                          <td className="px-3 py-2 text-danger">
                            <span className="inline-flex items-center gap-1">
                              <AlertTriangle className="size-3.5 shrink-0" aria-hidden />
                              {reasons.join(" · ")}
                            </span>
                            {plan.reopenBlocked && (
                              <p className="mt-1 text-2xs text-warn">
                                Ticket riaperto su Redmine ma debito chiuso in CTRL: non viene
                                riaperto automaticamente. Valuta se registrare un nuovo debito.
                              </p>
                            )}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2 text-right">
                            {canManage && !planIsEmpty(plan) ? (
                              <Button
                                variant="secondary"
                                disabled={aligningAll || aligningId !== null}
                                onClick={() => void alignOne(row)}
                                aria-label={`Allinea da Redmine il ticket #${issue.id}`}
                              >
                                {aligningId === debt.id ? (
                                  <Loader2 className="size-3.5 animate-spin" aria-hidden />
                                ) : (
                                  <RefreshCw className="size-3.5" aria-hidden />
                                )}
                                Allinea da Redmine
                              </Button>
                            ) : (
                              <span className="text-2xs text-muted-foreground">
                                {canManage ? "Nessuna azione automatica" : "Sola lettura"}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {(bucket === "ALL" || bucket === "MATCHED") && reconciliation.matched.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-ok">
                Allineati ({reconciliation.matched.length})
              </h3>
              <div className="overflow-auto rounded-xl border border-border bg-card">
                <table className="w-full text-left text-xs">
                  <thead className="bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Progetto CTRL</th>
                      <th className="px-3 py-2">Oggetto</th>
                      <th className="px-3 py-2">Stato</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {reconciliation.matched.map(({ issue, debt }) => (
                      <tr key={issue.id} className="hover:bg-elevated">
                        <td className="px-3 py-2 font-mono">#{issue.id}</td>
                        <td className="px-3 py-2 font-mono">{debt.project_code}</td>
                        <td className="px-3 py-2">{issue.subject}</td>
                        <td className="px-3 py-2 text-ok">
                          <span className="inline-flex items-center gap-1">
                            <CheckCircle2 className="size-3.5" aria-hidden /> Quadrato
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {(bucket === "ALL" || bucket === "ONLY_CTRL") &&
            onlyCtrlReliable &&
            reconciliation.onlyCtrl.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Solo in CTRL Solution · Aperti ({reconciliation.onlyCtrl.length})
                </h3>
                <div className="overflow-auto rounded-xl border border-border bg-card">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
                      <tr>
                        <th className="px-3 py-2">ID esterno</th>
                        <th className="px-3 py-2">Progetto</th>
                        <th className="px-3 py-2">Descrizione</th>
                        <th className="px-3 py-2">Scadenza</th>
                        <th className="px-3 py-2">Azione suggerita</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {reconciliation.onlyCtrl.map((d) => (
                        <tr key={d.id} className="hover:bg-elevated">
                          <td className="px-3 py-2 font-mono">{d.external_id || "–"}</td>
                          <td className="px-3 py-2">
                            <Link
                              to={`/progetti/${d.project}`}
                              className="font-mono text-accent hover:underline"
                            >
                              {d.project_code}
                            </Link>
                          </td>
                          <td className="px-3 py-2">{d.description || d.control_code || "–"}</td>
                          <td className="px-3 py-2 tabular-nums">{formatDate(d.due_date)}</td>
                          <td className="px-3 py-2">
                            <p className="text-muted-foreground">
                              Debito non presente su Redmine — crearlo su Redmine
                            </p>
                            <a
                              href={newIssueUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 text-accent hover:underline"
                            >
                              Nuova issue su Redmine <ExternalLink className="size-3" aria-hidden />
                            </a>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
        </>
      )}
    </div>
  );
}
