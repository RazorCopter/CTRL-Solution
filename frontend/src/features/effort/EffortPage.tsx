import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Clock, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { DataTable } from "@/components/DataTable";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { useToast } from "@/components/Toast";
import { ErrorState, LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import { errorMessage } from "@/features/projects/queries";
import type { ProjectRow } from "@/features/projects/types";
import { api } from "@/lib/api";
import { formatDate, todayIso } from "@/lib/dates";
import { canLogOwnEffort, canViewTeamEffort } from "@/lib/permissions";
import { useList } from "@/lib/useList";
import { cn } from "@/lib/utils";

interface EffortEntryRow {
  id: string;
  project: string;
  project_code: string;
  project_name: string;
  user: number;
  user_name: string | null;
  work_date: string;
  activity: string;
  activity_label: string;
  hours: string;
  notes: string;
  version: number;
}

interface TeamWorkloadData {
  note: string;
  from: string | null;
  to: string | null;
  members: {
    user_id: number;
    username: string;
    name: string;
    hours_period: string;
    projects_logged: number;
    projects_owned: number;
    projects_assigned: number;
  }[];
}

interface Paginated<T> {
  results?: T[];
}

export function EffortPage() {
  const { session } = useSession();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const canLog = canLogOwnEffort(session);
  const canTeam = canViewTeamEffort(session);

  const [tab, setTab] = useState<"mine" | "team">(canLog ? "mine" : "team");
  const [showNew, setShowNew] = useState(false);

  const entriesQuery = useQuery({
    queryKey: ["effort-entries"],
    enabled: canLog,
    queryFn: async () => {
      const res = await api.get<EffortEntryRow[] | Paginated<EffortEntryRow>>("/effort/entries");
      return Array.isArray(res) ? res : (res.results ?? []);
    },
  });

  const teamQuery = useQuery({
    queryKey: ["effort-team"],
    enabled: canTeam && tab === "team",
    queryFn: () => api.get<TeamWorkloadData>("/effort/team"),
  });

  const deleteMutation = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/effort/entries/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: () => {
      toast({ title: "Registrazione effort eliminata", tone: "ok" });
      void queryClient.invalidateQueries({ queryKey: ["effort-entries"] });
      void queryClient.invalidateQueries({ queryKey: ["effort-team"] });
    },
  });

  const entryColumns = useMemo<ColumnDef<EffortEntryRow>[]>(
    () => [
      {
        accessorKey: "work_date",
        header: "Data",
        cell: ({ row }) => formatDate(row.original.work_date),
      },
      {
        accessorKey: "project_code",
        header: "Progetto",
        cell: ({ row }) => (
          <Link
            to={`/progetti/${row.original.project}`}
            className="font-mono text-xs font-semibold text-accent hover:underline"
          >
            {row.original.project_code} · {row.original.project_name}
          </Link>
        ),
      },
      { accessorKey: "activity_label", header: "Attività" },
      {
        accessorKey: "hours",
        header: "Ore",
        cell: ({ row }) => <span className="font-mono tabular-nums">{row.original.hours} h</span>,
      },
      {
        accessorKey: "notes",
        header: "Note",
        cell: ({ row }) => row.original.notes || "–",
      },
      {
        id: "actions",
        header: "",
        cell: ({ row }) => (
          <div className="flex justify-end">
            <Button
              variant="plain"
              aria-label={`Elimina effort ${row.original.project_code}`}
              onClick={() =>
                deleteMutation.mutate({ id: row.original.id, version: row.original.version })
              }
            >
              <Trash2 className="size-4 text-danger" aria-hidden />
            </Button>
          </div>
        ),
      },
    ],
    [deleteMutation],
  );

  const teamColumns = useMemo<ColumnDef<TeamWorkloadData["members"][number]>[]>(
    () => [
      { accessorKey: "name", header: "Persona" },
      { accessorKey: "projects_assigned", header: "Progetti in presidio" },
      { accessorKey: "projects_owned", header: "Progetti owner" },
      { accessorKey: "projects_logged", header: "Progetti consuntivati" },
      {
        accessorKey: "hours_period",
        header: "Ore nel periodo",
        cell: ({ row }) => (
          <span className="font-mono tabular-nums">{row.original.hours_period} h</span>
        ),
      },
    ],
    [],
  );

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Progetti & Governance"
        title="Effort & Carico"
        description="Consuntivo delle ore erogate per progetto e attività (regola R13)."
        actions={
          canLog ? (
            <Button variant="primary" onClick={() => setShowNew(true)}>
              <Plus className="size-4" aria-hidden /> Registra effort
            </Button>
          ) : undefined
        }
      />

      <div className="flex flex-wrap gap-2">
        {canLog && (
          <button
            type="button"
            onClick={() => setTab("mine")}
            className={cn(
              "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
              tab === "mine"
                ? "border-accent bg-accent-subtle text-accent"
                : "border-border bg-card text-muted-foreground hover:text-foreground",
            )}
          >
            Il mio effort
          </button>
        )}
        {canTeam && (
          <button
            type="button"
            onClick={() => setTab("team")}
            className={cn(
              "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
              tab === "team"
                ? "border-accent bg-accent-subtle text-accent"
                : "border-border bg-card text-muted-foreground hover:text-foreground",
            )}
          >
            Carico Team
          </button>
        )}
      </div>

      {!canLog && !canTeam && (
        <div className="rounded-xl border border-border bg-card p-6 text-sm text-muted-foreground">
          Gli aggregati di effort per progetto e attività sono disponibili nella dashboard{" "}
          <Link to="/" className="text-accent underline">
            Panoramica → Pipeline & Carico
          </Link>{" "}
          e nella scheda di ciascun progetto.
        </div>
      )}

      {tab === "mine" && canLog && (
        <>
          {entriesQuery.isLoading && <LoadingState rows={5} />}
          {entriesQuery.isError && <ErrorState title="Impossibile caricare il consuntivo" />}
          {entriesQuery.data && (
            <DataTable
              data={entriesQuery.data}
              columns={entryColumns}
              emptyLabel="Nessuna registrazione effort."
            />
          )}
        </>
      )}

      {tab === "team" && canTeam && (
        <div className="space-y-4">
          <div
            role="note"
            className="rounded-xl border border-border bg-card px-4 py-3 text-xs text-muted-foreground"
          >
            {teamQuery.data?.note ??
              "Carico e presidio: dati fattuali di effort, non una valutazione delle persone (IL-043)."}
          </div>
          {teamQuery.isLoading && <LoadingState rows={5} />}
          {teamQuery.isError && <ErrorState title="Impossibile caricare il carico del team" />}
          {teamQuery.data && (
            <DataTable
              data={teamQuery.data.members}
              columns={teamColumns}
              emptyLabel="Nessun membro del team."
            />
          )}
        </div>
      )}

      {showNew && (
        <LogEffortModal
          onClose={() => setShowNew(false)}
          onSaved={() => {
            setShowNew(false);
            toast({ title: "Effort registrato", tone: "ok" });
            void queryClient.invalidateQueries({ queryKey: ["effort-entries"] });
            void queryClient.invalidateQueries({ queryKey: ["effort-team"] });
          }}
        />
      )}
    </section>
  );
}

function LogEffortModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const projects = useList<ProjectRow>("projects", "/projects");
  const [projectId, setProjectId] = useState("");
  const [workDate, setWorkDate] = useState(todayIso());
  const [activity, setActivity] = useState("ANALISI");
  const [hours, setHours] = useState("2.00");
  const [notes, setNotes] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      api.post("/effort/entries", {
        project: projectId,
        work_date: workDate,
        activity,
        hours,
        notes: notes.trim(),
      }),
    onSuccess: onSaved,
  });

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title="Registra effort">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Field label="Progetto" required>
          <Select required value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">Seleziona progetto...</option>
            {(projects.data ?? [])
              .filter((p) => p.status !== "CHIUSO")
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.code} · {p.name}
                </option>
              ))}
          </Select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Data" required>
            <Input
              type="date"
              required
              value={workDate}
              onChange={(e) => setWorkDate(e.target.value)}
            />
          </Field>
          <Field label="Attività" required>
            <Select value={activity} onChange={(e) => setActivity(e.target.value)}>
              <option value="ANALISI">Analisi</option>
              <option value="DESIGN">Solution Design</option>
              <option value="REVIEW">Review</option>
              <option value="RIUNIONI">Riunioni</option>
              <option value="CONTROLLI">Controlli</option>
              <option value="SUPPORTO">Supporto</option>
            </Select>
          </Field>
          <Field label="Ore (0,25 – 24)" required>
            <Input
              type="number"
              required
              min="0.25"
              max="24"
              step="0.25"
              value={hours}
              onChange={(e) => setHours(e.target.value)}
            />
          </Field>
        </div>
        <Field label="Note">
          <Textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending || !projectId}>
            <Clock className="size-4" aria-hidden /> Salva effort
          </Button>
        </div>
      </form>
    </Modal>
  );
}
