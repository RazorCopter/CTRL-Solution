import * as Tabs from "@radix-ui/react-tabs";
import { ArrowLeft, Building2, CheckCircle2, Database, Pencil, UserRound, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { DownloadLink } from "@/components/DownloadLink";
import { Hint } from "@/components/Hint";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorState, LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import { ProjectReportButton } from "@/features/reports/ReportButtons";
import { formatDate } from "@/lib/dates";
import { canDeleteProjects, canGenerateReports } from "@/lib/permissions";
import { PROJECT_TYPE_LABEL } from "@/lib/sessions";
import { cn } from "@/lib/utils";

import { ClosureTab } from "./ClosureTab";
import { DeliverablesTab } from "./DeliverablesTab";
import { EffortTab } from "./EffortTab";
import { MatrixTab } from "./MatrixTab";
import { OverviewTab } from "./OverviewTab";
import { ProjectAdminActions } from "./ProjectAdminActions";
import { ProjectRemediationCard } from "./ProjectRemediationCard";
import { useProject } from "./queries";
import { RaidAndMinutesTab } from "./RaidAndMinutesTab";
import { SessionsTab } from "./SessionsTab";
import { ProjectGovernanceTab } from "./ProjectGovernanceTab";
import { ProjectLifecycleBar } from "./LifecyclePanel";
import { TimelineTab } from "./TimelineTab";
import { IaaGauge, NextVerificationChip } from "./ui";

const TABS = [
  { value: "panoramica", label: "Panoramica" },
  { value: "matrice", label: "Matrice" },
  { value: "sessioni", label: "Sessioni" },
  { value: "deliverable", label: "Deliverable & ADR" },
  { value: "raid", label: "RAID & Verbali" },
  { value: "governance", label: "Debiti & Board" },
  { value: "effort", label: "Effort" },
  { value: "timeline", label: "Timeline" },
  { value: "chiusura", label: "Chiusura" },
] as const;

interface FlashState {
  created?: boolean;
  saved?: boolean;
  remediated?: boolean;
  executed?: { seq: number; nextDate: string | null };
}

export function ProjectDetailPage() {
  const { projectId } = useParams();
  const [search, setSearch] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const project = useProject(projectId);
  const { session } = useSession();
  const [flash, setFlash] = useState<FlashState | null>(
    () => (location.state as FlashState | null) ?? null,
  );

  // il messaggio di esito dura una visita: si toglie dallo stato della history
  useEffect(() => {
    if (location.state)
      navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
  }, [location.pathname, location.search, location.state, navigate]);

  const requested = search.get("tab");
  const tab = TABS.some((t) => t.value === requested) ? (requested as string) : "panoramica";

  if (project.isLoading) return <LoadingState rows={8} />;
  if (project.isError || !project.data)
    return (
      <ErrorState
        title="Impossibile caricare il progetto"
        action={
          <Link to="/progetti" className="text-sm text-accent underline">
            Torna ai progetti
          </Link>
        }
      />
    );
  const p = project.data;

  return (
    <section className="space-y-6">
      <Link
        to="/progetti"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden /> Progetti
      </Link>

      {flash && (
        <div
          role="status"
          data-testid="flash"
          className="flex items-start gap-3 rounded-xl border border-ok/30 bg-ok-subtle p-4 text-sm text-ok"
        >
          <CheckCircle2 className="mt-0.5 size-5 shrink-0" aria-hidden />
          <div className="flex-1">
            {flash.created && (
              <>
                <strong>Progetto {p.code} censito.</strong> La prima verifica è pianificata per il{" "}
                {formatDate(p.next_verification.date)}: la trovi nella tab Sessioni.
              </>
            )}
            {flash.saved && <strong>Modifiche salvate.</strong>}
            {flash.remediated && (
              <strong>Bonifica completata: informazioni obbligatorie aggiornate.</strong>
            )}
            {flash.executed && (
              <>
                <strong>Sessione #{flash.executed.seq} eseguita.</strong>{" "}
                {flash.executed.nextDate
                  ? `Prossima verifica pianificata per il ${formatDate(flash.executed.nextDate)}, con gli esiti copiati dalla sessione appena chiusa.`
                  : ""}
              </>
            )}
          </div>
          <button
            type="button"
            aria-label="Chiudi messaggio"
            className="rounded p-1 hover:bg-ok/10"
            onClick={() => setFlash(null)}
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
      )}

      <header className="rounded-2xl border border-border bg-card p-6 shadow-subtle">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div className="min-w-0 max-w-3xl">
            <p className="font-mono text-xs font-semibold tracking-wider text-accent">{p.code}</p>
            <h1 className="mt-1 break-words text-3xl font-semibold tracking-tight">{p.name}</h1>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <StatusBadge status={p.status} />
              {p.lifecycle_phase && <StatusBadge status={p.lifecycle_phase} />}
              {p.archived && (
                <Hint
                  side="right"
                  content={
                    p.archived_reason ||
                    "Archiviato: fuori dalle viste operative e dai KPI correnti."
                  }
                >
                  <span
                    tabIndex={0}
                    data-testid="archived-badge"
                    className="inline-flex items-center gap-1 rounded-full border border-warn/30 bg-warn-subtle px-2 py-0.5 text-xs font-medium text-warn"
                  >
                    Archiviato
                  </span>
                </Hint>
              )}
              {p.type && (
                <span className="rounded-full border border-border px-2 py-0.5 text-xs text-muted-foreground">
                  {PROJECT_TYPE_LABEL[p.type] ?? p.type}
                </span>
              )}
              {p.managed_in_app && (
                <Hint
                  side="right"
                  content={
                    p.legacy_sheet_name
                      ? "Importato dall'Excel e poi modificato in app: il re-import non aggiorna più questo progetto (IL-012)."
                      : "Censito in app."
                  }
                >
                  <span
                    tabIndex={0}
                    data-testid="managed-badge"
                    className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent-subtle px-2 py-0.5 text-xs font-medium text-accent"
                  >
                    <Database className="size-3" aria-hidden /> Gestito in app
                  </span>
                </Hint>
              )}
            </div>
            <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
              <div className="flex items-center gap-1.5">
                <Building2 className="size-4" aria-hidden />
                <dt className="sr-only">Ufficio Change</dt>
                <dd>{p.change_office_name ?? "Ufficio da completare"}</dd>
              </div>
              <div className="flex items-center gap-1.5">
                <UserRound className="size-4" aria-hidden />
                <dt>PM</dt>
                <dd className={cn(!p.pm_name && "text-warn")}>{p.pm_name ?? "da completare"}</dd>
              </div>
              <div className="flex items-center gap-1.5">
                <UserRound className="size-4" aria-hidden />
                <dt>Architetto</dt>
                <dd>{p.owner_name ?? "–"}</dd>
              </div>
            </dl>
          </div>
          {/* Indicatore e stato in alto, azioni raggruppate su una riga: impilate in verticale
              allungavano l'intestazione lasciando un vuoto al centro della scheda. */}
          <div className="flex flex-col items-end gap-3">
            <IaaGauge value={p.iaa} />
            <NextVerificationChip value={p.next_verification} side="left" />
            <div className="flex flex-wrap items-center justify-end gap-2">
              <DownloadLink path={`/projects/${p.id}/export`}>Esporta Excel</DownloadLink>
              {canGenerateReports(session) && <ProjectReportButton project={p} />}
              {p.can_edit && p.status !== "CHIUSO" && (
                <Link
                  to={`/progetti/${p.id}/modifica`}
                  className="inline-flex min-h-9 items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm font-medium transition-colors duration-fast hover:bg-muted"
                >
                  <Pencil className="size-4" aria-hidden /> Modifica
                </Link>
              )}
              {canDeleteProjects(session) && <ProjectAdminActions project={p} />}
            </div>
          </div>
        </div>
      </header>

      <ProjectRemediationCard project={p} onSuccess={() => setFlash({ remediated: true })} />

      <ProjectLifecycleBar project={p} />

      <Tabs.Root
        value={tab}
        onValueChange={(value) => setSearch({ tab: value }, { replace: true })}
      >
        <Tabs.List
          aria-label="Sezioni del progetto"
          className="mb-6 flex gap-1 border-b border-border"
        >
          {TABS.map((t) => (
            <Tabs.Trigger
              key={t.value}
              value={t.value}
              className={cn(
                "-mb-px border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground",
                "data-[state=active]:border-accent data-[state=active]:text-foreground",
              )}
            >
              {t.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>
        <Tabs.Content value="panoramica" className="focus-visible:outline-none">
          <OverviewTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="matrice" className="focus-visible:outline-none">
          <MatrixTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="sessioni" className="focus-visible:outline-none">
          <SessionsTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="deliverable" className="focus-visible:outline-none">
          <DeliverablesTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="raid" className="focus-visible:outline-none">
          <RaidAndMinutesTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="chiusura" className="focus-visible:outline-none">
          <ClosureTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="governance" className="focus-visible:outline-none">
          <ProjectGovernanceTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="effort" className="focus-visible:outline-none">
          <EffortTab project={p} />
        </Tabs.Content>
        <Tabs.Content value="timeline" className="focus-visible:outline-none">
          <TimelineTab project={p} />
        </Tabs.Content>
      </Tabs.Root>
    </section>
  );
}
