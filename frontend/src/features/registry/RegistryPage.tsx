import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";

import { Button, Input, Select } from "@/components/Controls";
import { DataTable } from "@/components/DataTable";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import { errorMessage } from "@/features/projects/queries";
import { api } from "@/lib/api";
import { canManageRegistry } from "@/lib/permissions";
import { useList } from "@/lib/useList";

interface WithVersion {
  id: string;
  active: boolean;
  version: number;
}
interface Office extends WithVersion {
  name: string;
  kind: "INTERNO" | "FORNITORE";
  supplier: string | null;
  supplier_name: string | null;
}
interface Supplier extends WithVersion {
  name: string;
}
interface Person extends WithVersion {
  full_name: string;
  kind: "PM" | "ARCHITETTO" | "ALTRO";
  email: string;
}
interface ApplicationCI extends WithVersion {
  code: string;
  name: string;
  domain_area: string;
  criticality: "ALTA" | "MEDIA" | "BASSA";
}

type Entity = Office | Supplier | Person | ApplicationCI;

interface DeleteResult {
  deleted: boolean;
  deactivated: boolean;
  references: string[];
}

const yesNo = (value: boolean) => (value ? "Sì" : "No");

/** Pulsanti azione comuni a tutte le anagrafiche: modifica, attiva/disattiva, elimina. */
function RowActions<T extends WithVersion>({
  row,
  path,
  canWrite,
  onEdit,
}: {
  row: T;
  path: string;
  canWrite: boolean;
  onEdit: (row: T) => void;
}) {
  const queryClient = useQueryClient();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [result, setResult] = useState<DeleteResult | null>(null);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: [path] });

  const toggleActive = useMutation({
    mutationFn: () =>
      api.patch(`${path}/${row.id}`, { active: !row.active, expected_version: row.version }),
    onSuccess: invalidate,
  });

  const remove = useMutation({
    mutationFn: () =>
      api.delete<DeleteResult>(`${path}/${row.id}`, { ifMatch: `W/"${row.id}-${row.version}"` }),
    onSuccess: async (data) => {
      setResult(data);
      if (data.deleted) setConfirmDelete(false);
      await invalidate();
    },
  });

  if (!canWrite) return null;
  return (
    <div className="flex items-center justify-end gap-1">
      <Button
        variant="plain"
        className="ease-out-soft px-2 py-1 transition-colors duration-fast hover:bg-muted"
        title="Modifica"
        onClick={() => onEdit(row)}
      >
        <Pencil className="size-4" aria-hidden />
      </Button>
      <Button
        variant="plain"
        className="ease-out-soft px-2 py-1 transition-colors duration-fast hover:bg-muted"
        title={row.active ? "Disattiva" : "Riattiva"}
        onClick={() => toggleActive.mutate()}
        disabled={toggleActive.isPending}
      >
        <Power className="size-4" aria-hidden />
      </Button>
      <Button
        variant="plain"
        className="ease-out-soft px-2 py-1 text-danger transition-colors duration-fast hover:bg-danger-subtle"
        title="Elimina"
        onClick={() => {
          setResult(null);
          setConfirmDelete(true);
        }}
      >
        <Trash2 className="size-4" aria-hidden />
      </Button>
      {confirmDelete && (
        <Modal
          open
          onOpenChange={(v) => !v && !remove.isPending && setConfirmDelete(false)}
          title="Elimina record"
          description="Se il record non è referenziato da nulla (progetti, sessioni...) viene eliminato definitivamente; altrimenti viene solo disattivato e lo vedi qui sotto dove è ancora in uso."
        >
          {remove.isError && (
            <p
              role="alert"
              className="mb-3 rounded-lg border border-danger/30 bg-danger-subtle p-3 text-sm text-danger"
            >
              {errorMessage(remove.error)}
            </p>
          )}
          {result && !result.deleted && (
            <p
              role="status"
              className="mb-3 rounded-lg border border-warn/40 bg-warn-subtle p-3 text-sm text-warn"
            >
              Non eliminato: è ancora in uso in {result.references.join(", ")}. È stato disattivato
              al posto dell'eliminazione: i riferimenti storici restano intatti.
            </p>
          )}
          <div className="flex justify-end gap-3">
            <Button
              variant="secondary"
              disabled={remove.isPending}
              onClick={() => setConfirmDelete(false)}
            >
              {result ? "Chiudi" : "Annulla"}
            </Button>
            {!result && (
              <Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>
                {remove.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{" "}
                Elimina
              </Button>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}

function SupplierForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial: Partial<Supplier> | null;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const save = useMutation({
    mutationFn: () =>
      initial?.id
        ? api.patch(`/registry/suppliers/${initial.id}`, {
            name,
            expected_version: initial.version,
          })
        : api.post("/registry/suppliers", { name }),
    onSuccess: onSaved,
  });
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Nome fornitore" required>
        <Input className="w-full" value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      {save.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(save.error)}
        </p>
      )}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={save.isPending}>
          Annulla
        </Button>
        <Button type="submit" variant="primary" disabled={!name.trim() || save.isPending}>
          {save.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Salva
        </Button>
      </div>
    </form>
  );
}

function OfficeForm({
  initial,
  suppliers,
  onSaved,
  onCancel,
}: {
  initial: Partial<Office> | null;
  suppliers: Supplier[];
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<Office["kind"]>(initial?.kind ?? "INTERNO");
  const [supplier, setSupplier] = useState(initial?.supplier ?? "");
  const save = useMutation({
    mutationFn: () => {
      const payload = { name, kind, supplier: kind === "FORNITORE" ? supplier : null };
      return initial?.id
        ? api.patch(`/registry/offices/${initial.id}`, {
            ...payload,
            expected_version: initial.version,
          })
        : api.post("/registry/offices", payload);
    },
    onSuccess: onSaved,
  });
  const invalid = !name.trim() || (kind === "FORNITORE" && !supplier);
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!invalid) save.mutate();
      }}
    >
      <Field label="Nome ufficio Change" required>
        <Input className="w-full" value={name} onChange={(e) => setName(e.target.value)} required />
      </Field>
      <Field label="Tipo" required>
        <Select
          className="w-full"
          value={kind}
          onChange={(e) => setKind(e.target.value as Office["kind"])}
        >
          <option value="INTERNO">Interno</option>
          <option value="FORNITORE">Fornitore</option>
        </Select>
      </Field>
      {kind === "FORNITORE" && (
        <Field
          label="Fornitore"
          required
          description="Obbligatorio per gli uffici di tipo Fornitore."
        >
          <Select
            className="w-full"
            value={supplier}
            onChange={(e) => setSupplier(e.target.value)}
            required
          >
            <option value="">Seleziona...</option>
            {suppliers.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {save.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(save.error)}
        </p>
      )}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={save.isPending}>
          Annulla
        </Button>
        <Button type="submit" variant="primary" disabled={invalid || save.isPending}>
          {save.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Salva
        </Button>
      </div>
    </form>
  );
}

function PersonForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial: Partial<Person> | null;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [fullName, setFullName] = useState(initial?.full_name ?? "");
  const [kind, setKind] = useState<Person["kind"]>(initial?.kind ?? "ARCHITETTO");
  const [email, setEmail] = useState(initial?.email ?? "");
  const save = useMutation({
    mutationFn: () => {
      const payload = { full_name: fullName, kind, email };
      return initial?.id
        ? api.patch(`/registry/persons/${initial.id}`, {
            ...payload,
            expected_version: initial.version,
          })
        : api.post("/registry/persons", payload);
    },
    onSuccess: onSaved,
  });
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="Nome e cognome" required>
        <Input
          className="w-full"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          required
        />
      </Field>
      <Field label="Ruolo" required>
        <Select
          className="w-full"
          value={kind}
          onChange={(e) => setKind(e.target.value as Person["kind"])}
        >
          <option value="PM">PM</option>
          <option value="ARCHITETTO">Architetto</option>
          <option value="ALTRO">Altro</option>
        </Select>
      </Field>
      <Field
        label="Email"
        description="Facoltativa: una Persona non diventa automaticamente un account."
      >
        <Input
          className="w-full"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </Field>
      {save.isError && (
        <p role="alert" className="text-sm text-danger">
          {errorMessage(save.error)}
        </p>
      )}
      <div className="flex justify-end gap-3">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={save.isPending}>
          Annulla
        </Button>
        <Button type="submit" variant="primary" disabled={!fullName.trim() || save.isPending}>
          {save.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Salva
        </Button>
      </div>
    </form>
  );
}

function ApplicationCIForm({
  initial,
  onSaved,
  onCancel,
}: {
  initial: ApplicationCI | null;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();
  const [code, setCode] = useState(initial?.code ?? "");
  const [name, setName] = useState(initial?.name ?? "");
  const [domainArea, setDomainArea] = useState(initial?.domain_area ?? "");
  const [criticality, setCriticality] = useState<"ALTA" | "MEDIA" | "BASSA">(
    initial?.criticality ?? "MEDIA",
  );

  const save = useMutation({
    mutationFn: () => {
      const payload = {
        code: code.trim(),
        name: name.trim(),
        domain_area: domainArea.trim(),
        criticality,
      };
      return initial
        ? api.patch(`/registry/applications/${initial.id}`, {
            ...payload,
            expected_version: initial.version,
          })
        : api.post("/registry/applications", payload);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["/registry/applications"] });
      await queryClient.invalidateQueries({ queryKey: ["applications"] });
      onSaved();
    },
  });

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Codice CI / APM" required>
          <Input
            required
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="Es. APM-001"
          />
        </Field>
        <Field label="Criticità" required>
          <Select
            value={criticality}
            onChange={(e) => setCriticality(e.target.value as "ALTA" | "MEDIA" | "BASSA")}
          >
            <option value="ALTA">Alta</option>
            <option value="MEDIA">Media</option>
            <option value="BASSA">Bassa</option>
          </Select>
        </Field>
      </div>
      <Field label="Nome applicazione" required>
        <Input
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Es. Core Pagamenti"
        />
      </Field>
      <Field label="Ambito / Dominio">
        <Input
          value={domainArea}
          onChange={(e) => setDomainArea(e.target.value)}
          placeholder="Es. Pagamenti"
        />
      </Field>
      {save.isError && <p className="text-sm text-danger">{errorMessage(save.error)}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel} disabled={save.isPending}>
          Annulla
        </Button>
        <Button
          type="submit"
          variant="primary"
          disabled={!code.trim() || !name.trim() || save.isPending}
        >
          {save.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />} Salva
        </Button>
      </div>
    </form>
  );
}

const TABS = [
  { id: "offices", label: "Uffici Change" },
  { id: "suppliers", label: "Fornitori" },
  { id: "persons", label: "Persone" },
  { id: "applications", label: "Applicazioni / CI" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function RegistryPage() {
  const [tab, setTab] = useState<TabId>("offices");
  const [onlyActive, setOnlyActive] = useState(true);
  const [editing, setEditing] = useState<Entity | "new" | null>(null);
  const { session } = useSession();
  const canWrite = canManageRegistry(session);

  const offices = useList<Office>("offices", "/registry/offices", tab === "offices");
  const suppliers = useList<Supplier>("suppliers", "/registry/suppliers", true);
  const persons = useList<Person>("persons", "/registry/persons", tab === "persons");
  const applications = useList<ApplicationCI>(
    "applications",
    "/registry/applications",
    tab === "applications",
  );
  const active = { offices, suppliers, persons, applications }[tab];

  const closeEditor = () => setEditing(null);

  const officeColumns: ColumnDef<Office>[] = [
    { accessorKey: "name", header: "Ufficio Change" },
    { accessorKey: "kind", header: "Tipo" },
    {
      accessorKey: "supplier_name",
      header: "Fornitore",
      cell: (c) => c.getValue<string | null>() ?? "-",
    },
    { accessorKey: "active", header: "Attivo", cell: (c) => yesNo(c.getValue<boolean>()) },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <RowActions
          row={row.original}
          path="/registry/offices"
          canWrite={canWrite}
          onEdit={setEditing}
        />
      ),
    },
  ];
  const supplierColumns: ColumnDef<Supplier>[] = [
    { accessorKey: "name", header: "Fornitore" },
    { accessorKey: "active", header: "Attivo", cell: (c) => yesNo(c.getValue<boolean>()) },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <RowActions
          row={row.original}
          path="/registry/suppliers"
          canWrite={canWrite}
          onEdit={setEditing}
        />
      ),
    },
  ];
  const personColumns: ColumnDef<Person>[] = [
    { accessorKey: "full_name", header: "Nome" },
    { accessorKey: "kind", header: "Ruolo" },
    { accessorKey: "email", header: "Email", cell: (c) => c.getValue<string>() || "-" },
    { accessorKey: "active", header: "Attivo", cell: (c) => yesNo(c.getValue<boolean>()) },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <RowActions
          row={row.original}
          path="/registry/persons"
          canWrite={canWrite}
          onEdit={setEditing}
        />
      ),
    },
  ];
  const applicationColumns: ColumnDef<ApplicationCI>[] = [
    { accessorKey: "code", header: "Codice CI" },
    { accessorKey: "name", header: "Nome" },
    { accessorKey: "domain_area", header: "Ambito", cell: (c) => c.getValue<string>() || "-" },
    { accessorKey: "criticality", header: "Criticità" },
    { accessorKey: "active", header: "Attivo", cell: (c) => yesNo(c.getValue<boolean>()) },
    {
      id: "actions",
      header: "",
      cell: ({ row }) => (
        <RowActions
          row={row.original}
          path="/registry/applications"
          canWrite={canWrite}
          onEdit={setEditing}
        />
      ),
    },
  ];

  const filterActive = <T extends WithVersion>(rows: T[] | undefined) =>
    rows && onlyActive ? rows.filter((r) => r.active) : rows;

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Configurazione"
        title="Anagrafiche"
        description="Uffici Change, fornitori e persone (PM/architetti): ricerca, creazione, modifica, disattivazione/riattivazione ed eliminazione quando il record non è più in uso (registry.manage)."
      />
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <div
          role="tablist"
          aria-label="Anagrafiche"
          className="-mx-1 flex max-w-full gap-1 overflow-x-auto overflow-y-hidden border-b border-border px-1"
        >
          {TABS.map(({ id, label }) => (
            <button
              key={id}
              role="tab"
              type="button"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
              className={`ease-out-soft -mb-px whitespace-nowrap border-b-2 px-4 py-2 text-sm transition-colors duration-fast ${tab === id ? "border-accent font-medium text-accent" : "border-transparent text-muted-foreground hover:text-foreground"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <Input
              type="checkbox"
              checked={onlyActive}
              onChange={(e) => setOnlyActive(e.target.checked)}
            />
            Solo attivi
          </label>
          {canWrite && (
            <Button variant="primary" onClick={() => setEditing("new")}>
              <Plus className="size-4" aria-hidden /> Nuovo
            </Button>
          )}
        </div>
      </div>
      {active.isLoading && <LoadingState />}
      {active.isError && <ErrorState title="Impossibile caricare l'anagrafica" />}
      {tab === "offices" && offices.data && (
        <DataTable
          data={filterActive(offices.data) ?? []}
          columns={officeColumns}
          emptyLabel="Nessun ufficio."
          fitWidth
        />
      )}
      {tab === "suppliers" && suppliers.data && (
        <DataTable
          data={filterActive(suppliers.data) ?? []}
          columns={supplierColumns}
          emptyLabel="Nessun fornitore."
          fitWidth
        />
      )}
      {tab === "persons" && persons.data && (
        <DataTable
          data={filterActive(persons.data) ?? []}
          columns={personColumns}
          emptyLabel="Nessuna persona."
          fitWidth
        />
      )}
      {tab === "applications" && applications.data && (
        <DataTable
          data={filterActive(applications.data) ?? []}
          columns={applicationColumns}
          emptyLabel="Nessuna applicazione / CI."
          fitWidth
        />
      )}
      {editing && tab === "offices" && (
        <Modal
          open
          onOpenChange={(v) => !v && closeEditor()}
          title={editing === "new" ? "Nuovo ufficio Change" : "Modifica ufficio Change"}
        >
          <OfficeForm
            initial={editing === "new" ? null : (editing as Office)}
            suppliers={suppliers.data ?? []}
            onSaved={closeEditor}
            onCancel={closeEditor}
          />
        </Modal>
      )}
      {editing && tab === "suppliers" && (
        <Modal
          open
          onOpenChange={(v) => !v && closeEditor()}
          title={editing === "new" ? "Nuovo fornitore" : "Modifica fornitore"}
        >
          <SupplierForm
            initial={editing === "new" ? null : (editing as Supplier)}
            onSaved={closeEditor}
            onCancel={closeEditor}
          />
        </Modal>
      )}
      {editing && tab === "persons" && (
        <Modal
          open
          onOpenChange={(v) => !v && closeEditor()}
          title={editing === "new" ? "Nuova persona" : "Modifica persona"}
        >
          <PersonForm
            initial={editing === "new" ? null : (editing as Person)}
            onSaved={closeEditor}
            onCancel={closeEditor}
          />
        </Modal>
      )}
      {editing && tab === "applications" && (
        <Modal
          open
          onOpenChange={(v) => !v && closeEditor()}
          title={editing === "new" ? "Nuova applicazione / CI" : "Modifica applicazione / CI"}
        >
          <ApplicationCIForm
            initial={editing === "new" ? null : (editing as ApplicationCI)}
            onSaved={closeEditor}
            onCancel={closeEditor}
          />
        </Modal>
      )}
    </section>
  );
}
