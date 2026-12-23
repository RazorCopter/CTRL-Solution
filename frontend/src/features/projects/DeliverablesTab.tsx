import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, FilePlus2, Plus, Trash2 } from "lucide-react";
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
import { canApproveDeliverables, canManageDeliverables } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import {
  errorMessage,
  usePersons,
  useProjectAdrs,
  useProjectDerogations,
  useProjectDesigns,
  useProjectIntegrations,
  useRefreshProject,
} from "./queries";
import type { AdrRow, DerogationRow, ProjectDetail } from "./types";
import { SectionCard } from "./ui";

type SubTab = "designs" | "adrs" | "integrations" | "derogations";

export function DeliverablesTab({ project }: { project: ProjectDetail }) {
  const { session } = useSession();
  const { toast } = useToast();
  const refresh = useRefreshProject();

  const [sub, setSub] = useState<SubTab>("designs");
  const designs = useProjectDesigns(project.id);
  const adrs = useProjectAdrs(project.id);
  const integrations = useProjectIntegrations(project.id);
  const derogations = useProjectDerogations(project.id);

  const [debtTarget, setDebtTarget] = useState<
    { origin: "ADR"; adr: AdrRow } | { origin: "DEROGATION"; der: DerogationRow } | null
  >(null);

  const canManage =
    canManageDeliverables(session) && project.can_edit && project.status !== "CHIUSO";
  const canApprove = canApproveDeliverables(session) && project.status !== "CHIUSO";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        {(
          [
            ["designs", `Solution Design (${designs.data?.length ?? 0})`],
            ["adrs", `ADR (${adrs.data?.length ?? 0})`],
            ["integrations", `Integrazioni (${integrations.data?.length ?? 0})`],
            ["derogations", `Deroghe (${derogations.data?.length ?? 0})`],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setSub(id)}
            className={cn(
              "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
              sub === id
                ? "border-accent bg-accent-subtle text-accent"
                : "border-border bg-card text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {sub === "designs" && (
        <DesignsPanel
          projectId={project.id}
          rows={designs.data}
          loading={designs.isLoading}
          canManage={canManage}
          canApprove={canApprove}
          onChanged={(msg) => {
            toast({ title: msg, tone: "ok" });
            void refresh();
          }}
        />
      )}

      {sub === "adrs" && (
        <AdrsPanel
          projectId={project.id}
          rows={adrs.data}
          loading={adrs.isLoading}
          canManage={canManage}
          canDecide={canApprove}
          onOpenDebt={(adr) => setDebtTarget({ origin: "ADR", adr })}
          onChanged={(msg) => {
            toast({ title: msg, tone: "ok" });
            void refresh();
          }}
        />
      )}

      {sub === "integrations" && (
        <IntegrationsPanel
          projectId={project.id}
          rows={integrations.data}
          loading={integrations.isLoading}
          canManage={canManage}
          onChanged={(msg) => {
            toast({ title: msg, tone: "ok" });
            void refresh();
          }}
        />
      )}

      {sub === "derogations" && (
        <DerogationsPanel
          projectId={project.id}
          rows={derogations.data}
          loading={derogations.isLoading}
          canManage={canManage}
          canApprove={canApprove}
          onOpenDebt={(der) => setDebtTarget({ origin: "DEROGATION", der })}
          onChanged={(msg) => {
            toast({ title: msg, tone: "ok" });
            void refresh();
          }}
        />
      )}

      {debtTarget && (
        <OpenOriginDebtModal
          projectId={project.id}
          target={debtTarget}
          onClose={() => setDebtTarget(null)}
          onCreated={() => {
            setDebtTarget(null);
            toast({ title: "Debito tecnico registrato", tone: "ok" });
            void refresh();
          }}
        />
      )}
    </div>
  );
}

function DesignsPanel({
  projectId,
  rows,
  loading,
  canManage,
  canApprove,
  onChanged,
}: {
  projectId: string;
  rows: ReturnType<typeof useProjectDesigns>["data"];
  loading: boolean;
  canManage: boolean;
  canApprove: boolean;
  onChanged: (msg: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [versionLabel, setVersionLabel] = useState("v1.0");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const create = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append("version_label", versionLabel.trim());
      fd.append("title", title.trim());
      if (url.trim()) fd.append("document_url", url.trim());
      if (file) fd.append("file", file);
      return api.post(`/projects/${projectId}/designs`, fd);
    },
    onSuccess: () => {
      setAdding(false);
      setTitle("");
      setUrl("");
      setFile(null);
      onChanged("Solution Design salvato");
    },
  });

  const approve = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.post(`/designs/${id}/approve`, { approve: true, expected_version: version }),
    onSuccess: () => onChanged("Solution Design approvato"),
  });

  const remove = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/designs/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: () => onChanged("Solution Design eliminato"),
  });

  return (
    <SectionCard
      title="Solution Design"
      action={
        canManage ? (
          <Button variant="primary" onClick={() => setAdding((v) => !v)}>
            <Plus className="size-4" aria-hidden /> Nuovo Solution Design
          </Button>
        ) : undefined
      }
    >
      {adding && (
        <form
          className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Versione" required>
              <Input
                required
                value={versionLabel}
                onChange={(e) => setVersionLabel(e.target.value)}
              />
            </Field>
            <Field label="Titolo" required className="sm:col-span-2">
              <Input required value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Link documento (SharePoint/Confluence)">
              <Input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://..."
              />
            </Field>
            <Field label="Allegato (opzionale, max 10 MB)">
              <Input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </Field>
          </div>
          {create.isError && <p className="text-xs text-danger">{errorMessage(create.error)}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={() => setAdding(false)}>
              Annulla
            </Button>
            <Button type="submit" variant="primary" disabled={create.isPending}>
              Salva
            </Button>
          </div>
        </form>
      )}
      {loading && <LoadingState rows={3} />}
      {(rows ?? []).length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">Nessun Solution Design registrato.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {(rows ?? []).map((d) => (
            <li
              key={d.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5"
            >
              <div>
                <span className="font-mono text-xs font-semibold text-accent">
                  {d.version_label}
                </span>{" "}
                <strong className="font-medium">{d.title}</strong> <StatusBadge status={d.status} />
                {d.approved_by_name && (
                  <p className="text-xs text-muted-foreground">
                    Approvato da {d.approved_by_name} il {formatDate(d.approved_at?.slice(0, 10))}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {d.download_url && (
                  <DownloadLink path={d.download_url.replace("/api/v1", "")}>Scarica</DownloadLink>
                )}
                {canApprove && d.status !== "APPROVATO" && (
                  <Button
                    variant="secondary"
                    onClick={() => approve.mutate({ id: d.id, version: d.version })}
                  >
                    <CheckCircle2 className="size-4" aria-hidden /> Approva
                  </Button>
                )}
                {canManage && (
                  <Button
                    variant="plain"
                    aria-label={`Elimina ${d.title}`}
                    onClick={() => remove.mutate({ id: d.id, version: d.version })}
                  >
                    <Trash2 className="size-4 text-danger" aria-hidden />
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function AdrsPanel({
  projectId,
  rows,
  loading,
  canManage,
  canDecide,
  onOpenDebt,
  onChanged,
}: {
  projectId: string;
  rows: AdrRow[] | undefined;
  loading: boolean;
  canManage: boolean;
  /** Solo chi approva i deliverable può accettare/respingere una ADR (M12 · Task 3). */
  canDecide: boolean;
  onOpenDebt: (adr: AdrRow) => void;
  onChanged: (msg: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [context, setContext] = useState("");
  const [decision, setDecision] = useState("");
  const [status, setStatus] = useState("PROPOSTA");

  const create = useMutation({
    mutationFn: () =>
      api.post(`/projects/${projectId}/adrs`, {
        title: title.trim(),
        context: context.trim(),
        decision: decision.trim(),
        status,
      }),
    onSuccess: () => {
      setAdding(false);
      setTitle("");
      setContext("");
      setDecision("");
      onChanged("ADR registrata");
    },
  });

  const remove = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/adrs/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: () => onChanged("ADR eliminata"),
  });

  return (
    <SectionCard
      title="Architectural Decision Records (ADR)"
      action={
        canManage ? (
          <Button variant="primary" onClick={() => setAdding((v) => !v)}>
            <Plus className="size-4" aria-hidden /> Nuova ADR
          </Button>
        ) : undefined
      }
    >
      {adding && (
        <form
          className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Titolo decisione" required className="sm:col-span-2">
              <Input required value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label="Stato">
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="PROPOSTA">Proposta</option>
                {canDecide && <option value="ACCETTATA">Accettata</option>}
                {canDecide && <option value="RESPINTA">Respinta</option>}
                <option value="SUPERATA">Superata</option>
              </Select>
            </Field>
          </div>
          <Field label="Contesto">
            <Textarea rows={2} value={context} onChange={(e) => setContext(e.target.value)} />
          </Field>
          <Field label="Decisione">
            <Textarea rows={2} value={decision} onChange={(e) => setDecision(e.target.value)} />
          </Field>
          {create.isError && <p className="text-xs text-danger">{errorMessage(create.error)}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={() => setAdding(false)}>
              Annulla
            </Button>
            <Button type="submit" variant="primary" disabled={create.isPending}>
              Salva ADR
            </Button>
          </div>
        </form>
      )}
      {loading && <LoadingState rows={3} />}
      {(rows ?? []).length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">Nessuna ADR registrata.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {(rows ?? []).map((a) => (
            <li
              key={a.id}
              className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-border px-3 py-2.5"
            >
              <div className="max-w-2xl">
                <span className="font-mono text-xs font-semibold text-accent">{a.code}</span>{" "}
                <strong className="font-medium">{a.title}</strong> <StatusBadge status={a.status} />
                {a.decision && <p className="mt-1 text-xs text-muted-foreground">{a.decision}</p>}
              </div>
              <div className="flex items-center gap-2">
                {canManage && (
                  <>
                    <Button variant="secondary" onClick={() => onOpenDebt(a)}>
                      <FilePlus2 className="size-4" aria-hidden /> Apri debito
                    </Button>
                    <Button
                      variant="plain"
                      aria-label={`Elimina ${a.code}`}
                      onClick={() => remove.mutate({ id: a.id, version: a.version })}
                    >
                      <Trash2 className="size-4 text-danger" aria-hidden />
                    </Button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function IntegrationsPanel({
  projectId,
  rows,
  loading,
  canManage,
  onChanged,
}: {
  projectId: string;
  rows: ReturnType<typeof useProjectIntegrations>["data"];
  loading: boolean;
  canManage: boolean;
  onChanged: (msg: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [source, setSource] = useState("");
  const [target, setTarget] = useState("");
  const [protocol, setProtocol] = useState("REST");
  const [direction, setDirection] = useState("OUTBOUND");

  const create = useMutation({
    mutationFn: () =>
      api.post(`/projects/${projectId}/integrations`, {
        source_system: source.trim(),
        target_system: target.trim(),
        protocol,
        direction,
      }),
    onSuccess: () => {
      setAdding(false);
      setSource("");
      setTarget("");
      onChanged("Integrazione aggiunta");
    },
  });

  const remove = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.delete(`/integrations/${id}`, { ifMatch: `W/"${id}-${version}"` }),
    onSuccess: () => onChanged("Integrazione rimossa"),
  });

  return (
    <SectionCard
      title="Integrazioni & API"
      action={
        canManage ? (
          <Button variant="primary" onClick={() => setAdding((v) => !v)}>
            <Plus className="size-4" aria-hidden /> Nuova integrazione
          </Button>
        ) : undefined
      }
    >
      {adding && (
        <form
          className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-4">
            <Field label="Sorgente" required>
              <Input required value={source} onChange={(e) => setSource(e.target.value)} />
            </Field>
            <Field label="Destinazione" required>
              <Input required value={target} onChange={(e) => setTarget(e.target.value)} />
            </Field>
            <Field label="Protocollo">
              <Select value={protocol} onChange={(e) => setProtocol(e.target.value)}>
                <option value="REST">REST</option>
                <option value="SOAP">SOAP</option>
                <option value="EVENT">Event / Messaging</option>
                <option value="BATCH">Batch</option>
                <option value="DB">Database</option>
                <option value="FILE">File</option>
              </Select>
            </Field>
            <Field label="Direzione">
              <Select value={direction} onChange={(e) => setDirection(e.target.value)}>
                <option value="OUTBOUND">Outbound</option>
                <option value="INBOUND">Inbound</option>
                <option value="BIDIREZIONALE">Bidirezionale</option>
              </Select>
            </Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={() => setAdding(false)}>
              Annulla
            </Button>
            <Button type="submit" variant="primary" disabled={create.isPending}>
              Salva
            </Button>
          </div>
        </form>
      )}
      {loading && <LoadingState rows={3} />}
      {(rows ?? []).length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">Nessuna integrazione censita.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {(rows ?? []).map((i) => (
            <li
              key={i.id}
              className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2"
            >
              <div>
                <strong>{i.source_system}</strong> → <strong>{i.target_system}</strong>{" "}
                <span className="rounded bg-muted px-1.5 py-0.5 text-xs">{i.protocol}</span>{" "}
                <StatusBadge status={i.status} />
              </div>
              {canManage && (
                <Button
                  variant="plain"
                  aria-label={`Elimina integrazione ${i.source_system}`}
                  onClick={() => remove.mutate({ id: i.id, version: i.version })}
                >
                  <Trash2 className="size-4 text-danger" aria-hidden />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function DerogationsPanel({
  projectId,
  rows,
  loading,
  canManage,
  canApprove,
  onOpenDebt,
  onChanged,
}: {
  projectId: string;
  rows: DerogationRow[] | undefined;
  loading: boolean;
  canManage: boolean;
  canApprove: boolean;
  onOpenDebt: (der: DerogationRow) => void;
  onChanged: (msg: string) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [standardRef, setStandardRef] = useState("");
  const [title, setTitle] = useState("");
  const [rationale, setRationale] = useState("");
  const [expiry, setExpiry] = useState("");

  const create = useMutation({
    mutationFn: () =>
      api.post(`/projects/${projectId}/derogations`, {
        standard_ref: standardRef.trim(),
        title: title.trim(),
        rationale: rationale.trim(),
        expiry_date: expiry || null,
      }),
    onSuccess: () => {
      setAdding(false);
      setStandardRef("");
      setTitle("");
      setRationale("");
      setExpiry("");
      onChanged("Deroga richiesta");
    },
  });

  const decide = useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) =>
      api.post(`/derogations/${id}/decide`, { status: "APPROVATA", expected_version: version }),
    onSuccess: () => onChanged("Deroga approvata"),
  });

  return (
    <SectionCard
      title="Deroghe agli standard"
      action={
        canManage ? (
          <Button variant="primary" onClick={() => setAdding((v) => !v)}>
            <Plus className="size-4" aria-hidden /> Nuova deroga
          </Button>
        ) : undefined
      }
    >
      {adding && (
        <form
          className="mb-4 space-y-3 rounded-xl border border-border bg-background p-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Standard di riferimento" required>
              <Input
                required
                value={standardRef}
                onChange={(e) => setStandardRef(e.target.value)}
                placeholder="Es. STD-API-02"
              />
            </Field>
            <Field label="Titolo" required>
              <Input required value={title} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label="Scadenza">
              <Input type="date" value={expiry} onChange={(e) => setExpiry(e.target.value)} />
            </Field>
          </div>
          <Field label="Motivazione" required>
            <Textarea
              required
              rows={2}
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" onClick={() => setAdding(false)}>
              Annulla
            </Button>
            <Button type="submit" variant="primary" disabled={create.isPending}>
              Invia richiesta
            </Button>
          </div>
        </form>
      )}
      {loading && <LoadingState rows={3} />}
      {(rows ?? []).length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">Nessuna deroga registrata.</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {(rows ?? []).map((der) => (
            <li
              key={der.id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border px-3 py-2.5"
            >
              <div>
                <span className="font-mono text-xs font-semibold text-accent">
                  {der.standard_ref}
                </span>{" "}
                <strong className="font-medium">{der.title}</strong>{" "}
                <StatusBadge status={der.status} />
                {der.expiry_date && (
                  <p className="text-xs text-muted-foreground">
                    Scadenza: {formatDate(der.expiry_date)}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {canApprove && der.status === "RICHIESTA" && (
                  <Button
                    variant="secondary"
                    onClick={() => decide.mutate({ id: der.id, version: der.version })}
                  >
                    <CheckCircle2 className="size-4" aria-hidden /> Approva
                  </Button>
                )}
                {canManage && (
                  <Button variant="secondary" onClick={() => onOpenDebt(der)}>
                    <FilePlus2 className="size-4" aria-hidden /> Apri debito
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

function OpenOriginDebtModal({
  projectId,
  target,
  onClose,
  onCreated,
}: {
  projectId: string;
  target: { origin: "ADR"; adr: AdrRow } | { origin: "DEROGATION"; der: DerogationRow };
  onClose: () => void;
  onCreated: () => void;
}) {
  const persons = usePersons();
  const [ownerId, setOwnerId] = useState("");
  const [dueDate, setDueDate] = useState(todayIso());
  const [category, setCategory] = useState("ARCHITETTURALE");
  const [severity, setSeverity] = useState("MEDIA");
  const [description, setDescription] = useState(
    target.origin === "ADR"
      ? `Debito derivato da ${target.adr.code}: ${target.adr.title}`
      : `Debito derivato da deroga ${target.der.standard_ref}: ${target.der.title}`,
  );
  const [plan, setPlan] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      api.post("/debts", {
        origin_kind: target.origin,
        project: projectId,
        origin_adr: target.origin === "ADR" ? target.adr.id : null,
        origin_derogation: target.origin === "DEROGATION" ? target.der.id : null,
        category,
        severity,
        owner: ownerId,
        due_date: dueDate,
        description: description.trim(),
        remediation_plan: plan.trim(),
      }),
    onSuccess: onCreated,
  });

  return (
    <Modal
      open
      onOpenChange={(v) => !v && onClose()}
      title={
        target.origin === "ADR"
          ? `Apri debito da ${target.adr.code}`
          : `Apri debito da deroga ${target.der.standard_ref}`
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Owner rientro" required>
            <Select required value={ownerId} onChange={(e) => setOwnerId(e.target.value)}>
              <option value="">Seleziona owner...</option>
              {(persons.data ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Scadenza" required>
            <Input
              type="date"
              required
              min={todayIso()}
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
            />
          </Field>
          <Field label="Categoria">
            <Select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="ARCHITETTURALE">Architetturale</option>
              <option value="SICUREZZA">Sicurezza</option>
              <option value="DATI">Dati</option>
              <option value="INTEGRAZIONE">Integrazione</option>
              <option value="DOCUMENTALE">Documentale</option>
              <option value="OPERATIVO">Operativo</option>
            </Select>
          </Field>
          <Field label="Severità">
            <Select value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <option value="CRITICA">Critica</option>
              <option value="ALTA">Alta</option>
              <option value="MEDIA">Media</option>
              <option value="BASSA">Bassa</option>
            </Select>
          </Field>
        </div>
        <Field label="Descrizione" required>
          <Textarea
            required
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </Field>
        <Field label="Piano di rientro">
          <Textarea rows={2} value={plan} onChange={(e) => setPlan(e.target.value)} />
        </Field>
        {mutation.isError && <p className="text-sm text-danger">{errorMessage(mutation.error)}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            Annulla
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending || !ownerId}>
            Registra debito
          </Button>
        </div>
      </form>
    </Modal>
  );
}
