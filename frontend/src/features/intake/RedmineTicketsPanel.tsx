import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Eye, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Input, Select } from "@/components/Controls";
import { Modal } from "@/components/Modal";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import {
  fetchRedmineIssue,
  getCustomField,
  pingRedmineBridge,
  type RedmineIssue,
} from "@/lib/redmineBridge";
import { fetchAllRedmineIssues, REDMINE_MAX_ISSUES } from "@/lib/redmineIssuesPaging";

interface UserRedmineSettings {
  base_url: string;
  sa_project: string;
  sa_tracker_id: string;
}

export function RedmineTicketsPanel() {
  const settings = useQuery({
    queryKey: ["redmine-settings"],
    queryFn: () => api.get<UserRedmineSettings>("/auth/redmine-settings"),
  });

  const [issues, setIssues] = useState<RedmineIssue[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [complete, setComplete] = useState(true);
  const [statusFilter, setStatusFilter] = useState("open");
  const [assigneeFilter, setAssigneeFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const baseUrl = (settings.data?.base_url || "https://redmine.gbm.lan").replace(/\/+$/, "");
  const saProject = settings.data?.sa_project || "richieste-sa";
  const saTrackerId = settings.data?.sa_tracker_id || "259";

  const loadTickets = async (nextStatus = statusFilter) => {
    setLoading(true);
    setError(null);
    try {
      const ping = await pingRedmineBridge(2500);
      if (!ping?.installed) {
        setError(
          "Estensione Redmine Bridge non rilevata su questa scheda. Se l'hai appena installata o ricaricata, premi F5; altrimenti aprila da Impostazioni personali -> Wizard installazione.",
        );
        return;
      }
      const res = await fetchAllRedmineIssues({
        project_id: saProject,
        tracker_id: saTrackerId || undefined,
        status_id: nextStatus,
      });
      // La paginazione usa un ordinamento stabile per id: qui si ripristina "aggiornati di recente".
      setIssues(
        [...res.issues].sort((a, b) => (b.updated_on ?? "").localeCompare(a.updated_on ?? "")),
      );
      setTotalCount(res.totalCount);
      setComplete(res.complete);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore durante la lettura da Redmine.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (settings.isLoading) return;
    void loadTickets(statusFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.isLoading, statusFilter]);

  const assignees = useMemo(() => {
    const names = new Set<string>();
    for (const it of issues) {
      if (it.assigned_to?.name) names.add(it.assigned_to.name);
    }
    return Array.from(names).sort((a, b) => a.localeCompare(b, "it"));
  }, [issues]);

  const stats = useMemo(() => {
    let unassigned = 0;
    let inProgress = 0;
    let withDue = 0;
    for (const it of issues) {
      if (!it.assigned_to?.name) unassigned += 1;
      if ((it.status?.name || "").toLowerCase().includes("lavoraz")) inProgress += 1;
      if (it.due_date) withDue += 1;
    }
    return { unassigned, inProgress, withDue };
  }, [issues]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return issues.filter((it) => {
      if (assigneeFilter === "__NONE__" && it.assigned_to?.name) return false;
      if (
        assigneeFilter &&
        assigneeFilter !== "__NONE__" &&
        it.assigned_to?.name !== assigneeFilter
      ) {
        return false;
      }
      if (!q) return true;
      const rfc = getCustomField(it, "RFC").toLowerCase();
      const ci = getCustomField(it, "Nome", "Nome Configuration Item").toLowerCase();
      const sd = getCustomField(it, "Solution Design").toLowerCase();
      const office = getCustomField(it, "Uffici Referenti Change").toLowerCase();
      return (
        String(it.id).includes(q) ||
        it.subject.toLowerCase().includes(q) ||
        rfc.includes(q) ||
        ci.includes(q) ||
        sd.includes(q) ||
        office.includes(q) ||
        (it.assigned_to?.name || "").toLowerCase().includes(q)
      );
    });
  }, [issues, assigneeFilter, search]);

  return (
    <div className="space-y-5">
      {/* KPI sintetici */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs text-muted-foreground">Ticket su Redmine ({saProject})</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">{totalCount}</p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs text-muted-foreground">In lavorazione</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-accent">{stats.inProgress}</p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs text-muted-foreground">Non assegnati</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
            {stats.unassigned}
          </p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs text-muted-foreground">Con scadenza</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
            {stats.withDue}
          </p>
        </div>
      </div>

      {/* Barra filtri */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Cerca #ID, oggetto, RFC, CI, Solution Design…"
            aria-label="Cerca ticket Redmine"
            className="w-72"
          />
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
          <Select
            value={assigneeFilter}
            onChange={(e) => setAssigneeFilter(e.target.value)}
            aria-label="Filtra per assegnatario"
            className="w-48"
          >
            <option value="">Tutti gli assegnatari</option>
            <option value="__NONE__">Non assegnati</option>
            {assignees.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </Select>
        </div>

        <div className="flex items-center gap-2">
          <Link to="/impostazioni" className="text-xs text-accent hover:underline">
            Impostazioni Redmine
          </Link>
          <Button
            variant="secondary"
            disabled={loading}
            onClick={() => void loadTickets(statusFilter)}
          >
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden />
            Aggiorna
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

      {!loading && !complete && (
        <div
          role="alert"
          className="rounded-lg border border-warn/40 bg-warn/10 p-3 text-sm text-foreground"
        >
          Elenco parziale: mostrati {issues.length} ticket su {totalCount} (tetto di sicurezza{" "}
          {REDMINE_MAX_ISSUES}). Restringi i filtri su Redmine per vedere i restanti.
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-border bg-card py-12 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Caricamento ticket da Redmine…
        </div>
      ) : (
        <div className="overflow-auto rounded-xl border border-border bg-card">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">#</th>
                <th className="px-3 py-2.5">Oggetto / Solution Design</th>
                <th className="px-3 py-2.5">RFC / CI</th>
                <th className="px-3 py-2.5">Ufficio Change</th>
                <th className="px-3 py-2.5">Stato / Priorità</th>
                <th className="px-3 py-2.5">Assegnato a</th>
                <th className="px-3 py-2.5">Aggiornato</th>
                <th className="px-3 py-2.5 text-right">Dettaglio</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border align-top">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-10 text-center text-muted-foreground">
                    Nessun ticket trovato per i filtri selezionati.
                  </td>
                </tr>
              ) : (
                filtered.map((issue) => {
                  const rfc = getCustomField(issue, "RFC");
                  const ci = getCustomField(issue, "Nome", "Nome Configuration Item");
                  const sd = getCustomField(issue, "Solution Design");
                  const office = getCustomField(issue, "Uffici Referenti Change");
                  return (
                    <tr key={issue.id} className="hover:bg-elevated">
                      <td className="whitespace-nowrap px-3 py-2.5 font-mono text-xs">
                        <a
                          href={`${baseUrl}/issues/${issue.id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-accent hover:underline"
                        >
                          #{issue.id} <ExternalLink className="size-3" aria-hidden />
                        </a>
                      </td>
                      <td className="max-w-md px-3 py-2.5">
                        <button
                          type="button"
                          onClick={() => setSelectedId(issue.id)}
                          className="text-left font-medium text-foreground hover:text-accent hover:underline"
                        >
                          {issue.subject}
                        </button>
                        {sd && <p className="mt-0.5 text-xs text-muted-foreground">SD: {sd}</p>}
                      </td>
                      <td className="max-w-[14rem] px-3 py-2.5 text-xs">
                        {rfc && <p className="font-mono text-foreground">{rfc}</p>}
                        {ci && (
                          <p className="truncate text-muted-foreground" title={ci}>
                            {ci}
                          </p>
                        )}
                        {!rfc && !ci && <span className="text-muted-foreground">–</span>}
                      </td>
                      <td className="max-w-[12rem] px-3 py-2.5 text-xs text-muted-foreground">
                        {office || "–"}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-xs">
                        <p className="font-medium text-foreground">{issue.status?.name || "–"}</p>
                        <p className="text-muted-foreground">{issue.priority?.name || "–"}</p>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-xs">
                        {issue.assigned_to?.name || (
                          <span className="text-muted-foreground">Non assegnato</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-xs tabular-nums text-muted-foreground">
                        {formatDate(issue.updated_on?.slice(0, 10))}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right">
                        <Button
                          variant="secondary"
                          className="px-2"
                          title="Visualizza dettaglio ticket"
                          aria-label={`Dettaglio ticket #${issue.id}`}
                          onClick={() => setSelectedId(issue.id)}
                        >
                          <Eye className="size-4" aria-hidden />
                        </Button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {selectedId !== null && (
        <RedmineTicketDetailModal
          issueId={selectedId}
          baseUrl={baseUrl}
          onClose={() => setSelectedId(null)}
        />
      )}
    </div>
  );
}

function RedmineTicketDetailModal({
  issueId,
  baseUrl,
  onClose,
}: {
  issueId: number;
  baseUrl: string;
  onClose: () => void;
}) {
  const [issue, setIssue] = useState<RedmineIssue | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    fetchRedmineIssue(issueId)
      .then((res) => {
        if (alive) setIssue(res.issue);
      })
      .catch((err) => {
        if (alive) {
          setError(err instanceof Error ? err.message : "Errore lettura dettaglio ticket.");
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [issueId]);

  const nonEmptyFields = (issue?.custom_fields ?? []).filter((f) => {
    if (f.value === null || f.value === undefined) return false;
    return Array.isArray(f.value) ? f.value.some(Boolean) : String(f.value).trim() !== "";
  });

  const notes = (issue?.journals ?? []).filter((j) => (j.notes || "").trim().length > 0);

  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title={issue ? `#${issue.id} · ${issue.subject}` : `Ticket Redmine #${issueId}`}
      description={
        issue
          ? `${issue.tracker?.name || "Ticket"} · Solo visualizzazione (master su Redmine)`
          : "Caricamento da Redmine…"
      }
      wide
    >
      {loading && (
        <div className="flex items-center justify-center gap-2 py-8 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Lettura dettaglio da Redmine…
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger"
        >
          {error}
        </div>
      )}

      {issue && !loading && (
        <div className="max-h-[70vh] space-y-4 overflow-y-auto pr-1 text-sm">
          {/* Metadati principali */}
          <div className="grid gap-3 rounded-lg border border-border bg-sunken p-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">Stato</p>
              <p className="mt-0.5 font-medium text-foreground">{issue.status?.name || "–"}</p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">Priorità</p>
              <p className="mt-0.5 font-medium text-foreground">{issue.priority?.name || "–"}</p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">Assegnato a</p>
              <p className="mt-0.5 font-medium text-foreground">
                {issue.assigned_to?.name || "Non assegnato"}
              </p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">Autore</p>
              <p className="mt-0.5 text-foreground">{issue.author?.name || "–"}</p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                Inizio / Scadenza
              </p>
              <p className="mt-0.5 tabular-nums text-foreground">
                {formatDate(issue.start_date)} / {formatDate(issue.due_date)}
              </p>
            </div>
            <div>
              <p className="text-2xs uppercase tracking-wide text-muted-foreground">
                Completamento
              </p>
              <p className="mt-0.5 tabular-nums text-foreground">{issue.done_ratio ?? 0}%</p>
            </div>
          </div>

          {/* Custom fields */}
          {nonEmptyFields.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
                Attributi Redmine
              </p>
              <div className="grid gap-2 rounded-lg border border-border bg-card p-3 sm:grid-cols-2">
                {nonEmptyFields.map((f) => (
                  <div key={f.id}>
                    <p className="text-2xs text-muted-foreground">{f.name}</p>
                    <p className="break-words text-xs font-medium text-foreground">
                      {Array.isArray(f.value) ? f.value.join(", ") : String(f.value)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Descrizione */}
          <div className="space-y-1">
            <p className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
              Descrizione
            </p>
            <p className="whitespace-pre-wrap rounded-lg border border-border bg-card p-3 text-xs text-foreground">
              {issue.description || "Nessuna descrizione."}
            </p>
          </div>

          {/* Note recenti */}
          {notes.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
                Note recenti ({notes.length})
              </p>
              <div className="space-y-2">
                {notes.slice(-5).map((j) => (
                  <div key={j.id} className="rounded-lg border border-border bg-card p-3 text-xs">
                    <p className="text-2xs text-muted-foreground">
                      <strong>{j.user?.name || "Utente"}</strong> ·{" "}
                      {formatDate(j.created_on?.slice(0, 10))}
                    </p>
                    <p className="mt-1 whitespace-pre-wrap text-foreground">{j.notes}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
            <a
              href={`${baseUrl}/issues/${issue.id}`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"
            >
              Apri e gestisci su Redmine <ExternalLink className="size-3.5" aria-hidden />
            </a>
            <Button variant="secondary" onClick={onClose}>
              Chiudi
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
