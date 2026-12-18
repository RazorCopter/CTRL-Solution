import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, ExternalLink, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Input } from "@/components/Controls";
import { Modal } from "@/components/Modal";
import {
  errorMessage,
  useApplicationCIs,
  useArchitects,
  useOffices,
} from "@/features/projects/queries";
import type { ProjectRow } from "@/features/projects/types";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import {
  fetchRedmineIssues,
  getCustomField,
  pingRedmineBridge,
  type RedmineIssue,
} from "@/lib/redmineBridge";

interface UserRedmineSettings {
  base_url: string;
  sa_project: string;
  sa_tracker_id: string;
}

function mapRedminePriority(name?: string): "ALTA" | "MEDIA" | "BASSA" {
  const n = (name || "").toLowerCase();
  if (n.includes("urg") || n.includes("alta") || n.includes("high") || n.includes("immediat")) {
    return "ALTA";
  }
  if (n.includes("bass") || n.includes("low")) {
    return "BASSA";
  }
  return "MEDIA";
}

export function RedmineIntakeModal({
  existingDemandIds,
  onClose,
  onImported,
}: {
  existingDemandIds: Set<string>;
  onClose: () => void;
  onImported: (code: string, redmineId: number) => void;
}) {
  const settings = useQuery({
    queryKey: ["redmine-settings"],
    queryFn: () => api.get<UserRedmineSettings>("/auth/redmine-settings"),
  });
  const offices = useOffices();
  const architects = useArchitects();
  const cis = useApplicationCIs();

  const [issues, setIssues] = useState<RedmineIssue[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [importingId, setImportingId] = useState<number | null>(null);
  const [importedIds, setImportedIds] = useState<Set<number>>(new Set());

  const baseUrl = (settings.data?.base_url || "https://redmine.gbm.lan").replace(/\/+$/, "");
  const saProject = settings.data?.sa_project || "richieste-sa";
  const saTrackerId = settings.data?.sa_tracker_id || "259";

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
      const res = await fetchRedmineIssues({
        project_id: saProject,
        tracker_id: saTrackerId,
        status_id: "open",
        limit: 50,
      });
      setIssues(res.issues);
      setTotalCount(res.total_count);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore durante la lettura da Redmine.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (settings.isLoading) return;
    void loadFromRedmine();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.isLoading]);

  const importMutation = useMutation({
    mutationFn: async (issue: RedmineIssue) => {
      setImportingId(issue.id);
      const rfc = getCustomField(issue, "RFC");
      const ciName = getCustomField(issue, "Nome", "Nome Configuration Item");
      const sdName = getCustomField(issue, "Solution Design");
      const office = getCustomField(issue, "Uffici Referenti Change");
      const domain = getCustomField(issue, "Dominio del CI");
      const tech = getCustomField(issue, "Tecnologia");

      const details = [
        `Ticket Redmine: #${issue.id} (${baseUrl}/issues/${issue.id})`,
        issue.tracker?.name ? `Tracker: ${issue.tracker.name}` : "",
        sdName ? `Solution Design: ${sdName}` : "",
        ciName ? `CI: ${ciName}` : "",
        domain ? `Dominio CI: ${domain}` : "",
        tech ? `Tecnologia: ${tech}` : "",
        office ? `Ufficio Change: ${office}` : "",
        issue.assigned_to?.name ? `Assegnato su Redmine: ${issue.assigned_to.name}` : "",
        issue.description ? `\n${issue.description}` : "",
      ]
        .filter(Boolean)
        .join("\n");

      const demandId = rfc || `RM-${issue.id}`;
      const matchedOffice = office
        ? (offices.data ?? []).find(
            (o) => o.name.trim().toLowerCase() === office.trim().toLowerCase(),
          )
        : undefined;
      const assignedName = (issue.assigned_to?.name || "").trim().toLowerCase();
      const matchedArchitect = assignedName
        ? (architects.data ?? []).find((a) => {
            const full = (a.full_name || "").trim().toLowerCase();
            const user = (a.username || "").trim().toLowerCase();
            return full === assignedName || user === assignedName;
          })
        : undefined;
      const matchedCi = ciName
        ? (cis.data ?? []).find(
            (c) =>
              c.code.trim().toLowerCase() === ciName.trim().toLowerCase() ||
              c.name.trim().toLowerCase() === ciName.trim().toLowerCase(),
          )
        : undefined;

      const created = await api.post<ProjectRow>("/intake", {
        name: issue.subject.slice(0, 250),
        demand_id: demandId.slice(0, 60),
        intake_requester: (issue.author?.name || "Redmine SA").slice(0, 200),
        intake_priority: mapRedminePriority(issue.priority?.name),
        type: "BUSINESS",
        change_office: matchedOffice?.id || null,
        owner: matchedArchitect?.id || null,
        applications: matchedCi ? [matchedCi.id] : [],
        intake_reason: details,
        golive_planned_date: issue.due_date || null,
      });
      return { created, redmineId: issue.id };
    },
    onSuccess: ({ created, redmineId }) => {
      setImportedIds((prev) => new Set(prev).add(redmineId));
      onImported(created.code, redmineId);
    },
    onSettled: () => setImportingId(null),
  });

  const filtered = issues.filter((it) => {
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    const rfc = getCustomField(it, "RFC").toLowerCase();
    const ci = getCustomField(it, "Nome").toLowerCase();
    return (
      String(it.id).includes(q) ||
      it.subject.toLowerCase().includes(q) ||
      rfc.includes(q) ||
      ci.includes(q) ||
      (it.assigned_to?.name || "").toLowerCase().includes(q)
    );
  });

  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title="Importa da Redmine · Richieste SA"
      description={`Progetto "${saProject}" · Tracker ${saTrackerId} (${totalCount} ticket aperti su Redmine)`}
      wide
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtra per #ID, oggetto, RFC, CI o assegnatario…"
            className="w-72"
          />
          <div className="flex items-center gap-2">
            <Link
              to="/impostazioni"
              onClick={onClose}
              className="text-xs text-accent hover:underline"
            >
              Configura tracker
            </Link>
            <Button variant="secondary" disabled={loading} onClick={() => void loadFromRedmine()}>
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

        {importMutation.isError && (
          <div
            role="alert"
            className="rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger"
          >
            {errorMessage(importMutation.error)}
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Lettura ticket da Redmine via
            Bridge…
          </div>
        ) : (
          <div className="max-h-[420px] overflow-auto rounded-lg border border-border">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-sunken text-2xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">Oggetto / Solution Design</th>
                  <th className="px-3 py-2">RFC / CI</th>
                  <th className="px-3 py-2">Stato / Assegnato</th>
                  <th className="px-3 py-2">Scadenza</th>
                  <th className="px-3 py-2 text-right">Azione</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-3 py-8 text-center text-muted-foreground">
                      Nessun ticket aperto trovato.
                    </td>
                  </tr>
                ) : (
                  filtered.map((issue) => {
                    const rfc = getCustomField(issue, "RFC");
                    const ci = getCustomField(issue, "Nome");
                    const sd = getCustomField(issue, "Solution Design");
                    const already =
                      importedIds.has(issue.id) ||
                      existingDemandIds.has(`RM-${issue.id}`) ||
                      (rfc ? existingDemandIds.has(rfc) : false);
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
                        <td className="max-w-xs px-3 py-2">
                          <p className="font-medium text-foreground">{issue.subject}</p>
                          {sd && <p className="text-2xs text-muted-foreground">SD: {sd}</p>}
                        </td>
                        <td className="max-w-[180px] px-3 py-2">
                          {rfc && <p className="font-mono text-2xs text-foreground">{rfc}</p>}
                          {ci && (
                            <p className="truncate text-2xs text-muted-foreground" title={ci}>
                              {ci}
                            </p>
                          )}
                          {!rfc && !ci && <span className="text-muted-foreground">–</span>}
                        </td>
                        <td className="px-3 py-2">
                          <p>{issue.status?.name || "–"}</p>
                          <p className="text-2xs text-muted-foreground">
                            {issue.assigned_to?.name || "Non assegnato"}
                          </p>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 tabular-nums">
                          {issue.due_date ? formatDate(issue.due_date) : "–"}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2 text-right">
                          {already ? (
                            <span className="inline-flex items-center gap-1 font-medium text-ok">
                              <CheckCircle2 className="size-3.5" aria-hidden /> In Intake
                            </span>
                          ) : (
                            <Button
                              variant="primary"
                              disabled={importingId === issue.id}
                              onClick={() => importMutation.mutate(issue)}
                            >
                              {importingId === issue.id ? (
                                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                              ) : (
                                <Download className="size-3.5" aria-hidden />
                              )}
                              Importa
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Modal>
  );
}
