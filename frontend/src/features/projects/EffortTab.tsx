import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Button, Input, Select } from "@/components/Controls";
import { Field } from "@/components/Field";
import { useToast } from "@/components/Toast";
import { ErrorState, LoadingState } from "@/components/UiState";
import { api } from "@/lib/api";
import { todayIso } from "@/lib/dates";

import { errorMessage } from "./queries";
import type { ProjectDetail } from "./types";
import { SectionCard } from "./ui";

interface ProjectEffortData {
  planned_hours_total: string;
  actual_hours_total: string;
  delta_hours_total: string;
  can_log: boolean;
  can_edit_estimates: boolean;
  by_activity: {
    activity: string;
    label: string;
    planned_hours: string;
    actual_hours: string;
    delta_hours: string;
  }[];
}

export function EffortTab({ project }: { project: ProjectDetail }) {
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [logging, setLogging] = useState(false);
  const [activity, setActivity] = useState("ANALISI");
  const [hours, setHours] = useState("2.00");
  const [workDate, setWorkDate] = useState(todayIso());
  const [notes, setNotes] = useState("");

  const [editingAct, setEditingAct] = useState<string | null>(null);
  const [planned, setPlanned] = useState("8.00");

  const effort = useQuery({
    queryKey: ["project-effort", project.id],
    queryFn: () => api.get<ProjectEffortData>(`/projects/${project.id}/effort`),
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["project-effort", project.id] });

  const logMutation = useMutation({
    mutationFn: () =>
      api.post("/effort/entries", {
        project: project.id,
        work_date: workDate,
        activity,
        hours,
        notes: notes.trim(),
      }),
    onSuccess: () => {
      setLogging(false);
      setNotes("");
      toast({ title: "Effort registrato", tone: "ok" });
      void refresh();
    },
  });

  const estMutation = useMutation({
    mutationFn: (act: string) =>
      api.put(`/projects/${project.id}/effort`, {
        activity: act,
        planned_hours: planned,
      }),
    onSuccess: () => {
      setEditingAct(null);
      toast({ title: "Stima aggiornata", tone: "ok" });
      void refresh();
    },
  });

  if (effort.isLoading) return <LoadingState rows={4} />;
  if (effort.isError || !effort.data)
    return <ErrorState title="Impossibile caricare i dati effort" />;

  const d = effort.data;
  const canWrite = project.status !== "CHIUSO";

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">Stima totale</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{d.planned_hours_total} h</p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">Consuntivo totale</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{d.actual_hours_total} h</p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4">
          <p className="text-xs uppercase tracking-wide text-muted-foreground">Scostamento</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{d.delta_hours_total} h</p>
        </div>
      </div>

      <SectionCard
        title="Riepilogo per attività"
        action={
          canWrite && d.can_log ? (
            <Button variant="primary" onClick={() => setLogging((v) => !v)}>
              <Plus className="size-4" aria-hidden /> Registra ore
            </Button>
          ) : undefined
        }
      >
        {logging && (
          <form
            className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
            onSubmit={(e) => {
              e.preventDefault();
              logMutation.mutate();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-4">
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
                  {d.by_activity.map((a) => (
                    <option key={a.activity} value={a.activity}>
                      {a.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Ore" required>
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
              <Field label="Note">
                <Input value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
            </div>
            {logMutation.isError && (
              <p className="text-xs text-danger">{errorMessage(logMutation.error)}</p>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" onClick={() => setLogging(false)}>
                Annulla
              </Button>
              <Button type="submit" variant="primary" disabled={logMutation.isPending}>
                Salva
              </Button>
            </div>
          </form>
        )}

        <table className="w-full text-sm">
          <thead className="border-b border-border text-left text-xs uppercase text-muted-foreground">
            <tr>
              <th className="py-2">Attività</th>
              <th className="py-2 text-right">Stima</th>
              <th className="py-2 text-right">Consuntivo</th>
              <th className="py-2 text-right">Delta</th>
              <th className="py-2 text-right"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {d.by_activity.map((row) => (
              <tr key={row.activity}>
                <td className="py-2 font-medium">{row.label}</td>
                <td className="py-2 text-right font-mono tabular-nums">
                  {editingAct === row.activity ? (
                    <span className="inline-flex items-center gap-1">
                      <Input
                        type="number"
                        min="0"
                        step="0.5"
                        value={planned}
                        onChange={(e) => setPlanned(e.target.value)}
                        className="w-24 text-right"
                      />
                      <Button variant="primary" onClick={() => estMutation.mutate(row.activity)}>
                        OK
                      </Button>
                    </span>
                  ) : (
                    `${row.planned_hours} h`
                  )}
                </td>
                <td className="py-2 text-right font-mono tabular-nums">{row.actual_hours} h</td>
                <td className="py-2 text-right font-mono tabular-nums">{row.delta_hours} h</td>
                <td className="py-2 text-right">
                  {canWrite && d.can_edit_estimates && editingAct !== row.activity && (
                    <Button
                      variant="plain"
                      onClick={() => {
                        setEditingAct(row.activity);
                        setPlanned(row.planned_hours);
                      }}
                    >
                      Modifica stima
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </SectionCard>
    </div>
  );
}
