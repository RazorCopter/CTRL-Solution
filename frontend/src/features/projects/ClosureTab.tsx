import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, CircleX, Loader2, Lock, RotateCcw, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { Field } from "@/components/Field";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorState, LoadingState } from "@/components/UiState";
import { api } from "@/lib/api";
import { addDaysIso, formatDate, todayIso } from "@/lib/dates";
import { cn } from "@/lib/utils";

import { errorMessage, usePersons, useRefreshProject } from "./queries";
import type { ClosureOutcome, ClosureState, ProjectDetail } from "./types";
import { SectionCard } from "./ui";

const OUTCOME_HELP: Record<ClosureOutcome, string> = {
  CERTIFICATO: "Tutti i controlli applicabili sono Conformi e non restano debiti aperti.",
  CHIUSO_CON_DEBITI:
    "Nessun bloccante non conforme: i non bloccanti non conformi hanno un debito tecnico con owner e scadenza.",
  CHIUSO_CON_DEROGA: "Ci sono bloccanti non conformi, tutti con una deroga approvata dal Board.",
};

/** Tab «Chiusura» (Discovery §5.5-E, v1.2): checklist R5, esito proposto, chiusura in un solo
 * passo e riapertura riservata all'Admin. */
export function ClosureTab({ project }: { project: ProjectDetail }) {
  const refresh = useRefreshProject();
  const persons = usePersons();
  const state = useQuery({
    queryKey: ["project", project.id, "closure", project.version, project.status],
    queryFn: () => api.get<ClosureState>(`/projects/${project.id}/closure`),
  });
  const [notes, setNotes] = useState("");
  const [docOwner, setDocOwner] = useState("");
  const [docDue, setDocDue] = useState(addDaysIso(todayIso(), 60));
  const [reopenReason, setReopenReason] = useState("");
  const [reopenNextDate, setReopenNextDate] = useState(addDaysIso(todayIso(), 30));
  const [reopening, setReopening] = useState(false);

  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: unknown }) =>
      api.post(`/projects/${project.id}/closure/${path}`, body),
    onSuccess: async () => {
      setReopening(false);
      await refresh();
      await state.refetch();
    },
  });

  if (state.isLoading) return <LoadingState rows={4} />;
  if (state.isError || !state.data) return <ErrorState title="Impossibile caricare la chiusura" />;
  const { checklist, closure, can_close: canClose, can_reopen: canReopen } = state.data;
  const closed = project.status === "CHIUSO";
  const proposed = checklist?.proposed_outcome ?? null;
  const reasonError =
    reopening && reopenReason.trim().length < 5
      ? "Indica il motivo della riapertura (almeno 5 caratteri)."
      : undefined;
  const dateError =
    reopening && (!reopenNextDate || reopenNextDate < todayIso())
      ? "Indica la data della prossima verifica (non passata)."
      : undefined;

  return (
    <div className="space-y-6" data-testid="closure-tab">
      {closed && closure && (
        <div
          role="status"
          data-testid="closure-result"
          className="flex flex-wrap items-center gap-3 rounded-xl border border-ok/30 bg-ok-subtle p-4 text-ok"
        >
          <Lock className="size-5" aria-hidden />
          <p className="text-sm">
            <strong>Progetto chiuso il {formatDate(closure.approved_at?.slice(0, 10))}</strong> —
            sola lettura.
          </p>
          <StatusBadge status={closure.outcome} />
          {closure.notes && (
            <span className="basis-full text-sm text-foreground">Note: {closure.notes}</span>
          )}
        </div>
      )}
      {/* Stati residui del vecchio flusso a due passi (API diretta, non più raggiungibili da
          qui): mostrati per robustezza, non per uso normale. */}
      {project.status === "IN_CHIUSURA" && closure && (
        <div
          role="status"
          data-testid="closure-pending"
          className="rounded-xl border border-warn/30 bg-warn-subtle p-4 text-sm text-warn"
        >
          <strong>Chiusura richiesta</strong> da {closure.requested_by ?? "n.d."} il{" "}
          {formatDate(closure.requested_at?.slice(0, 10))}: in attesa di completamento.{" "}
          <StatusBadge status={closure.outcome} />
        </div>
      )}

      {checklist && (
        <SectionCard
          title="Checklist di chiusura (R5)"
          action={
            proposed && (
              <span className="flex items-center gap-2 text-xs text-muted-foreground">
                Esito {closed ? "" : "proposto"}: <StatusBadge status={proposed} />
              </span>
            )
          }
        >
          {proposed && (
            <p className="mb-4 text-sm text-muted-foreground">{OUTCOME_HELP[proposed]}</p>
          )}
          <ul className="divide-y divide-border" aria-label="Voci della checklist">
            {checklist.items.map((item) => (
              <li
                key={item.key}
                className="flex items-start gap-3 py-3"
                data-testid={`check-${item.key}`}
                data-ok={item.ok}
              >
                {item.ok ? (
                  <CheckCircle2
                    className="mt-0.5 size-5 shrink-0 text-ok"
                    aria-label="Soddisfatta"
                  />
                ) : (
                  <CircleX
                    className="mt-0.5 size-5 shrink-0 text-danger"
                    aria-label="Non soddisfatta"
                  />
                )}
                <div className="min-w-0">
                  <p className={cn("text-sm font-medium", !item.ok && "text-danger")}>
                    {item.label}
                  </p>
                  {item.detail && <p className="text-sm text-muted-foreground">{item.detail}</p>}
                </div>
              </li>
            ))}
          </ul>
          {checklist.warnings.map((w) => (
            <p key={w} className="mt-3 flex items-start gap-2 text-sm text-warn">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {w}
            </p>
          ))}
        </SectionCard>
      )}

      {project.status === "ATTIVO" && checklist && checklist.proposed_debts.length > 0 && (
        <SectionCard title="Debiti proposti per la documentazione">
          <p className="mb-3 text-sm text-muted-foreground">
            {checklist.proposed_debts.map((d) => d.control).join(", ")} incompleti a fine progetto:
            viene proposto un debito tecnico automatico. Indica owner e scadenza e verrà registrato
            alla chiusura.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Owner del debito" required>
              <Select
                className="w-full"
                value={docOwner}
                onChange={(e) => setDocOwner(e.target.value)}
              >
                <option value="">Seleziona…</option>
                {(persons.data ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.full_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Scadenza del debito" required>
              <Input
                type="date"
                className="w-full"
                min={todayIso()}
                value={docDue}
                onChange={(e) => setDocDue(e.target.value)}
              />
            </Field>
          </div>
        </SectionCard>
      )}

      {project.status === "ATTIVO" && (
        <SectionCard title="Chiusura del progetto">
          <Field label="Note" description="Facoltative.">
            <Textarea
              rows={3}
              className="w-full"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              disabled={!canClose}
            />
          </Field>
          {act.isError && (
            <p role="alert" className="mt-3 rounded-lg bg-danger-subtle p-3 text-sm text-danger">
              {errorMessage(act.error)}
            </p>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-3">
            {canClose ? (
              <>
                <Button
                  type="button"
                  variant="primary"
                  disabled={
                    act.isPending ||
                    (!checklist?.can_close && !(checklist?.proposed_debts.length && docOwner))
                  }
                  onClick={() =>
                    act.mutate({
                      path: "close",
                      body: {
                        notes,
                        ...(checklist?.proposed_debts.length && docOwner
                          ? { doc_owner: docOwner, doc_due_date: docDue }
                          : {}),
                      },
                    })
                  }
                >
                  {act.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}
                  <Lock className="size-4" aria-hidden /> Chiudi progetto
                </Button>
                {!checklist?.can_close && (
                  <span className="text-sm text-muted-foreground">
                    {checklist?.proposed_debts.length
                      ? "Indica owner e scadenza dei debiti proposti."
                      : "Risolvi le voci non soddisfatte della checklist."}
                  </span>
                )}
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                Solo un Lead o un Admin può chiudere il progetto.
              </p>
            )}
          </div>
        </SectionCard>
      )}

      {closed && (
        <SectionCard title="Riapertura">
          {canReopen ? (
            <>
              <p className="mb-4 text-sm text-muted-foreground">
                Il progetto torna <strong>Attivo</strong> nella fase da cui era stato chiuso:
                matrice, sessioni e debiti diventano di nuovo modificabili e viene pianificata una
                nuova verifica. L'esito di chiusura resta nello storico. Azione riservata all'Admin,
                richiede un motivo e viene registrata in audit.
              </p>
              {reopening && (
                <div className="space-y-4">
                  <Field label="Motivo della riapertura" required error={reasonError}>
                    <Textarea
                      rows={2}
                      className="w-full"
                      value={reopenReason}
                      onChange={(e) => setReopenReason(e.target.value)}
                    />
                  </Field>
                  <Field label="Data della prossima verifica" required error={dateError}>
                    <Input
                      type="date"
                      className="w-full sm:w-60"
                      min={todayIso()}
                      value={reopenNextDate}
                      onChange={(e) => setReopenNextDate(e.target.value)}
                      data-testid="reopen-next-date"
                    />
                  </Field>
                </div>
              )}
              {act.isError && (
                <p
                  role="alert"
                  className="mt-3 rounded-lg bg-danger-subtle p-3 text-sm text-danger"
                >
                  {errorMessage(act.error)}
                </p>
              )}
              <div className="mt-4">
                {reopening ? (
                  <div className="flex gap-3">
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={act.isPending}
                      onClick={() => {
                        setReopening(false);
                        setReopenReason("");
                      }}
                    >
                      Annulla
                    </Button>
                    <Button
                      type="button"
                      variant="danger"
                      disabled={act.isPending || reopenReason.trim().length < 5 || !!dateError}
                      onClick={() =>
                        act.mutate({
                          path: "reopen",
                          body: { reason: reopenReason, next_verification_date: reopenNextDate },
                        })
                      }
                    >
                      {act.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}
                      Confermo la riapertura
                    </Button>
                  </div>
                ) : (
                  <Button type="button" variant="danger" onClick={() => setReopening(true)}>
                    <RotateCcw className="size-4" aria-hidden /> Riapri progetto
                  </Button>
                )}
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Solo un Admin può riaprire un progetto chiuso.
            </p>
          )}
        </SectionCard>
      )}
    </div>
  );
}
