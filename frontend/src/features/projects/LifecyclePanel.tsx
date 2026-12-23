import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Circle,
  Plus,
  RotateCcw,
  Trash2,
  XCircle,
} from "lucide-react";
import { useState } from "react";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";
import { cn } from "@/lib/utils";

import {
  errorMessage,
  usePersons,
  useProjectLifecycle,
  useProjectStakeholders,
  useRefreshProject,
} from "./queries";
import type { LifecyclePhase, ProjectDetail } from "./types";
import { SectionCard } from "./ui";

const LIFECYCLE_PHASES: { key: LifecyclePhase; label: string }[] = [
  { key: "INTAKE", label: "Intake" },
  { key: "ANALISI", label: "Analisi" },
  { key: "SOLUTION_DESIGN", label: "Solution Design" },
  { key: "REALIZZAZIONE", label: "Realizzazione" },
  { key: "TEST", label: "Test" },
  { key: "GO_LIVE", label: "Go-live" },
  { key: "CHIUSURA", label: "Chiusura" },
];

const STAKEHOLDER_ROLES = [
  { value: "SPONSOR", label: "Sponsor" },
  { value: "PM", label: "Project Manager" },
  { value: "EA", label: "Enterprise Architect" },
  { value: "TA", label: "Technical Architect" },
  { value: "SECURITY", label: "Security" },
  { value: "BUSINESS", label: "Business" },
  { value: "FORNITORE", label: "Fornitore" },
  { value: "ALTRO", label: "Altro" },
] as const;

export function ProjectLifecycleBar({ project }: { project: ProjectDetail }) {
  const lifecycle = useProjectLifecycle(project.id);
  const { toast } = useToast();
  const refresh = useRefreshProject();

  const [showAdvance, setShowAdvance] = useState(false);
  const [showRevert, setShowRevert] = useState(false);

  const currentPhase = lifecycle.data?.lifecycle_phase ?? project.lifecycle_phase ?? "INTAKE";
  const currentIdx = LIFECYCLE_PHASES.findIndex((p) => p.key === currentPhase);
  const nextGate = lifecycle.data?.next_gate;
  const canAdvance = Boolean(lifecycle.data?.can_advance);
  const canOverride = Boolean(lifecycle.data?.can_override_gates);

  const canMove =
    canAdvance &&
    project.status !== "CHIUSO" &&
    project.status !== "SOSPESO" &&
    currentPhase !== "CHIUSURA";
  const canRevert =
    canAdvance && project.status !== "CHIUSO" && project.status !== "SOSPESO" && currentIdx > 1; // Non si retrocede a INTAKE da progetto attivo (R11)

  return (
    <div className="rounded-2xl border border-border bg-card p-4 shadow-subtle">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <ol
          aria-label="Fasi del ciclo di vita"
          className="flex flex-1 flex-wrap items-center gap-2"
        >
          {LIFECYCLE_PHASES.map((phase, idx) => {
            const done = idx < currentIdx;
            const active = idx === currentIdx;
            return (
              <li
                key={phase.key}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium",
                  done && "border-ok/30 bg-ok-subtle text-ok",
                  active && "border-accent bg-accent-subtle text-accent",
                  !done && !active && "border-border bg-background text-muted-foreground",
                )}
              >
                {done ? (
                  <Check className="size-3.5" aria-hidden />
                ) : active ? (
                  <Circle className="size-3 fill-current" aria-hidden />
                ) : (
                  <span className="size-2 rounded-full bg-muted-foreground/40" aria-hidden />
                )}
                <span>{phase.label}</span>
              </li>
            );
          })}
        </ol>
        <div className="flex flex-wrap items-center gap-2">
          {canRevert && (
            <Button onClick={() => setShowRevert(true)}>
              <RotateCcw className="size-4" aria-hidden /> Retrocedi fase
            </Button>
          )}
          {canMove &&
            nextGate &&
            currentPhase !== "INTAKE" &&
            nextGate.gate_code !== "G6_CHIUSURA" && (
              <Button variant="primary" onClick={() => setShowAdvance(true)}>
                Avanza a {LIFECYCLE_PHASES[currentIdx + 1]?.label}{" "}
                <ArrowRight className="size-4" aria-hidden />
              </Button>
            )}
        </div>
      </div>

      {showAdvance && nextGate && lifecycle.data && (
        <AdvanceGateModal
          project={project}
          version={lifecycle.data.version}
          gate={nextGate}
          canOverride={canOverride}
          onClose={() => setShowAdvance(false)}
          onSuccess={() => {
            setShowAdvance(false);
            toast({ title: "Fase avanzata con successo", tone: "ok" });
            void refresh();
          }}
        />
      )}

      {showRevert && lifecycle.data && (
        <RevertPhaseModal
          project={project}
          version={lifecycle.data.version}
          currentIdx={currentIdx}
          onClose={() => setShowRevert(false)}
          onSuccess={() => {
            setShowRevert(false);
            toast({ title: "Fase aggiornata", tone: "ok" });
            void refresh();
          }}
        />
      )}
    </div>
  );
}

function AdvanceGateModal({
  project,
  version,
  gate,
  canOverride,
  onClose,
  onSuccess,
}: {
  project: ProjectDetail;
  version: number;
  gate: NonNullable<ReturnType<typeof useProjectLifecycle>["data"]>["next_gate"];
  canOverride: boolean;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const [override, setOverride] = useState(false);
  const [notes, setNotes] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/phase/advance`, {
        expected_version: version,
        override: !gate!.can_pass && override,
        notes: notes.trim(),
      }),
    onSuccess,
  });

  if (!gate) return null;

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title={`Stage Gate · ${gate.gate_code}`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <ul className="space-y-2">
          {gate.items.map((item) => (
            <li
              key={item.key}
              className="flex items-start gap-2.5 rounded-lg border border-border bg-background p-2.5 text-sm"
            >
              {item.ok ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" aria-hidden />
              ) : item.blocking === false ? (
                <AlertTriangle
                  className="mt-0.5 size-4 shrink-0 text-warn"
                  aria-label="Avviso non bloccante"
                />
              ) : (
                <XCircle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
              )}
              <div>
                <p className="font-medium">
                  {item.label}
                  {!item.ok && item.blocking === false && (
                    <span className="ml-2 text-xs font-normal text-warn">
                      Avviso (non bloccante)
                    </span>
                  )}
                </p>
                {item.detail && <p className="text-xs text-muted-foreground">{item.detail}</p>}
              </div>
            </li>
          ))}
        </ul>

        {!gate.can_pass && (
          <div className="rounded-lg border border-warn/40 bg-warn-subtle p-3 text-sm">
            <p className="flex items-center gap-2 font-medium text-warn">
              <AlertTriangle className="size-4 shrink-0" aria-hidden /> Gate non ancora soddisfatto
            </p>
            {canOverride && gate.overridable ? (
              <label className="mt-2 flex items-center gap-2 text-xs text-foreground">
                <Input
                  type="checkbox"
                  checked={override}
                  onChange={(e) => setOverride(e.target.checked)}
                />
                Approva con riserva (Lead Solution, motivo obbligatorio ≥ 5 caratteri)
              </label>
            ) : (
              <p className="mt-1 text-xs text-muted-foreground">
                Completa i prerequisiti sopra o richiedi l&apos;approvazione con riserva al Lead
                Solution.
              </p>
            )}
          </div>
        )}

        <Field
          label={
            !gate.can_pass && override
              ? "Motivazione override (obbligatoria, min. 5 caratteri)"
              : "Note passaggio fase"
          }
          required={!gate.can_pass && override}
        >
          <Textarea
            rows={2}
            required={!gate.can_pass && override}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Note opzionali o motivazione della riserva..."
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
            disabled={mutation.isPending || (!gate.can_pass && !override)}
          >
            Conferma avanzamento
          </Button>
        </div>
      </form>
    </Modal>
  );
}

function RevertPhaseModal({
  project,
  version,
  currentIdx,
  onClose,
  onSuccess,
}: {
  project: ProjectDetail;
  version: number;
  currentIdx: number;
  onClose: () => void;
  onSuccess: () => void;
}) {
  const candidates = LIFECYCLE_PHASES.slice(1, currentIdx);
  const [targetPhase, setTargetPhase] = useState<string>(
    candidates[candidates.length - 1]?.key ?? "ANALISI",
  );
  const [reason, setReason] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/phase/revert`, {
        expected_version: version,
        target_phase: targetPhase,
        reason: reason.trim(),
      }),
    onSuccess,
  });

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title="Retrocedi fase progetto (R11)">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Field label="Fase di destinazione" required>
          <Select value={targetPhase} onChange={(e) => setTargetPhase(e.target.value)}>
            {candidates.map((c) => (
              <option key={c.key} value={c.key}>
                {c.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Motivazione (obbligatoria, min. 5 caratteri)" required>
          <Textarea
            rows={3}
            required
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Indica il motivo del ritorno alla fase precedente..."
          />
        </Field>
        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending}>
            Conferma ritorno
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function StakeholdersAndCisSection({ project }: { project: ProjectDetail }) {
  const stakeholders = useProjectStakeholders(project.id);
  const persons = usePersons();
  const refresh = useRefreshProject();
  const { toast } = useToast();

  const [adding, setAdding] = useState(false);
  const [personId, setPersonId] = useState("");
  const [role, setRole] = useState<string>("SECURITY");
  const [notes, setNotes] = useState("");

  const addMutation = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/stakeholders`, {
        person: personId,
        role,
        notes: notes.trim(),
      }),
    onSuccess: async () => {
      setAdding(false);
      setPersonId("");
      setNotes("");
      toast({ title: "Stakeholder aggiunto", tone: "ok" });
      await refresh();
    },
  });

  const removeMutation = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/stakeholders/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: async () => {
      toast({ title: "Stakeholder rimosso", tone: "ok" });
      await refresh();
    },
  });

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <SectionCard
        title="Stakeholder di progetto"
        action={
          project.can_edit && project.status !== "CHIUSO" ? (
            <Button onClick={() => setAdding((v) => !v)}>
              <Plus className="size-4" aria-hidden /> Aggiungi
            </Button>
          ) : undefined
        }
      >
        {adding && (
          <form
            className="mb-4 space-y-3 rounded-lg border border-border bg-background p-3"
            onSubmit={(e) => {
              e.preventDefault();
              addMutation.mutate();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Persona" required>
                <Select required value={personId} onChange={(e) => setPersonId(e.target.value)}>
                  <option value="">Seleziona persona...</option>
                  {(persons.data ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.full_name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Ruolo" required>
                <Select value={role} onChange={(e) => setRole(e.target.value)}>
                  {STAKEHOLDER_ROLES.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <Field label="Note">
              <Input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Note opzionali..."
              />
            </Field>
            {addMutation.isError && (
              <p className="text-xs text-danger">{errorMessage(addMutation.error)}</p>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" onClick={() => setAdding(false)}>
                Annulla
              </Button>
              <Button type="submit" variant="primary" disabled={addMutation.isPending || !personId}>
                Salva
              </Button>
            </div>
          </form>
        )}

        {(stakeholders.data ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">Nessuno stakeholder censito.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {(stakeholders.data ?? []).map((s) => (
              <li
                key={s.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2"
              >
                <div>
                  <span className="font-medium">{s.person_name}</span>{" "}
                  <span className="rounded bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
                    {STAKEHOLDER_ROLES.find((r) => r.value === s.role)?.label ?? s.role}
                  </span>
                  {s.notes && <p className="text-xs text-muted-foreground">{s.notes}</p>}
                </div>
                {project.can_edit && project.status !== "CHIUSO" && (
                  <Button
                    variant="plain"
                    title="Rimuovi stakeholder"
                    aria-label={`Rimuovi ${s.person_name}`}
                    onClick={() => removeMutation.mutate({ id: s.id, version: s.version })}
                  >
                    <Trash2 className="size-4 text-danger" aria-hidden />
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      <SectionCard title="Applicazioni / CI impattati">
        {(project.applications ?? []).length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nessuna applicazione/CI associata. Puoi collegarle da Modifica progetto.
          </p>
        ) : (
          <ul className="space-y-2 text-sm">
            {(project.applications ?? []).map((ci) => (
              <li
                key={ci.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2"
              >
                <div>
                  <span className="font-mono text-xs font-semibold text-accent">{ci.code}</span>{" "}
                  <span className="font-medium">{ci.name}</span>
                </div>
                <StatusBadge status={ci.criticality} />
              </li>
            ))}
          </ul>
        )}
        {project.intake_requester && (
          <p className="mt-4 text-xs text-muted-foreground">
            Intake richiesto da <strong>{project.intake_requester}</strong>{" "}
            {project.intake_requested_at ? `il ${formatDate(project.intake_requested_at)}` : ""}
          </p>
        )}
      </SectionCard>
    </div>
  );
}
