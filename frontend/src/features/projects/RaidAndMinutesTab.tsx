import { useMutation } from "@tanstack/react-query";
import { ListPlus, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button, Input, Select, Textarea } from "@/components/Controls";
import { DownloadLink } from "@/components/DownloadLink";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import { api } from "@/lib/api";
import { formatDate, todayIso } from "@/lib/dates";
import { canManageRaid } from "@/lib/permissions";

import {
  errorMessage,
  usePersons,
  useProjectMinutes,
  useProjectRaid,
  useRefreshProject,
} from "./queries";
import type { MeetingMinuteRow, ProjectDetail } from "./types";
import { SectionCard } from "./ui";

export function RaidAndMinutesTab({ project }: { project: ProjectDetail }) {
  const { session } = useSession();
  const { toast } = useToast();
  const refresh = useRefreshProject();

  const raid = useProjectRaid(project.id);
  const minutes = useProjectMinutes(project.id);
  const persons = usePersons();

  const [kindFilter, setKindFilter] = useState("");
  const [addingRaid, setAddingRaid] = useState(false);
  const [raidKind, setRaidKind] = useState("RISK");
  const [raidTitle, setRaidTitle] = useState("");
  const [raidSeverity, setRaidSeverity] = useState("MEDIA");
  const [raidOwner, setRaidOwner] = useState("");
  const [raidDue, setRaidDue] = useState("");
  const [raidPlan, setRaidPlan] = useState("");

  const [addingMinute, setAddingMinute] = useState(false);
  const [minDate, setMinDate] = useState(todayIso());
  const [minTitle, setMinTitle] = useState("");
  const [minAttendees, setMinAttendees] = useState("");
  const [minSummary, setMinSummary] = useState("");
  const [actionMinute, setActionMinute] = useState<MeetingMinuteRow | null>(null);

  const canWrite = canManageRaid(session) && project.can_edit && project.status !== "CHIUSO";

  const createRaid = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/raid`, {
        kind: raidKind,
        title: raidTitle.trim(),
        severity: raidSeverity,
        owner: raidOwner || null,
        due_date: raidDue || null,
        mitigation_plan: raidPlan.trim(),
      }),
    onSuccess: () => {
      setAddingRaid(false);
      setRaidTitle("");
      setRaidPlan("");
      toast({ title: "Voce RAID aggiunta", tone: "ok" });
      void refresh();
    },
  });

  const closeRaid = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.patch(`/raid/${id}`, { status: "CHIUSO", expected_version: version }),
    onSuccess: () => {
      toast({ title: "Voce RAID chiusa", tone: "ok" });
      void refresh();
    },
  });

  const removeRaid = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/raid/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: () => {
      toast({ title: "Voce RAID eliminata", tone: "ok" });
      void refresh();
    },
  });

  const createMinute = useMutation({
    mutationFn: () =>
      api.post(`/projects/${project.id}/minutes`, {
        meeting_date: minDate,
        title: minTitle.trim(),
        attendees: minAttendees.trim(),
        summary: minSummary.trim(),
      }),
    onSuccess: () => {
      setAddingMinute(false);
      setMinTitle("");
      setMinAttendees("");
      setMinSummary("");
      toast({ title: "Verbale registrato", tone: "ok" });
      void refresh();
    },
  });

  const filteredRaid = (raid.data ?? []).filter((r) => !kindFilter || r.kind === kindFilter);

  return (
    <div className="space-y-6">
      <SectionCard
        title="RAID Log (Rischi, Azioni, Issue, Dipendenze)"
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
              aria-label="Filtra tipo RAID"
              className="w-36"
            >
              <option value="">Tutti i tipi</option>
              <option value="RISK">Rischi</option>
              <option value="ACTION">Azioni</option>
              <option value="ISSUE">Issue</option>
              <option value="DEPENDENCY">Dipendenze</option>
            </Select>
            {canWrite && (
              <Button variant="primary" onClick={() => setAddingRaid((v) => !v)}>
                <Plus className="size-4" aria-hidden /> Nuova voce RAID
              </Button>
            )}
          </div>
        }
      >
        {addingRaid && (
          <form
            className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
            onSubmit={(e) => {
              e.preventDefault();
              createRaid.mutate();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Tipo" required>
                <Select value={raidKind} onChange={(e) => setRaidKind(e.target.value)}>
                  <option value="RISK">Rischio</option>
                  <option value="ACTION">Azione</option>
                  <option value="ISSUE">Issue</option>
                  <option value="DEPENDENCY">Dipendenza</option>
                </Select>
              </Field>
              <Field label="Titolo" required className="sm:col-span-2">
                <Input required value={raidTitle} onChange={(e) => setRaidTitle(e.target.value)} />
              </Field>
              <Field label="Severità">
                <Select value={raidSeverity} onChange={(e) => setRaidSeverity(e.target.value)}>
                  <option value="CRITICA">Critica</option>
                  <option value="ALTA">Alta</option>
                  <option value="MEDIA">Media</option>
                  <option value="BASSA">Bassa</option>
                </Select>
              </Field>
              <Field label="Owner">
                <Select value={raidOwner} onChange={(e) => setRaidOwner(e.target.value)}>
                  <option value="">Non assegnato</option>
                  {(persons.data ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.full_name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Scadenza">
                <Input type="date" value={raidDue} onChange={(e) => setRaidDue(e.target.value)} />
              </Field>
              <Field label="Piano mitigazione" className="sm:col-span-2">
                <Input value={raidPlan} onChange={(e) => setRaidPlan(e.target.value)} />
              </Field>
            </div>
            {createRaid.isError && (
              <p className="text-xs text-danger">{errorMessage(createRaid.error)}</p>
            )}
            <div className="flex justify-end gap-2">
              <Button type="button" onClick={() => setAddingRaid(false)}>
                Annulla
              </Button>
              <Button type="submit" variant="primary" disabled={createRaid.isPending}>
                Salva
              </Button>
            </div>
          </form>
        )}

        {raid.isLoading && <LoadingState rows={3} />}
        {filteredRaid.length === 0 && !raid.isLoading ? (
          <p className="text-sm text-muted-foreground">Nessuna voce RAID registrata.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {filteredRaid.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5"
              >
                <div>
                  <span className="font-mono text-xs font-semibold text-accent">{item.code}</span>{" "}
                  <strong className="font-medium">{item.title}</strong>{" "}
                  <StatusBadge status={item.severity} /> <StatusBadge status={item.status} />
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {item.owner_name ? `Owner: ${item.owner_name}` : "Nessun owner"}
                    {item.due_date ? ` · Scadenza: ${formatDate(item.due_date)}` : ""}
                    {item.source_minute_title ? ` · da Verbale: ${item.source_minute_title}` : ""}
                  </p>
                </div>
                {canWrite && (
                  <div className="flex items-center gap-2">
                    {item.status !== "CHIUSO" && (
                      <Button
                        variant="secondary"
                        onClick={() => closeRaid.mutate({ id: item.id, version: item.version })}
                      >
                        Chiudi
                      </Button>
                    )}
                    <Button
                      variant="plain"
                      aria-label={`Elimina ${item.code}`}
                      onClick={() => removeRaid.mutate({ id: item.id, version: item.version })}
                    >
                      <Trash2 className="size-4 text-danger" aria-hidden />
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      <SectionCard
        title="Verbali / Minute delle riunioni"
        action={
          canWrite ? (
            <Button variant="primary" onClick={() => setAddingMinute((v) => !v)}>
              <Plus className="size-4" aria-hidden /> Nuovo verbale
            </Button>
          ) : undefined
        }
      >
        {addingMinute && (
          <form
            className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
            onSubmit={(e) => {
              e.preventDefault();
              createMinute.mutate();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Data riunione" required>
                <Input
                  type="date"
                  required
                  value={minDate}
                  onChange={(e) => setMinDate(e.target.value)}
                />
              </Field>
              <Field label="Titolo" required className="sm:col-span-2">
                <Input required value={minTitle} onChange={(e) => setMinTitle(e.target.value)} />
              </Field>
            </div>
            <Field label="Partecipanti">
              <Input
                value={minAttendees}
                onChange={(e) => setMinAttendees(e.target.value)}
                placeholder="Es. Architetto, PM, Security"
              />
            </Field>
            <Field label="Sintesi">
              <Textarea
                rows={2}
                value={minSummary}
                onChange={(e) => setMinSummary(e.target.value)}
              />
            </Field>
            <div className="flex justify-end gap-2">
              <Button type="button" onClick={() => setAddingMinute(false)}>
                Annulla
              </Button>
              <Button type="submit" variant="primary" disabled={createMinute.isPending}>
                Salva verbale
              </Button>
            </div>
          </form>
        )}

        {minutes.isLoading && <LoadingState rows={3} />}
        {(minutes.data ?? []).length === 0 && !minutes.isLoading ? (
          <p className="text-sm text-muted-foreground">Nessun verbale registrato.</p>
        ) : (
          <ul className="space-y-2 text-sm">
            {(minutes.data ?? []).map((m) => (
              <li
                key={m.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5"
              >
                <div>
                  <span className="font-mono text-xs text-muted-foreground">
                    {formatDate(m.meeting_date)}
                  </span>{" "}
                  <strong className="font-medium">{m.title}</strong>{" "}
                  <span className="text-xs text-muted-foreground">({m.actions_count} azioni)</span>
                  {m.summary && <p className="mt-0.5 text-xs text-muted-foreground">{m.summary}</p>}
                </div>
                <div className="flex items-center gap-2">
                  {m.download_url && (
                    <DownloadLink path={m.download_url.replace("/api/v1", "")}>
                      Scarica
                    </DownloadLink>
                  )}
                  {canWrite && (
                    <Button variant="secondary" onClick={() => setActionMinute(m)}>
                      <ListPlus className="size-4" aria-hidden /> Crea azione
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      {actionMinute && (
        <CreateMinuteActionModal
          minute={actionMinute}
          onClose={() => setActionMinute(null)}
          onCreated={() => {
            setActionMinute(null);
            toast({ title: "Azione RAID creata dal verbale", tone: "ok" });
            void refresh();
          }}
        />
      )}
    </div>
  );
}

function CreateMinuteActionModal({
  minute,
  onClose,
  onCreated,
}: {
  minute: MeetingMinuteRow;
  onClose: () => void;
  onCreated: () => void;
}) {
  const persons = usePersons();
  const [title, setTitle] = useState("");
  const [severity, setSeverity] = useState("MEDIA");
  const [owner, setOwner] = useState("");
  const [dueDate, setDueDate] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      api.post(`/minutes/${minute.id}/create-action`, {
        title: title.trim(),
        severity,
        owner: owner || null,
        due_date: dueDate || null,
      }),
    onSuccess: onCreated,
  });

  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title={`Nuova azione · ${minute.title}`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <Field label="Titolo azione" required>
          <Input required value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Severità">
            <Select value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <option value="CRITICA">Critica</option>
              <option value="ALTA">Alta</option>
              <option value="MEDIA">Media</option>
              <option value="BASSA">Bassa</option>
            </Select>
          </Field>
          <Field label="Owner">
            <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">Non assegnato</option>
              {(persons.data ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Scadenza">
            <Input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
          </Field>
        </div>
        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending || !title.trim()}>
            Crea azione
          </Button>
        </div>
      </form>
    </Modal>
  );
}
