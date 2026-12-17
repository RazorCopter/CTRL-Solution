import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { StatusBadge } from "@/components/StatusBadge";
import { ErrorState, LoadingState } from "@/components/UiState";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/dates";

import type { DashboardFilters } from "./filters";
import { Panel, Tile } from "./ui";

interface LifecycleDashboardData {
  applied: { as_of: string; from: string; office: string | null };
  summary: {
    total_projects: number;
    intake_pending: number;
    debts_open_total: number;
    debts_overdue: number;
    raid_open_total: number;
    raid_overdue: number;
    derogations_open_total: number;
    derogations_overdue: number;
    effort_planned_hours: string;
    effort_actual_hours: string;
  };
  pipeline: {
    phase: string;
    label: string;
    count: number;
    projects: {
      id: string;
      code: string;
      name: string;
      status: string;
      triage_status: string;
      office: string | null;
      golive_planned_date: string | null;
    }[];
  }[];
  deadlines: {
    debts: {
      total: number;
      overdue: number;
      soon_30: number;
      by_origin: Record<string, number>;
      items: {
        id: string;
        project_id: string;
        project_code: string;
        origin_kind: string;
        origin_label: string;
        due_date: string | null;
        overdue: boolean;
      }[];
    };
    raid: {
      total: number;
      overdue: number;
      soon_30: number;
    };
    derogations: {
      total: number;
      overdue: number;
      soon_30: number;
    };
  };
  effort_aggregate: {
    planned_hours_total: string;
    actual_hours_total: string;
    by_activity: {
      activity: string;
      label: string;
      planned_hours: string;
      actual_hours: string;
    }[];
  };
  team_workload: {
    note: string;
    members: {
      user_id: number;
      name: string;
      hours_period: string;
      projects_assigned: number;
      projects_owned: number;
    }[];
  } | null;
}

export function LifecyclePipelinePanel({ filters }: { filters: DashboardFilters }) {
  const params = new URLSearchParams();
  if (filters.asOf) params.set("as_of", filters.asOf);
  if (filters.preset) params.set("preset", filters.preset);
  if (filters.from) params.set("from", filters.from);
  if (filters.office?.length) params.set("office", filters.office[0]!);
  const qs = params.toString();

  const query = useQuery({
    queryKey: ["kpi-lifecycle", qs],
    queryFn: () => api.get<LifecycleDashboardData>(`/kpi/lifecycle${qs ? `?${qs}` : ""}`),
  });

  if (query.isLoading) return <LoadingState rows={6} />;
  if (query.isError || !query.data)
    return <ErrorState title="Impossibile caricare la pipeline ciclo di vita" />;

  const d = query.data;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile
          testId="lc-tile-projects"
          label="Progetti in portafoglio"
          help="Progetti non archiviati distribuiti sulle 7 fasi del ciclo di vita."
          value={String(d.summary.total_projects)}
          sub={`${d.summary.intake_pending} in attesa triage`}
        />
        <Tile
          testId="lc-tile-debts"
          label="Debiti aperti (tutte le origini)"
          help="Include debiti da controllo, ADR, deroghe e aperture manuali."
          value={String(d.summary.debts_open_total)}
          sub={`${d.summary.debts_overdue} scaduti`}
          tone={d.summary.debts_overdue > 0 ? "danger" : "neutral"}
        />
        <Tile
          testId="lc-tile-raid"
          label="RAID & Deroghe aperte"
          help="Rischi, azioni, issue, dipendenze e deroghe agli standard non ancora chiusi."
          value={String(d.summary.raid_open_total + d.summary.derogations_open_total)}
          sub={`${d.summary.raid_overdue + d.summary.derogations_overdue} scaduti`}
          tone={d.summary.raid_overdue + d.summary.derogations_overdue > 0 ? "warn" : "neutral"}
        />
        <Tile
          testId="lc-tile-effort"
          label="Effort periodo (consuntivo)"
          help="Ore consuntivate nel periodo rispetto alle stime pianificate."
          value={`${d.summary.effort_actual_hours} h`}
          sub={`su ${d.summary.effort_planned_hours} h stimate`}
        />
      </div>

      <Panel title="Pipeline progetti per fase">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          {d.pipeline.map((col) => (
            <div key={col.phase} className="rounded-xl border border-border bg-background p-3">
              <div className="flex items-center justify-between border-b border-border pb-2">
                <span className="text-xs font-semibold uppercase tracking-wide">{col.label}</span>
                <span className="rounded-full bg-muted px-2 py-0.5 font-mono text-xs">
                  {col.count}
                </span>
              </div>
              <ul className="mt-2 space-y-1.5 text-xs">
                {col.projects.length === 0 ? (
                  <li className="text-muted-foreground">Nessun progetto</li>
                ) : (
                  col.projects.slice(0, 6).map((p) => (
                    <li key={p.id} className="truncate">
                      <Link to={`/progetti/${p.id}`} className="hover:underline">
                        <span className="font-mono text-accent">{p.code}</span> {p.name}
                      </Link>
                    </li>
                  ))
                )}
              </ul>
            </div>
          ))}
        </div>
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Effort aggregato per attività">
          <table className="w-full text-sm">
            <thead className="border-b border-border text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="py-1.5">Attività</th>
                <th className="py-1.5 text-right">Stima</th>
                <th className="py-1.5 text-right">Consuntivo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {d.effort_aggregate.by_activity.map((row) => (
                <tr key={row.activity}>
                  <td className="py-1.5 font-medium">{row.label}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">
                    {row.planned_hours} h
                  </td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{row.actual_hours} h</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel title="Prossime scadenze debiti (multi-origine)">
          {d.deadlines.debts.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nessun debito aperto.</p>
          ) : (
            <ul className="divide-y divide-border text-sm">
              {d.deadlines.debts.items.slice(0, 8).map((item) => (
                <li key={item.id} className="flex items-center justify-between gap-2 py-2">
                  <div className="min-w-0 truncate">
                    <Link
                      to={`/progetti/${item.project_id}`}
                      className="font-mono text-xs text-accent hover:underline"
                    >
                      {item.project_code}
                    </Link>{" "}
                    <StatusBadge status={item.origin_kind} />{" "}
                    <span className="text-xs text-muted-foreground">{item.origin_label}</span>
                  </div>
                  <span
                    className={
                      item.overdue
                        ? "shrink-0 font-mono text-xs font-semibold text-danger"
                        : "shrink-0 font-mono text-xs text-muted-foreground"
                    }
                  >
                    {formatDate(item.due_date)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      {d.team_workload && (
        <Panel title="Carico team (solo Lead / Admin)">
          <p className="mb-3 text-xs text-muted-foreground">{d.team_workload.note}</p>
          <table className="w-full text-sm">
            <thead className="border-b border-border text-left text-xs uppercase text-muted-foreground">
              <tr>
                <th className="py-1.5">Persona</th>
                <th className="py-1.5 text-right">Progetti in presidio</th>
                <th className="py-1.5 text-right">Owner</th>
                <th className="py-1.5 text-right">Ore periodo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {d.team_workload.members.map((m) => (
                <tr key={m.user_id}>
                  <td className="py-1.5 font-medium">{m.name}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">
                    {m.projects_assigned}
                  </td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{m.projects_owned}</td>
                  <td className="py-1.5 text-right font-mono tabular-nums">{m.hours_period} h</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  );
}
