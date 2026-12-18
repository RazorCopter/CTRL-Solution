import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  HardDrive,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Trash2,
  TriangleAlert,
  Undo2,
} from "lucide-react";
import { useState } from "react";

import { Button, Input } from "@/components/Controls";
import { Field } from "@/components/Field";
import { Modal } from "@/components/Modal";
import { ErrorState, LoadingState } from "@/components/UiState";
import { errorMessage } from "@/features/projects/queries";
import { api } from "@/lib/api";

interface DatabaseStatus {
  ok: boolean;
  detail: string;
  engine: string;
  version: string | null;
  database_name: string | null;
  size_bytes: number | null;
  migrations_pending: string[];
  migrations_up_to_date: boolean;
}
interface MediaStatus {
  exists: boolean;
  writable: boolean;
  total_bytes: number | null;
  used_bytes: number | null;
  free_bytes: number | null;
  free_pct: number | null;
}
interface BackupManifest {
  backup_id: string;
  created_at: string;
  status: "READY" | "INCOMPLETO" | "FAILED";
  db_bytes?: number;
  media_bytes?: number;
  db_sha256?: string;
  media_sha256?: string;
  db_present?: boolean;
  media_present?: boolean;
  encrypted: boolean;
  error?: string;
}
interface ImportBatchInfo {
  id: string;
  source_filename: string;
  status: string;
  applied_at: string | null;
  can_rollback: boolean;
  rollback_blockers: string[];
}
interface SystemStatus {
  database: DatabaseStatus;
  media_root: MediaStatus;
  last_backup: BackupManifest | null;
  backups_count: number;
  reports: { snapshots_total: number; files_total: number; files_failed: number };
  last_import_batch: ImportBatchInfo | null;
  environment: { debug: boolean; allow_test_reset: boolean };
}
interface VerifyResult {
  backup_id: string;
  integrity: "INTEGRO" | "NON_INTEGRO" | "INCOMPLETO";
  missing: string[];
}
interface RestorePlan {
  backup_id: string;
  operator_command: string;
  notice: string;
}

const bytesToMb = (n: number | null | undefined) =>
  n == null ? "–" : `${(n / 1_000_000).toFixed(1)} MB`;
const bytesToGb = (n: number | null | undefined) =>
  n == null ? "–" : `${(n / 1_000_000_000).toFixed(1)} GB`;
const formatDateTime = (iso: string | null) => (iso ? new Date(iso).toLocaleString("it-IT") : "–");

function StatCard({
  title,
  icon,
  ok,
  empty,
  children,
}: {
  title: string;
  icon: React.ReactNode;
  ok: boolean;
  /** Testo mostrato al posto della lista quando non c'è ancora nulla da elencare: mai dentro
   * `<dl>` (un `<p>` diretto figlio di `<dl>` non è una struttura valida, rotto per axe/WCAG). */
  empty?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-border bg-card p-5">
      <div className="mb-3 flex items-center gap-2">
        {icon}
        <h3 className="min-w-0 truncate text-sm font-semibold">{title}</h3>
        {ok ? (
          <CheckCircle2 className="ml-auto size-4 text-ok" aria-label="OK" />
        ) : (
          <TriangleAlert className="ml-auto size-4 text-warn" aria-label="Attenzione" />
        )}
      </div>
      {empty ?? (
        <dl className="space-y-1 rounded-lg border border-border bg-sunken p-3 text-sm text-muted-foreground">
          {children}
        </dl>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="min-w-0">{label}</dt>
      <dd className="break-words text-right font-medium text-foreground">{value}</dd>
    </div>
  );
}

/** M5 B2.2 Blocco B: "Database & Backup" — sola visibilità e azioni sicure (backup applicativo,
 * verifica integrità, piano di ripristino). Nessun ripristino o reset è eseguito da qui: resta
 * una procedura CLI operativa (vedi `backend/domain/system_admin.py`), per disegno. */
export function DatabaseBackupPanel() {
  const queryClient = useQueryClient();
  const [verifyResult, setVerifyResult] = useState<VerifyResult | null>(null);
  const [restorePlan, setRestorePlan] = useState<RestorePlan | null>(null);
  const [purgeOpen, setPurgeOpen] = useState(false);
  const [purgeConfirm, setPurgeConfirm] = useState("");
  const [purgeReason, setPurgeReason] = useState("");
  const [purgeResult, setPurgeResult] = useState<{
    deleted_count: number;
    archived_count: number;
  } | null>(null);

  const purgeProjects = useMutation({
    mutationFn: () =>
      api.post<{ deleted_count: number; archived_count: number }>("/system/purge-projects", {
        confirm: purgeConfirm.trim(),
        reason: purgeReason.trim(),
      }),
    onSuccess: async (res) => {
      setPurgeResult(res);
      setPurgeOpen(false);
      setPurgeConfirm("");
      setPurgeReason("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["system-status"] }),
        queryClient.invalidateQueries({ queryKey: ["projects"] }),
        queryClient.invalidateQueries({ queryKey: ["intake"] }),
        queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
    },
  });

  const status = useQuery({
    queryKey: ["system-status"],
    queryFn: () => api.get<SystemStatus>("/system/status"),
  });
  const history = useQuery({
    queryKey: ["system-backups"],
    queryFn: () => api.get<{ results: BackupManifest[] }>("/system/backups"),
  });

  const invalidate = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["system-status"] }),
      queryClient.invalidateQueries({ queryKey: ["system-backups"] }),
    ]);

  const createBackup = useMutation({
    mutationFn: () => api.post<BackupManifest>("/system/backups"),
    onSuccess: invalidate,
  });
  const verify = useMutation({
    mutationFn: (backupId: string) => api.post<VerifyResult>(`/system/backups/${backupId}/verify`),
    onSuccess: (result) => setVerifyResult(result),
  });
  const plan = useMutation({
    mutationFn: (backupId: string) =>
      api.get<RestorePlan>(`/system/backups/${backupId}/restore-plan`),
    onSuccess: (result) => setRestorePlan(result),
  });

  if (status.isLoading) return <LoadingState rows={4} />;
  if (status.isError || !status.data)
    return <ErrorState title="Impossibile caricare lo stato del sistema" />;
  const s = status.data;

  return (
    <div className="space-y-6" data-testid="database-backup-panel">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Database"
          icon={<HardDrive className="size-4" aria-hidden />}
          ok={s.database.ok && s.database.migrations_up_to_date}
        >
          <Row label="Stato" value={s.database.ok ? "Connesso" : "Errore"} />
          <Row
            label="Motore"
            value={s.database.version ? s.database.version.split(" on ")[0] : s.database.engine}
          />
          <Row label="Database" value={s.database.database_name ?? "–"} />
          <Row label="Dimensione" value={bytesToMb(s.database.size_bytes)} />
          <Row
            label="Migrazioni"
            value={
              s.database.migrations_up_to_date
                ? "Tutte applicate"
                : `${s.database.migrations_pending.length} pendenti`
            }
          />
        </StatCard>

        <StatCard
          title="MEDIA_ROOT"
          icon={<HardDrive className="size-4" aria-hidden />}
          ok={s.media_root.exists && s.media_root.writable}
        >
          <Row label="Presente" value={s.media_root.exists ? "Sì" : "No"} />
          <Row label="Scrivibile" value={s.media_root.writable ? "Sì" : "No"} />
          <Row label="Spazio libero" value={bytesToGb(s.media_root.free_bytes)} />
          <Row label="Spazio totale" value={bytesToGb(s.media_root.total_bytes)} />
          <Row
            label="Libero %"
            value={s.media_root.free_pct != null ? `${s.media_root.free_pct}%` : "–"}
          />
        </StatCard>

        <StatCard
          title="Ultimo backup"
          icon={<ShieldCheck className="size-4" aria-hidden />}
          ok={s.last_backup?.status === "READY"}
          empty={
            s.last_backup ? undefined : (
              <p className="text-sm text-muted-foreground">Nessun backup applicativo trovato.</p>
            )
          }
        >
          {s.last_backup && (
            <>
              <Row
                label="ID"
                value={<span className="font-mono text-xs">{s.last_backup.backup_id}</span>}
              />
              <Row label="Data" value={formatDateTime(s.last_backup.created_at)} />
              <Row label="Stato" value={s.last_backup.status} />
              <Row
                label="DB / MEDIA"
                value={`${bytesToMb(s.last_backup.db_bytes)} / ${bytesToMb(s.last_backup.media_bytes)}`}
              />
              <Row label="Disponibili" value={s.backups_count} />
            </>
          )}
        </StatCard>

        <StatCard
          title="Report"
          icon={<ShieldCheck className="size-4" aria-hidden />}
          ok={s.reports.files_failed === 0}
        >
          <Row label="Snapshot" value={s.reports.snapshots_total} />
          <Row label="File" value={s.reports.files_total} />
          <Row label="Falliti (FAILED)" value={s.reports.files_failed} />
        </StatCard>
      </div>

      <div className="rounded-xl border border-border bg-card p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="min-w-0 text-sm font-semibold">
            Backup applicativo{" "}
            <span className="font-normal text-muted-foreground">
              (DB + MEDIA_ROOT + manifest, in chiaro)
            </span>
          </h3>
          <Button
            variant="primary"
            onClick={() => createBackup.mutate()}
            disabled={createBackup.isPending}
          >
            {createBackup.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <ShieldCheck className="size-4" aria-hidden />
            )}
            Crea backup
          </Button>
        </div>
        <p className="mb-4 flex items-start gap-2 rounded-lg border border-warn/40 bg-warn-subtle px-3 py-2.5 text-sm font-medium text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            Questo è il <strong>backup applicativo</strong> (verificabile da qui): non è il{" "}
            <strong>backup operativo cifrato</strong> prodotto da{" "}
            <code className="rounded bg-background px-1 py-0.5 font-mono text-xs">
              deploy/scripts/backup.sh
            </code>{" "}
            (M5 B2), che richiede la chiave dell'operatore e non entra mai in questo container.
          </span>
        </p>
        {createBackup.isSuccess && createBackup.data.status === "READY" && (
          <div
            role="status"
            className="mb-3 rounded-lg border border-ok/30 bg-ok-subtle p-3 text-sm text-ok"
          >
            <strong>READY</strong> · {createBackup.data.backup_id} · DB{" "}
            {createBackup.data.db_sha256?.slice(0, 12)}… · MEDIA{" "}
            {createBackup.data.media_sha256?.slice(0, 12)}…
          </div>
        )}
        {createBackup.isError && (
          <p
            role="alert"
            className="mb-3 rounded-lg border border-danger/30 bg-danger-subtle p-3 text-sm text-danger"
          >
            {errorMessage(createBackup.error)}
          </p>
        )}

        <h4 className="mb-2 text-xs font-semibold uppercase tracking-widest text-muted-foreground">
          Storico
        </h4>
        {history.isLoading && <LoadingState rows={2} />}
        {history.data && history.data.results.length === 0 && (
          <p className="text-sm text-muted-foreground">Nessun backup.</p>
        )}
        {history.data && history.data.results.length > 0 && (
          <div
            className="overflow-auto rounded-lg border border-border"
            role="region"
            aria-label="Storico dei backup applicativi"
            tabIndex={0}
          >
            <table className="w-full min-w-[46rem] text-sm">
              <thead className="bg-muted text-left text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-3 py-2">ID</th>
                  <th className="px-3 py-2">Data</th>
                  <th className="px-3 py-2">Stato</th>
                  <th className="px-3 py-2">DB</th>
                  <th className="px-3 py-2">MEDIA</th>
                  <th className="px-3 py-2">Cifrato</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {history.data.results.map((b) => (
                  <tr key={b.backup_id} className="border-t border-border">
                    <td className="px-3 py-2 font-mono text-xs">{b.backup_id}</td>
                    <td className="px-3 py-2">{formatDateTime(b.created_at)}</td>
                    <td className="px-3 py-2">{b.status}</td>
                    <td className="px-3 py-2">{b.db_present ? "presente" : "assente"}</td>
                    <td className="px-3 py-2">{b.media_present ? "presente" : "assente"}</td>
                    <td className="px-3 py-2">{b.encrypted ? "Sì" : "No (applicativo)"}</td>
                    <td className="px-3 py-2 text-right">
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="secondary"
                          className="px-2 py-1 text-xs"
                          onClick={() => verify.mutate(b.backup_id)}
                          disabled={verify.isPending}
                        >
                          Verifica integrità
                        </Button>
                        <Button
                          variant="secondary"
                          className="border-accent/40 bg-accent-subtle px-2 py-1 text-xs text-accent hover:bg-accent-subtle/70"
                          onClick={() => plan.mutate(b.backup_id)}
                        >
                          Prepara ripristino
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {verifyResult && (
          <div
            role="status"
            className={`mt-3 rounded-lg p-3 text-sm ${verifyResult.integrity === "INTEGRO" ? "border border-ok/30 bg-ok-subtle text-ok" : "border border-danger/30 bg-danger-subtle text-danger"}`}
          >
            Verifica {verifyResult.backup_id}: <strong>{verifyResult.integrity}</strong>
            {verifyResult.missing.length > 0 && ` · mancanti: ${verifyResult.missing.join(", ")}`}
          </div>
        )}

        {restorePlan && (
          <div className="mt-3 space-y-2 rounded-lg border border-accent/30 bg-accent-subtle p-3 text-sm">
            <p className="font-semibold text-accent">
              Piano di ripristino · {restorePlan.backup_id}
            </p>
            <p className="text-muted-foreground">{restorePlan.notice}</p>
            <pre className="overflow-x-auto rounded border border-border bg-background p-2 font-mono text-xs">
              {restorePlan.operator_command}
            </pre>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-border bg-card p-5">
        <h3 className="mb-3 text-sm font-semibold">Import</h3>
        {s.last_import_batch ? (
          <div className="space-y-1 text-sm">
            <dl className="space-y-1 rounded-lg border border-border bg-sunken p-3">
              <Row label="File" value={s.last_import_batch.source_filename} />
              <Row label="Stato" value={s.last_import_batch.status} />
              <Row label="Applicato il" value={formatDateTime(s.last_import_batch.applied_at)} />
              <Row
                label="Rollback (Annulla ultimo import)"
                value={
                  s.last_import_batch.can_rollback ? (
                    <span className="inline-flex items-center gap-1 text-ok">
                      <Undo2 className="size-3" aria-hidden /> Disponibile
                    </span>
                  ) : (
                    <span title={s.last_import_batch.rollback_blockers.join("; ")}>
                      Non disponibile
                      {s.last_import_batch.rollback_blockers.length > 0 && " (vedi motivo)"}
                    </span>
                  )
                }
              />
            </dl>
            {!s.last_import_batch.can_rollback &&
              s.last_import_batch.rollback_blockers.length > 0 && (
                <p className="text-xs text-muted-foreground">
                  {s.last_import_batch.rollback_blockers.join("; ")}
                </p>
              )}
            <p className="pt-2 text-xs text-muted-foreground">
              Per eseguire il rollback vai in <strong>Import</strong>: questa funzione non è
              duplicata qui.
            </p>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Nessun import eseguito.</p>
        )}
      </div>

      <div className="rounded-xl border border-danger/30 bg-danger-subtle p-5">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-danger">
            <RotateCcw className="size-4 shrink-0" aria-hidden /> Reset ambiente
          </h3>
          <Button variant="danger" onClick={() => setPurgeOpen(true)}>
            <Trash2 className="size-4" aria-hidden /> Elimina tutti i progetti
          </Button>
        </div>
        {purgeResult && (
          <p className="mb-2 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-sm text-ok">
            Operazione completata: <strong>{purgeResult.deleted_count}</strong> progetti eliminati
            {purgeResult.archived_count > 0
              ? `, ${purgeResult.archived_count} archiviati perché protetti da report PDF immutabili`
              : ""}
            .
          </p>
        )}
        {s.environment.allow_test_reset ? (
          <p className="text-sm font-medium text-danger">
            Reset disponibile tramite procedura operativa (non eseguibile da questa pagina):
          </p>
        ) : (
          <p className="text-sm font-medium text-danger">
            Il reset completo non è disponibile in questo ambiente.
          </p>
        )}
        {s.environment.allow_test_reset && (
          <pre className="mt-2 overflow-x-auto rounded border border-danger/30 bg-background p-2 font-mono text-xs">
            python manage.py reset_test_environment --confirm {s.database.database_name}
          </pre>
        )}
        <p className="mt-2 text-xs text-muted-foreground">
          Usa <strong>Elimina tutti i progetti</strong> per svuotare i progetti senza report PDF
          immutabili (quelli con report vengono archiviati). Il reset completo del DB resta eseguito
          dall&apos;operatore sull&apos;host.
        </p>
      </div>

      {purgeOpen && (
        <Modal
          open
          onOpenChange={(v) => !v && !purgeProjects.isPending && setPurgeOpen(false)}
          title="Elimina tutti i progetti (azione irreversibile)"
          description="Tutti i progetti senza report PDF generati verranno eliminati definitivamente dal database."
        >
          <div className="space-y-4">
            <Field label='Digita "ELIMINA TUTTI I PROGETTI" per confermare' required>
              <Input
                value={purgeConfirm}
                onChange={(e) => setPurgeConfirm(e.target.value)}
                placeholder="ELIMINA TUTTI I PROGETTI"
              />
            </Field>
            <Field label="Motivo (min. 5 caratteri)" required>
              <Input
                value={purgeReason}
                onChange={(e) => setPurgeReason(e.target.value)}
                placeholder="Es. Re-import completo dal nuovo Excel Distinta"
              />
            </Field>
            {purgeProjects.isError && (
              <p role="alert" className="text-sm text-danger">
                {errorMessage(purgeProjects.error)}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                variant="secondary"
                disabled={purgeProjects.isPending}
                onClick={() => setPurgeOpen(false)}
              >
                Annulla
              </Button>
              <Button
                variant="danger"
                disabled={
                  purgeProjects.isPending ||
                  purgeConfirm.trim().toUpperCase() !== "ELIMINA TUTTI I PROGETTI" ||
                  purgeReason.trim().length < 5
                }
                onClick={() => purgeProjects.mutate()}
              >
                {purgeProjects.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}
                Conferma eliminazione
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
