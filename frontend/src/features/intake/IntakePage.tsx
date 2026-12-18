import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Inbox, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { RedmineTicketsPanel } from "./RedmineTicketsPanel";
import { DataTable } from "@/components/DataTable";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { ErrorState, LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import {
  errorMessage,
  useApplicationCIs,
  useArchitects,
  useCatalogVersions,
  useOffices,
  usePersons,
} from "@/features/projects/queries";
import type { ProjectRow, TriageStatus } from "@/features/projects/types";
import { api } from "@/lib/api";
import { formatDate, todayIso } from "@/lib/dates";
import { canDeleteProjects, canSubmitIntake, canTriageIntake } from "@/lib/permissions";

interface IntakeRow extends ProjectRow {
  intake_requester?: string;
  intake_requested_at?: string | null;
  intake_priority?: string;
  triage_status?: TriageStatus;
  version?: number;
}

interface Paginated<T> {
  results?: T[];
}

export function IntakePage() {
  const { session } = useSession();
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") === "progetti" ? "progetti" : "redmine";

  const [triageFilter, setTriageFilter] = useState<string>("");
  const [priorityFilter, setPriorityFilter] = useState<string>("");
  const [search, setSearch] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [triaging, setTriaging] = useState<IntakeRow | null>(null);
  const [deleting, setDeleting] = useState<IntakeRow | null>(null);

  const queryParams = useMemo(() => {
    const p = new URLSearchParams();
    if (triageFilter) p.set("triage_status", triageFilter);
    if (priorityFilter) p.set("priority", priorityFilter);
    if (search.trim()) p.set("q", search.trim());
    const s = p.toString();
    return s ? `/intake?${s}` : "/intake";
  }, [triageFilter, priorityFilter, search]);

  const intakeQuery = useQuery({
    queryKey: ["intake", queryParams],
    queryFn: async () => {
      const res = await api.get<IntakeRow[] | Paginated<IntakeRow>>(queryParams);
      return Array.isArray(res) ? res : (res.results ?? []);
    },
  });

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["intake"] }),
      queryClient.invalidateQueries({ queryKey: ["projects"] }),
    ]);
  };

  const canSubmit = canSubmitIntake(session);
  const canTriage = canTriageIntake(session);
  const canDelete = canDeleteProjects(session);

  const columns = useMemo<ColumnDef<IntakeRow>[]>(
    () => [
      {
        accessorKey: "code",
        header: "Codice",
        cell: ({ row }) => (
          <Link
            to={`/progetti/${row.original.id}`}
            className="font-mono text-xs font-semibold text-accent hover:underline"
          >
            {row.original.code}
          </Link>
        ),
      },
      {
        accessorKey: "name",
        header: "Progetto / Demand",
        cell: ({ row }) => (
          <div>
            <Link to={`/progetti/${row.original.id}`} className="font-medium hover:underline">
              {row.original.name}
            </Link>
            {row.original.demand_id && (
              <p className="font-mono text-xs text-muted-foreground">{row.original.demand_id}</p>
            )}
          </div>
        ),
      },
      {
        accessorKey: "change_office_name",
        header: "Ufficio Change",
        cell: ({ row }) => row.original.change_office_name ?? "–",
      },
      {
        accessorKey: "intake_priority",
        header: "Priorità",
        cell: ({ row }) =>
          row.original.intake_priority ? (
            <StatusBadge status={row.original.intake_priority} />
          ) : (
            "–"
          ),
      },
      {
        accessorKey: "triage_status",
        header: "Triage",
        cell: ({ row }) => <StatusBadge status={row.original.triage_status ?? "DA_VALUTARE"} />,
      },
      {
        accessorKey: "golive_planned_date",
        header: "Go-live atteso",
        cell: ({ row }) => formatDate(row.original.golive_planned_date),
      },
      {
        id: "actions",
        header: "",
        cell: ({ row }) =>
          canTriage || canDelete ? (
            <div className="flex justify-end gap-1.5">
              {canTriage && (
                <Button variant="secondary" onClick={() => setTriaging(row.original)}>
                  Triage
                </Button>
              )}
              {canDelete && (
                <Button
                  variant="secondary"
                  className="px-2"
                  title="Elimina richiesta"
                  aria-label={`Elimina ${row.original.code}`}
                  onClick={() => setDeleting(row.original)}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              )}
            </div>
          ) : null,
      },
    ],
    [canTriage, canDelete],
  );

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Progetti & Governance"
        title="Richieste SA & Intake"
        description="Focal point unico: consultazione live dei ticket Redmine (master su Redmine) e gestione richieste di nuovi progetti Solution (Gate G1)."
        actions={
          activeTab === "progetti" && canSubmit ? (
            <Button variant="primary" onClick={() => setShowNew(true)}>
              <Plus className="size-4" aria-hidden /> Nuova richiesta intake
            </Button>
          ) : undefined
        }
      />

      <div
        role="tablist"
        aria-label="Sezioni Richieste SA e Intake"
        className="-mx-1 flex max-w-full gap-1 overflow-x-auto overflow-y-hidden border-b border-border px-1"
      >
        {[
          { id: "redmine", label: "Ticket Redmine (Richieste SA)" },
          { id: "progetti", label: "Intake Progetti (G1)" },
        ].map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={activeTab === t.id}
            onClick={() =>
              setSearchParams(t.id === "redmine" ? {} : { tab: "progetti" }, { replace: true })
            }
            className={`ease-out-soft -mb-px whitespace-nowrap border-b-2 px-4 py-2 text-sm transition-colors duration-fast ${
              activeTab === t.id
                ? "border-accent font-medium text-accent"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {activeTab === "redmine" ? (
        <RedmineTicketsPanel />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca per codice, nome o demand..."
              aria-label="Cerca richieste intake"
              className="w-64"
            />
            <Select
              value={triageFilter}
              onChange={(e) => setTriageFilter(e.target.value)}
              aria-label="Filtra stato triage"
              className="w-44"
            >
              <option value="">Tutti gli stati triage</option>
              <option value="DA_VALUTARE">Da valutare</option>
              <option value="IN_ATTESA">In attesa</option>
              <option value="RIFIUTATA">Rifiutata</option>
            </Select>
            <Select
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
              aria-label="Filtra priorità"
              className="w-40"
            >
              <option value="">Tutte le priorità</option>
              <option value="ALTA">Alta</option>
              <option value="MEDIA">Media</option>
              <option value="BASSA">Bassa</option>
            </Select>
          </div>

          {intakeQuery.isLoading && <LoadingState rows={6} />}
          {intakeQuery.isError && <ErrorState title="Impossibile caricare la coda intake" />}
          {intakeQuery.data && (
            <DataTable
              data={intakeQuery.data}
              columns={columns}
              emptyLabel="Nessuna richiesta in coda intake."
            />
          )}
        </>
      )}

      {showNew && (
        <NewIntakeModal
          onClose={() => setShowNew(false)}
          onCreated={(code) => {
            setShowNew(false);
            toast({ title: `Richiesta ${code} inserita in coda intake`, tone: "ok" });
            void refresh();
          }}
        />
      )}

      {triaging && (
        <TriageModal
          project={triaging}
          onClose={() => setTriaging(null)}
          onSaved={(decision) => {
            setTriaging(null);
            toast({
              title:
                decision === "ACCETTATA"
                  ? "Intake accettato: progetto promosso in Analisi"
                  : "Esito triage registrato",
              tone: "ok",
            });
            void refresh();
          }}
        />
      )}

      {deleting && (
        <DeleteIntakeModal
          row={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={(code) => {
            setDeleting(null);
            toast({ title: `Richiesta ${code} eliminata`, tone: "ok" });
            void refresh();
          }}
        />
      )}
    </section>
  );
}

function DeleteIntakeModal({
  row,
  onClose,
  onDeleted,
}: {
  row: IntakeRow;
  onClose: () => void;
  onDeleted: (code: string) => void;
}) {
  const [reason, setReason] = useState("Rimozione ticket da coda intake");
  const remove = useMutation({
    mutationFn: () =>
      api.delete(`/projects/${row.id}`, {
        body: { reason: reason.trim() },
        ...(row.version ? { ifMatch: `W/"${row.id}-${row.version}"` } : {}),
      }),
    onSuccess: () => onDeleted(row.code),
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && !remove.isPending && onClose()}
      title={`Elimina richiesta ${row.code}`}
      description={row.name}
    >
      <div className="space-y-4">
        <Field label="Motivo eliminazione (min. 5 caratteri)" required>
          <Input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Motivo della rimozione"
          />
        </Field>
        {remove.isError && (
          <p role="alert" className="text-sm text-danger">
            {errorMessage(remove.error)}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={remove.isPending} onClick={onClose}>
            Annulla
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending || reason.trim().length < 5}
            onClick={() => remove.mutate()}
          >
            Elimina
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function NewIntakeModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (code: string) => void;
}) {
  const offices = useOffices();
  const persons = usePersons();
  const cis = useApplicationCIs();

  const [name, setName] = useState("");
  const [demandId, setDemandId] = useState("");
  const [requester, setRequester] = useState("");
  const [priority, setPriority] = useState("MEDIA");
  const [type, setType] = useState("BUSINESS");
  const [officeId, setOfficeId] = useState("");
  const [pmId, setPmId] = useState("");
  const [selectedCis, setSelectedCis] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [golive, setGolive] = useState("");

  const pms = useMemo(() => (persons.data ?? []).filter((p) => p.kind === "PM"), [persons.data]);

  const mutation = useMutation({
    mutationFn: () =>
      api.post<ProjectRow>("/intake", {
        name: name.trim(),
        demand_id: demandId.trim(),
        intake_requester: requester.trim(),
        intake_priority: priority,
        type,
        change_office: officeId || null,
        pm: pmId || null,
        applications: selectedCis,
        intake_reason: reason.trim(),
        golive_planned_date: golive || null,
      }),
    onSuccess: (created) => onCreated(created.code),
  });

  const toggleCi = (id: string) =>
    setSelectedCis((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title="Nuova richiesta di intake">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Nome progetto" required>
            <Input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Es. Nuovo Portale Clienti"
            />
          </Field>
          <Field label="ID Demand / PPM">
            <Input
              value={demandId}
              onChange={(e) => setDemandId(e.target.value)}
              placeholder="Es. DEM-2026-104"
            />
          </Field>
          <Field label="Richiedente">
            <Input
              value={requester}
              onChange={(e) => setRequester(e.target.value)}
              placeholder="Es. Direzione Canali"
            />
          </Field>
          <Field label="Priorità">
            <Select value={priority} onChange={(e) => setPriority(e.target.value)}>
              <option value="ALTA">Alta</option>
              <option value="MEDIA">Media</option>
              <option value="BASSA">Bassa</option>
            </Select>
          </Field>
          <Field label="Tipologia">
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="BUSINESS">Business</option>
              <option value="ITxIT">IT x IT</option>
            </Select>
          </Field>
          <Field label="Ufficio Change">
            <Select value={officeId} onChange={(e) => setOfficeId(e.target.value)}>
              <option value="">Seleziona ufficio...</option>
              {(offices.data ?? []).map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Project Manager">
            <Select value={pmId} onChange={(e) => setPmId(e.target.value)}>
              <option value="">Seleziona PM...</option>
              {pms.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Go-live atteso">
            <Input type="date" value={golive} onChange={(e) => setGolive(e.target.value)} />
          </Field>
        </div>

        {(cis.data ?? []).length > 0 && (
          <Field label="Applicazioni / CI impattati">
            <div className="flex max-h-28 flex-wrap gap-2 overflow-y-auto rounded-md border border-border p-2">
              {(cis.data ?? []).map((ci) => {
                const active = selectedCis.includes(ci.id);
                return (
                  <button
                    key={ci.id}
                    type="button"
                    onClick={() => toggleCi(ci.id)}
                    className={
                      active
                        ? "rounded-full border border-accent bg-accent-subtle px-2.5 py-1 text-xs font-medium text-accent"
                        : "rounded-full border border-border bg-background px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted"
                    }
                  >
                    {ci.code} · {ci.name}
                  </button>
                );
              })}
            </div>
          </Field>
        )}

        <Field label="Motivazione / Contesto ingaggio">
          <Textarea
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Descrivi obiettivo e perimetro dell'ingaggio richiesto"
          />
        </Field>

        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending || !name.trim()}>
            <Inbox className="size-4" aria-hidden /> Invia richiesta
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function TriageModal({
  project,
  onClose,
  onSaved,
}: {
  project: IntakeRow;
  onClose: () => void;
  onSaved: (decision: string) => void;
}) {
  const architects = useArchitects();
  const catalogs = useCatalogVersions();

  const [decision, setDecision] = useState<"ACCETTATA" | "IN_ATTESA" | "RIFIUTATA">("ACCETTATA");
  const [ownerId, setOwnerId] = useState(project.owner ? String(project.owner) : "");
  const [firstDate, setFirstDate] = useState(todayIso());
  const [catalogId, setCatalogId] = useState("");
  const [notes, setNotes] = useState("");

  const detailQuery = useQuery({
    queryKey: ["project", project.id],
    queryFn: () => api.get<{ version: number }>(`/projects/${project.id}`),
  });

  const mutation = useMutation({
    mutationFn: () =>
      api.post(`/intake/${project.id}/triage`, {
        expected_version: detailQuery.data?.version ?? 1,
        decision,
        owner: decision === "ACCETTATA" && ownerId ? Number(ownerId) : null,
        first_verification_date: decision === "ACCETTATA" ? firstDate : null,
        catalog_version: catalogId || null,
        notes: notes.trim(),
      }),
    onSuccess: () => onSaved(decision),
  });

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title={`Triage G1 · ${project.code}`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <p className="text-sm text-muted-foreground">
          <strong>{project.name}</strong>
          {project.demand_id ? ` · ${project.demand_id}` : ""}
        </p>

        <Field label="Esito triage" required>
          <Select
            value={decision}
            onChange={(e) => setDecision(e.target.value as "ACCETTATA" | "IN_ATTESA" | "RIFIUTATA")}
          >
            <option value="ACCETTATA">Accetta e avvia in Analisi (Gate G1)</option>
            <option value="IN_ATTESA">Metti in attesa</option>
            <option value="RIFIUTATA">Rifiuta richiesta</option>
          </Select>
        </Field>

        {decision === "ACCETTATA" && (
          <>
            <Field label="Solution Architect Owner" required>
              <Select required value={ownerId} onChange={(e) => setOwnerId(e.target.value)}>
                <option value="">Seleziona Solution Architect...</option>
                {(architects.data ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.full_name}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                label="Data prima verifica (R8/R3)"
                required
                description="Obbligatoria: crea la prima sessione pianificata."
              >
                <Input
                  type="date"
                  required
                  min={todayIso()}
                  value={firstDate}
                  onChange={(e) => setFirstDate(e.target.value)}
                />
              </Field>
              <Field label="Catalogo controlli">
                <Select value={catalogId} onChange={(e) => setCatalogId(e.target.value)}>
                  <option value="">Catalogo corrente ({project.catalog_version_code})</option>
                  {(catalogs.data ?? []).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
          </>
        )}

        <Field
          label={decision === "ACCETTATA" ? "Note assegnazione" : "Motivazione (min. 5 caratteri)"}
          required={decision !== "ACCETTATA"}
        >
          <Textarea
            rows={3}
            required={decision !== "ACCETTATA"}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={
              decision === "ACCETTATA"
                ? "Note opzionali di avvio..."
                : "Indica il motivo (almeno 5 caratteri)..."
            }
          />
        </Field>

        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button
            type="submit"
            variant="primary"
            disabled={
              mutation.isPending ||
              detailQuery.isLoading ||
              (decision === "ACCETTATA" && (!ownerId || !firstDate))
            }
          >
            Conferma triage
          </Button>
        </div>
      </form>
    </Modal>
  );
}
