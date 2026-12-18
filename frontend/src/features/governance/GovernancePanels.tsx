import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, Eye, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { Field } from "@/components/Field";
import { StatusBadge } from "@/components/StatusBadge";
import { Modal } from "@/components/Modal";
import { EmptyState, ErrorState, LoadingState } from "@/components/UiState";
import { api } from "@/lib/api";
import { addDaysIso, formatDate, todayIso } from "@/lib/dates";
import { cn } from "@/lib/utils";
import { errorMessage, usePersons } from "@/features/projects/queries";
import type { ProjectDetail } from "@/features/projects/types";
import { useList } from "@/lib/useList";

import {
  BOARD_LABEL,
  BUCKET_LABEL,
  type BoardItem,
  type Debt,
  type ScheduleData,
  type ScheduleRow,
} from "./types";

function refreshAll(queryClient: ReturnType<typeof useQueryClient>) {
  return Promise.all(
    ["debts", "board", "schedule", "session", "project", "projects"].map((key) =>
      queryClient.invalidateQueries({ queryKey: [key] }),
    ),
  );
}

function DueCell({ due, days }: { due: string | null; days: number | null }) {
  const overdue = days !== null && days < 0;
  return (
    <span className="flex flex-col items-start gap-1">
      <span
        className={cn("whitespace-nowrap tabular-nums", overdue && "font-semibold text-danger")}
      >
        {formatDate(due)}
      </span>
      {days !== null && (
        <span
          className={cn(
            "whitespace-nowrap rounded-full px-1.5 py-0.5 text-2xs font-medium tabular-nums",
            overdue ? "bg-danger-subtle text-danger" : "bg-sunken text-muted-foreground",
          )}
        >
          {overdue ? `${-days} gg di ritardo` : days === 0 ? "oggi" : `tra ${days} gg`}
        </span>
      )}
    </span>
  );
}

function Missing() {
  return <span className="text-muted-foreground">–</span>;
}

function ProjectLink({ id, code, name }: { id: string; code: string; name: string }) {
  return (
    <Link
      to={`/progetti/${id}`}
      className="ease-out-soft rounded font-mono text-accent transition-colors duration-fast hover:underline"
      title={name}
    >
      {code}
    </Link>
  );
}

/** Tabelle larghe: scroll locale raggiungibile da tastiera, mai scroll orizzontale di pagina. */
function TableScroll({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div
      className="overflow-auto rounded-xl border border-border bg-card"
      role="region"
      aria-label={label}
      tabIndex={0}
    >
      {children}
    </div>
  );
}

const headClass =
  "sticky top-0 z-10 border-b border-border bg-sunken text-left text-2xs uppercase tracking-wide text-muted-foreground";
const rowClass = "transition-colors duration-fast ease-out-soft hover:bg-elevated";
const cellClass = "px-3 py-2.5";

// ── Scadenzario ────────────────────────────────────────────────────────────

export function SchedulePanel({ projectId }: { projectId?: string }) {
  const schedule = useQuery({
    queryKey: ["schedule", projectId ?? "all"],
    queryFn: () =>
      api.get<ScheduleData>(`/debts/schedule${projectId ? `?project=${projectId}` : ""}`),
  });
  if (schedule.isLoading) return <LoadingState rows={4} />;
  if (schedule.isError || !schedule.data)
    return <ErrorState title="Impossibile caricare lo scadenzario" />;
  const { rows, buckets } = schedule.data;
  if (rows.length === 0)
    return (
      <EmptyState
        title="Nessun rientro in programma"
        detail="Qui compaiono i debiti tecnici aperti e le date di rientro indicate sugli esiti."
      />
    );
  const order: ScheduleRow["bucket"][] = ["SCADUTI", "ENTRO_30_GIORNI", "OLTRE", "SENZA_SCADENZA"];
  return (
    <div className="space-y-6" data-testid="schedule">
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" aria-label="Riepilogo scadenze">
        {order.map((bucket) => (
          <li
            key={bucket}
            className={cn(
              "rounded-xl border p-4",
              bucket === "SCADUTI" && (buckets[bucket] ?? 0) > 0
                ? "border-danger/40 bg-danger-subtle"
                : "border-border bg-card",
            )}
          >
            <p className="text-2xs font-medium uppercase tracking-wide text-muted-foreground">
              {BUCKET_LABEL[bucket]}
            </p>
            <p
              className={cn(
                "mt-2 text-2xl font-semibold tabular-nums",
                bucket === "SCADUTI" && (buckets[bucket] ?? 0) > 0 && "text-danger",
              )}
            >
              {buckets[bucket] ?? 0}
            </p>
          </li>
        ))}
      </ul>
      {order.map((bucket) => {
        const items = rows.filter((r) => r.bucket === bucket);
        if (items.length === 0) return null;
        return (
          <section key={bucket} aria-label={BUCKET_LABEL[bucket]}>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-widest text-muted-foreground">
              {BUCKET_LABEL[bucket]}
            </h3>
            <TableScroll label={`Scadenze · ${BUCKET_LABEL[bucket]}`}>
              <table className="w-full min-w-[44rem] text-sm">
                <thead className={headClass}>
                  <tr>
                    <th scope="col" className={cn(cellClass, "w-32 font-medium")}>
                      Scadenza
                    </th>
                    <th scope="col" className={cn(cellClass, "font-medium")}>
                      Progetto
                    </th>
                    <th scope="col" className={cn(cellClass, "font-medium")}>
                      Controllo
                    </th>
                    <th scope="col" className={cn(cellClass, "font-medium")}>
                      Tipo
                    </th>
                    <th scope="col" className={cn(cellClass, "font-medium")}>
                      Owner
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border align-top">
                  {items.map((r) => (
                    <tr key={`${r.kind}-${r.id}`} className={rowClass}>
                      <td className={cellClass}>
                        <DueCell due={r.due_date} days={r.days_to_due} />
                      </td>
                      <td className={cellClass}>
                        <ProjectLink id={r.project} code={r.project_code} name={r.project_name} />
                      </td>
                      <td className={cn(cellClass, "font-mono")}>{r.control_code}</td>
                      <td className={cn(cellClass, "break-words")}>
                        {r.kind === "DEBITO"
                          ? `Debito ${r.external_id}`.trim()
                          : "Rientro su esito"}
                      </td>
                      <td className={cn(cellClass, "max-w-[12rem] break-words")}>
                        {r.owner_name ?? <Missing />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          </section>
        );
      })}
    </div>
  );
}

// ── Debiti ─────────────────────────────────────────────────────────────────

function CloseDebtDialog({ debt, onClose }: { debt: Debt; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const close = useMutation({
    mutationFn: () => api.post(`/debts/${debt.id}/close`, { note }),
    onSuccess: async () => {
      await refreshAll(queryClient);
      onClose();
    },
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title={`Chiudi il debito ${debt.external_id || debt.control_code}`}
      description="Il debito risulta rientrato: resta nello storico ma esce dallo scadenzario."
    >
      <Field label="Nota di chiusura" description="Facoltativa.">
        <Textarea
          rows={3}
          className="w-full"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      {close.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(close.error)}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onClose}>
          Annulla
        </Button>
        <Button
          type="button"
          variant="primary"
          disabled={close.isPending}
          onClick={() => close.mutate()}
        >
          {close.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Chiudi debito
        </Button>
      </div>
    </Modal>
  );
}

/** Campi comuni a creazione e modifica: owner, scadenza, id esterno, descrizione. */
function DebtFields({
  owner,
  onOwner,
  dueDate,
  onDueDate,
  externalId,
  onExternalId,
  description,
  onDescription,
}: {
  owner: string;
  onOwner: (v: string) => void;
  dueDate: string;
  onDueDate: (v: string) => void;
  externalId: string;
  onExternalId: (v: string) => void;
  description: string;
  onDescription: (v: string) => void;
}) {
  const persons = usePersons();
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Owner del debito" required>
          <Select className="w-full" value={owner} onChange={(e) => onOwner(e.target.value)}>
            <option value="">Seleziona…</option>
            {(persons.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.full_name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Scadenza del rientro" required>
          <Input
            type="date"
            className="w-full"
            min={todayIso()}
            value={dueDate}
            onChange={(e) => onDueDate(e.target.value)}
          />
        </Field>
      </div>
      <Field label="Debito # (facoltativo)" description="Il riferimento nel registro ticket.">
        <Input
          className="w-full"
          value={externalId}
          onChange={(e) => onExternalId(e.target.value)}
          placeholder="#306234"
        />
      </Field>
      <Field label="Descrizione" description="Facoltativa.">
        <Textarea
          rows={2}
          className="w-full"
          value={description}
          onChange={(e) => onDescription(e.target.value)}
        />
      </Field>
    </div>
  );
}

/** Censimento diretto dalla scheda progetto: un controllo applicabile, senza passare da un
 * esito non conforme. Esclude i controlli che hanno già un debito aperto — crearne un altro
 * aggiornerebbe silenziosamente quello esistente (`governance.create_debt` riusa il debito
 * aperto dello stesso controllo), confondendo chi pensa di averne creato uno nuovo. */
function NewDebtDialog({
  project,
  openControls,
  onClose,
}: {
  project: ProjectDetail;
  openControls: Set<string>;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const available = project.controls.filter((c) => c.applicable && !openControls.has(c.code));
  const [control, setControl] = useState("");
  const [owner, setOwner] = useState("");
  const [dueDate, setDueDate] = useState(addDaysIso(todayIso(), 60));
  const [externalId, setExternalId] = useState("");
  const [description, setDescription] = useState("");
  const create = useMutation({
    mutationFn: () =>
      api.post("/debts", {
        project: project.id,
        control,
        owner,
        due_date: dueDate,
        external_id: externalId,
        description,
      }),
    onSuccess: async () => {
      await refreshAll(queryClient);
      onClose();
    },
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && !create.isPending && onClose()}
      title="Nuovo debito tecnico"
      description="Registra un debito per un controllo applicabile di questo progetto."
    >
      <div className="space-y-4">
        <Field
          label="Controllo"
          required
          description={
            available.length === 0
              ? "Tutti i controlli applicabili hanno già un debito aperto."
              : undefined
          }
        >
          <Select className="w-full" value={control} onChange={(e) => setControl(e.target.value)}>
            <option value="">Seleziona…</option>
            {available.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code} — {c.title}
              </option>
            ))}
          </Select>
        </Field>
        <DebtFields
          owner={owner}
          onOwner={setOwner}
          dueDate={dueDate}
          onDueDate={setDueDate}
          externalId={externalId}
          onExternalId={setExternalId}
          description={description}
          onDescription={setDescription}
        />
      </div>
      {create.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(create.error)}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="secondary" disabled={create.isPending} onClick={onClose}>
          Annulla
        </Button>
        <Button
          type="button"
          variant="primary"
          disabled={create.isPending || !control || !owner || !dueDate}
          onClick={() => create.mutate()}
        >
          {create.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Registra
          debito
        </Button>
      </div>
    </Modal>
  );
}

function DebtDetailDialog({ debt, onClose }: { debt: Debt; onClose: () => void }) {
  const redmineMatch = debt.external_id.trim().match(/^#?(\d+)$/);
  const redmineUrl = redmineMatch ? `https://redmine.gbm.lan/issues/${redmineMatch[1]}` : null;
  const label = debt.external_id || debt.control_code || debt.origin_label || "Debito tecnico";

  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title={`Dettaglio debito ${label}`}
      description={`${debt.project_code} · ${debt.project_name}`}
      wide
    >
      <div className="space-y-4 text-sm">
        <div className="grid gap-3 rounded-lg border border-border bg-sunken p-4 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">Stato</p>
            <div className="mt-1">
              <StatusBadge status={debt.status} />
            </div>
          </div>
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">
              {debt.status === "APERTO" ? "Scadenza rientro" : "Chiuso il"}
            </p>
            <div className="mt-1">
              {debt.status === "APERTO" ? (
                <DueCell due={debt.due_date} days={debt.days_to_due} />
              ) : (
                <span className="tabular-nums">{formatDate(debt.closed_at?.slice(0, 10))}</span>
              )}
            </div>
          </div>
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">Owner</p>
            <p className="mt-1 font-medium text-foreground">{debt.owner_name || "–"}</p>
          </div>
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">Origine</p>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              {debt.origin_kind && <StatusBadge status={debt.origin_kind} />}
              {debt.control_code && <span className="font-mono text-xs">{debt.control_code}</span>}
            </div>
          </div>
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">Categoria</p>
            <p className="mt-1 text-foreground">{debt.category || "–"}</p>
          </div>
          <div>
            <p className="text-2xs uppercase tracking-wide text-muted-foreground">Severità</p>
            <div className="mt-1">
              {debt.severity ? <StatusBadge status={debt.severity} /> : <span>–</span>}
            </div>
          </div>
        </div>

        <div className="space-y-1">
          <p className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Descrizione
          </p>
          <p className="whitespace-pre-wrap rounded-lg border border-border bg-card p-3 text-foreground">
            {debt.description || "Nessuna descrizione inserita."}
          </p>
        </div>

        <div className="space-y-1">
          <p className="text-2xs font-semibold uppercase tracking-wide text-muted-foreground">
            Piano di rientro / Remediation
          </p>
          <p className="whitespace-pre-wrap rounded-lg border border-border bg-card p-3 text-foreground">
            {debt.remediation_plan || "Nessun piano di rientro specificato."}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          {redmineUrl ? (
            <a
              href={redmineUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"
            >
              Apri ticket su Redmine ({debt.external_id}){" "}
              <ExternalLink className="size-3.5" aria-hidden />
            </a>
          ) : (
            <span />
          )}
          <Button type="button" variant="secondary" onClick={onClose}>
            Chiudi
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function EditDebtDialog({ debt, onClose }: { debt: Debt; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [owner, setOwner] = useState(debt.owner ?? "");
  const [dueDate, setDueDate] = useState(debt.due_date ?? todayIso());
  const [externalId, setExternalId] = useState(debt.external_id);
  const [description, setDescription] = useState(debt.description);
  const [category, setCategory] = useState(debt.category ?? "");
  const [severity, setSeverity] = useState(debt.severity ?? "MEDIA");
  const [remediationPlan, setRemediationPlan] = useState(debt.remediation_plan ?? "");
  const update = useMutation({
    mutationFn: () =>
      api.patch(`/debts/${debt.id}`, {
        owner,
        due_date: dueDate,
        external_id: externalId,
        description,
        category,
        severity,
        remediation_plan: remediationPlan,
        expected_version: debt.version,
      }),
    onSuccess: async () => {
      await refreshAll(queryClient);
      onClose();
    },
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && !update.isPending && onClose()}
      title={`Modifica il debito ${debt.external_id || debt.control_code || debt.origin_label || ""}`}
      description={
        debt.control_code
          ? `Controllo ${debt.control_code}: owner, scadenza e riferimenti.`
          : "Owner, scadenza, categoria, severità e piano di rientro."
      }
    >
      <div className="space-y-4">
        <DebtFields
          owner={owner}
          onOwner={setOwner}
          dueDate={dueDate}
          onDueDate={setDueDate}
          externalId={externalId}
          onExternalId={setExternalId}
          description={description}
          onDescription={setDescription}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Categoria">
            <Select
              className="w-full"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">Non specificata</option>
              <option value="ARCHITETTURALE">Architetturale</option>
              <option value="SICUREZZA">Sicurezza</option>
              <option value="DATI">Dati</option>
              <option value="INTEGRAZIONE">Integrazione</option>
              <option value="DOCUMENTALE">Documentale</option>
              <option value="OPERATIVO">Operativo</option>
            </Select>
          </Field>
          <Field label="Severità">
            <Select
              className="w-full"
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
            >
              <option value="CRITICA">Critica</option>
              <option value="ALTA">Alta</option>
              <option value="MEDIA">Media</option>
              <option value="BASSA">Bassa</option>
            </Select>
          </Field>
        </div>
        <Field label="Piano di rientro / Remediation">
          <Textarea
            rows={2}
            className="w-full"
            value={remediationPlan}
            onChange={(e) => setRemediationPlan(e.target.value)}
          />
        </Field>
      </div>
      {update.isError && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {errorMessage(update.error)}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-3">
        <Button type="button" variant="secondary" disabled={update.isPending} onClick={onClose}>
          Annulla
        </Button>
        <Button
          type="button"
          variant="primary"
          disabled={update.isPending || !owner || !dueDate}
          onClick={() => update.mutate()}
        >
          {update.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Salva
        </Button>
      </div>
    </Modal>
  );
}

function DeleteDebtDialog({ debt, onClose }: { debt: Debt; onClose: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () =>
      api.delete(`/debts/${debt.id}`, { ifMatch: `W/"${debt.id}-${debt.version}"` }),
    onSuccess: async () => {
      await refreshAll(queryClient);
      onClose();
    },
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && !remove.isPending && onClose()}
      title={`Elimina il debito ${debt.external_id || debt.control_code}`}
      description={`Controllo ${debt.control_code} — questa azione non è reversibile: il debito viene rimosso definitivamente, non resta nello storico.`}
    >
      {remove.isError && (
        <p role="alert" className="mb-3 text-sm text-danger">
          {errorMessage(remove.error)}
        </p>
      )}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" disabled={remove.isPending} onClick={onClose}>
          Annulla
        </Button>
        <Button
          type="button"
          variant="danger"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
        >
          {remove.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Elimina
          definitivamente
        </Button>
      </div>
    </Modal>
  );
}

export function DebtsPanel({
  projectId,
  canManage,
  project,
}: {
  projectId?: string;
  canManage: boolean;
  /** Presente solo nella scheda progetto: abilita censimento/modifica/eliminazione diretti. */
  project?: ProjectDetail;
}) {
  const [status, setStatus] = useState("APERTO");
  const [originKind, setOriginKind] = useState("");
  const [closing, setClosing] = useState<Debt | null>(null);
  const [viewing, setViewing] = useState<Debt | null>(null);
  const [editing, setEditing] = useState<Debt | null>(null);
  const [deleting, setDeleting] = useState<Debt | null>(null);
  const [creating, setCreating] = useState(false);
  const debts = useList<Debt>(
    "debts",
    `/debts?${projectId ? `project=${projectId}&` : ""}status=${status}${originKind ? `&origin_kind=${originKind}` : ""}`,
  );
  const openDebts = useList<Debt>(
    "debts",
    `/debts?${projectId ? `project=${projectId}&` : ""}status=APERTO`,
    Boolean(project && canManage),
  );
  const canCensus = Boolean(project && canManage && project.status !== "CHIUSO");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          Stato
          <Select
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            aria-label="Stato dei debiti"
          >
            <option value="APERTO">Aperti</option>
            <option value="CHIUSO">Chiusi</option>
          </Select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          Origine
          <Select
            value={originKind}
            onChange={(e) => setOriginKind(e.target.value)}
            aria-label="Origine dei debiti"
          >
            <option value="">Tutte</option>
            <option value="CONTROL">Controllo</option>
            <option value="ADR">ADR</option>
            <option value="DEROGATION">Deroga</option>
            <option value="MANUAL">Manuale</option>
          </Select>
        </label>
        <span className="text-sm tabular-nums text-muted-foreground">
          {debts.data?.length ?? 0} debiti
        </span>
        {canCensus && (
          <Button
            type="button"
            variant="primary"
            className="ml-auto"
            onClick={() => setCreating(true)}
          >
            <Plus className="size-4" aria-hidden /> Nuovo debito
          </Button>
        )}
      </div>
      {debts.isLoading && <LoadingState rows={3} />}
      {debts.isError && <ErrorState title="Impossibile caricare i debiti" />}
      {debts.data && debts.data.length === 0 && <EmptyState title="Nessun debito tecnico" />}
      {debts.data && debts.data.length > 0 && (
        <TableScroll label="Debiti tecnici">
          <table className="w-full min-w-[52rem] text-sm" data-testid="debts-table">
            <thead className={headClass}>
              <tr>
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Debito
                </th>
                {!projectId && (
                  <th scope="col" className={cn(cellClass, "font-medium")}>
                    Progetto
                  </th>
                )}
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Controllo
                </th>
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Owner
                </th>
                <th scope="col" className={cn(cellClass, "w-32 font-medium")}>
                  Scadenza
                </th>
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Stato
                </th>
                <th scope="col" className={cellClass}>
                  <span className="sr-only">Azioni</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border align-top">
              {debts.data.map((d) => (
                <tr
                  key={d.id}
                  data-testid={`debt-${d.external_id || d.origin_label || d.control_code || d.id}`}
                  className={rowClass}
                >
                  <td className={cn(cellClass, "max-w-[20rem]")}>
                    <button
                      type="button"
                      onClick={() => setViewing(d)}
                      className="text-left hover:underline"
                    >
                      <span className="font-mono font-medium text-accent">
                        {d.external_id || <Missing />}
                      </span>
                      {d.description && (
                        <span
                          className="mt-0.5 block max-w-[18rem] truncate text-xs text-muted-foreground"
                          title={d.description}
                        >
                          {d.description}
                        </span>
                      )}
                    </button>
                  </td>
                  {!projectId && (
                    <td className={cellClass}>
                      <ProjectLink id={d.project} code={d.project_code} name={d.project_name} />
                    </td>
                  )}
                  <td className={cn(cellClass, "font-mono")}>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {d.origin_kind && <StatusBadge status={d.origin_kind} />}
                      {d.control_code ? (
                        <span>{d.control_code}</span>
                      ) : d.category ? (
                        <span className="font-sans text-xs text-muted-foreground">
                          {d.category}
                        </span>
                      ) : null}
                    </div>
                  </td>
                  <td className={cn(cellClass, "max-w-[12rem] break-words")}>
                    {d.owner_name ?? <Missing />}
                  </td>
                  <td className={cellClass}>
                    {d.status === "APERTO" ? (
                      <DueCell due={d.due_date} days={d.days_to_due} />
                    ) : (
                      <span className="whitespace-nowrap tabular-nums">
                        {formatDate(d.closed_at?.slice(0, 10))}
                      </span>
                    )}
                  </td>
                  <td className={cellClass}>
                    <StatusBadge status={d.status} />
                  </td>
                  <td className={cn(cellClass, "text-right")}>
                    <div className="flex justify-end gap-1.5">
                      <Button
                        type="button"
                        variant="secondary"
                        className="px-2"
                        onClick={() => setViewing(d)}
                        aria-label={`Dettaglio del debito ${d.external_id || d.control_code || d.id}`}
                        title="Dettaglio"
                      >
                        <Eye className="size-4" aria-hidden />
                      </Button>
                      {canManage && d.status === "APERTO" && (
                        <>
                          {canCensus && (
                            <>
                              <Button
                                type="button"
                                variant="secondary"
                                className="px-2"
                                onClick={() => setEditing(d)}
                                aria-label={`Modifica il debito ${d.external_id || d.control_code}`}
                                title="Modifica"
                              >
                                <Pencil className="size-4" aria-hidden />
                              </Button>
                              <Button
                                type="button"
                                variant="secondary"
                                className="px-2"
                                onClick={() => setDeleting(d)}
                                aria-label={`Elimina il debito ${d.external_id || d.control_code}`}
                                title="Elimina"
                              >
                                <Trash2 className="size-4" aria-hidden />
                              </Button>
                            </>
                          )}
                          <Button
                            type="button"
                            variant="secondary"
                            onClick={() => setClosing(d)}
                            aria-label={`Chiudi il debito ${d.external_id || d.control_code}`}
                          >
                            <CheckCircle2 className="size-4" aria-hidden /> Chiudi
                          </Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}
      {viewing && <DebtDetailDialog debt={viewing} onClose={() => setViewing(null)} />}
      {closing && <CloseDebtDialog debt={closing} onClose={() => setClosing(null)} />}
      {editing && <EditDebtDialog debt={editing} onClose={() => setEditing(null)} />}
      {deleting && <DeleteDebtDialog debt={deleting} onClose={() => setDeleting(null)} />}
      {creating && project && (
        <NewDebtDialog
          project={project}
          openControls={
            new Set(
              (openDebts.data ?? [])
                .map((d) => d.control_code)
                .filter((c): c is string => Boolean(c)),
            )
          }
          onClose={() => setCreating(false)}
        />
      )}
    </div>
  );
}

// ── Board ──────────────────────────────────────────────────────────────────

function DecideDialog({ item, onClose }: { item: BoardItem; onClose: () => void }) {
  const queryClient = useQueryClient();
  const modifying = item.status !== "IN_ATTESA";
  const [status, setStatus] = useState<"APPROVATA_DEROGA" | "RESPINTA">(
    item.status === "RESPINTA" ? "RESPINTA" : "APPROVATA_DEROGA",
  );
  const [date, setDate] = useState(item.decision_date ?? todayIso());
  const [reference, setReference] = useState(item.reference);
  const [notes, setNotes] = useState(item.notes);
  const [reason, setReason] = useState("");
  const [touched, setTouched] = useState(false);
  const reasonError =
    modifying && reason.trim().length < 5
      ? "Indica il motivo della modifica (almeno 5 caratteri)."
      : undefined;
  const refError =
    status === "APPROVATA_DEROGA" && !reference.trim()
      ? "Indica il riferimento (verbale/delibera)."
      : undefined;
  const decide = useMutation({
    mutationFn: () =>
      api.patch(`/board/${item.id}`, {
        status,
        decision_date: date,
        reference,
        notes,
        reason,
        expected_version: item.version,
      }),
    onSuccess: async () => {
      await refreshAll(queryClient);
      onClose();
    },
  });
  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title={`${modifying ? "Modifica decisione" : "Decisione"} Board · ${item.project_code} ${item.control_code}`}
      description={
        modifying
          ? "Solo il Lead può modificare una decisione già presa: serve un motivo e la variazione resta in audit con i valori precedenti."
          : "La decisione del Board la registra il Lead."
      }
    >
      <form
        className="space-y-4"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setTouched(true);
          if (!refError && !reasonError) decide.mutate();
        }}
      >
        <Field label="Esito">
          <Select
            className="w-full"
            value={status}
            onChange={(e) => setStatus(e.target.value as typeof status)}
          >
            <option value="APPROVATA_DEROGA">Deroga approvata</option>
            <option value="RESPINTA">Respinta</option>
          </Select>
        </Field>
        <Field label="Data della decisione" required>
          <Input
            type="date"
            className="w-full"
            max={todayIso()}
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </Field>
        <Field
          label="Riferimento (verbale/delibera)"
          required={status === "APPROVATA_DEROGA"}
          error={touched ? refError : undefined}
        >
          <Input
            className="w-full"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
          />
        </Field>
        <Field label="Note">
          <Textarea
            rows={3}
            className="w-full"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
        </Field>
        {modifying && (
          <Field label="Motivo della modifica" required error={touched ? reasonError : undefined}>
            <Textarea
              rows={2}
              className="w-full"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </Field>
        )}
        {decide.isError && (
          <p role="alert" className="text-sm text-danger">
            {errorMessage(decide.error)}
          </p>
        )}
        <div className="flex justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={decide.isPending}>
            {decide.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Registra
            decisione
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function BoardPanel({ projectId, canDecide }: { projectId?: string; canDecide: boolean }) {
  const [deciding, setDeciding] = useState<BoardItem | null>(null);
  const items = useList<BoardItem>("board", `/board${projectId ? `?project=${projectId}` : ""}`);
  return (
    <div className="space-y-4">
      {items.isLoading && <LoadingState rows={3} />}
      {items.isError && <ErrorState title="Impossibile caricare le decisioni Board" />}
      {items.data && items.data.length === 0 && (
        <EmptyState
          title="Nessuna escalation al Board"
          detail="Si apre dalla sessione, sul controllo BLOCCANTE non conforme; la decisione la registra il Lead."
        />
      )}
      {items.data && items.data.length > 0 && (
        <TableScroll label="Decisioni Board">
          <table className="w-full min-w-[48rem] text-sm" data-testid="board-table">
            <thead className={headClass}>
              <tr>
                {!projectId && (
                  <th scope="col" className={cn(cellClass, "font-medium")}>
                    Progetto
                  </th>
                )}
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Controllo
                </th>
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Stato
                </th>
                <th scope="col" className={cn(cellClass, "w-36 font-medium")}>
                  Decisione
                </th>
                <th scope="col" className={cn(cellClass, "font-medium")}>
                  Riferimento
                </th>
                <th scope="col" className={cellClass}>
                  <span className="sr-only">Azioni</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border align-top">
              {items.data.map((b) => (
                <tr key={b.id} data-testid={`board-${b.control_code}`} className={rowClass}>
                  {!projectId && (
                    <td className={cellClass}>
                      <ProjectLink id={b.project} code={b.project_code} name={b.project_name} />
                    </td>
                  )}
                  <td className={cn(cellClass, "font-mono")}>{b.control_code}</td>
                  <td className={cellClass}>
                    <StatusBadge status={b.status} />
                    <span className="sr-only">{BOARD_LABEL[b.status]}</span>
                  </td>
                  <td className={cellClass}>
                    <span className="whitespace-nowrap tabular-nums">
                      {formatDate(b.decision_date)}
                    </span>
                    {b.decided_by_name && (
                      <span className="mt-0.5 block break-words text-xs text-muted-foreground">
                        {b.decided_by_name}
                      </span>
                    )}
                  </td>
                  <td className={cn(cellClass, "max-w-[16rem] break-words")}>
                    {b.reference || <Missing />}
                  </td>
                  <td className={cn(cellClass, "text-right")}>
                    {canDecide && (
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => setDeciding(b)}
                        aria-label={`${b.status === "IN_ATTESA" ? "Registra" : "Modifica"} la decisione per ${b.control_code}`}
                      >
                        {b.status === "IN_ATTESA" ? "Registra decisione" : "Modifica decisione"}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}
      {deciding && <DecideDialog item={deciding} onClose={() => setDeciding(null)} />}
    </div>
  );
}
