import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight, TriangleAlert } from "lucide-react";

import { PageHeader } from "@/components/PageHeader";
import { ErrorState, LoadingState } from "@/components/UiState";
import { useSession } from "@/features/auth/session";
import { OutcomeBadge } from "@/features/projects/ui";
import { formatDate } from "@/lib/dates";
import { canGenerateReports, canRunImports } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import { useList } from "@/lib/useList";

import { Breakdowns } from "./Breakdowns";
import { CriticalControls } from "./CriticalControls";
import { filtersFromSearch, filtersToSearch, type DashboardFilters } from "./filters";
import { FiltersBar } from "./FiltersBar";
import { Heatmap } from "./Heatmap";
import { LifecyclePipelinePanel } from "./LifecyclePipelinePanel";
import { useDashboard } from "./queries";
import { RankingTable } from "./RankingTable";
import { AgingPanel, DebtsBoardPanel, EffortPanel } from "./SmallPanels";
import { TrendChart } from "./TrendChart";
import type { Dashboard } from "./types";
import { formatPp, pct } from "./fmt";
import { PortfolioReportButton } from "@/features/reports/ReportButtons";

import { HeroKpi, MiniBar, Panel, ReadinessChip, Tile, TileWarning } from "./ui";

type Drill = "blocking" | "risk" | "coverage" | null;

function DrillPanel({ drill, data }: { drill: Exclude<Drill, null>; data: Dashboard }) {
  const ids = Object.fromEntries(data.ranking.map((r) => [r.code, r.id]));
  if (drill === "blocking")
    return (
      <Panel title="Dettaglio BLOCCANTI aperti" id="drill">
        {data.blocking_detail.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nessun bloccante aperto.</p>
        ) : (
          <table className="w-full text-sm" data-testid="drill-blocking">
            <caption className="sr-only">Bloccanti aperti per progetto e controllo</caption>
            <thead className="text-left text-xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th scope="col" className="py-1.5">
                  Progetto
                </th>
                <th scope="col" className="py-1.5">
                  Controllo
                </th>
                <th scope="col" className="py-1.5">
                  Esito
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.blocking_detail.map((b) => (
                <tr key={`${b.project}-${b.code}`}>
                  <td className="py-1.5">
                    <Link className="hover:underline" to={`/progetti/${b.project_id}`}>
                      <span className="font-mono text-xs">{b.project}</span> {b.name}
                    </Link>
                  </td>
                  <td className="py-1.5 font-mono font-semibold">{b.code}</td>
                  <td className="py-1.5">
                    <OutcomeBadge outcome={b.outcome} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    );
  if (drill === "risk")
    return (
      <Panel title="Readiness go-live" id="drill">
        <ul className="divide-y divide-border text-sm" data-testid="drill-risk">
          {data.ranking
            .filter((r) => r.readiness.state !== "VERDE")
            .map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-2">
                <ReadinessChip state={r.readiness.state} />
                <Link className="hover:underline" to={`/progetti/${r.id}`}>
                  <span className="font-mono text-xs">{r.code}</span> {r.name}
                </Link>
                <span className="text-xs text-muted-foreground">
                  {r.readiness.reasons.join(" · ")}
                </span>
              </li>
            ))}
        </ul>
        {data.cards.at_risk.without_golive > 0 && (
          <p className="mt-3 text-xs text-muted-foreground">
            La data di go-live si compila da «Modifica» nel progetto.
          </p>
        )}
      </Panel>
    );
  return (
    <Panel title="Progetti senza prossima verifica" id="drill">
      {data.cards.coverage.without_next_verification.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Tutti i progetti attivi hanno una prossima verifica.
        </p>
      ) : (
        <>
          <ul className="flex flex-wrap gap-2 text-sm" data-testid="drill-coverage">
            {data.cards.coverage.without_next_verification.map((code) => (
              <li key={code}>
                <Link
                  className="rounded-full border border-border px-2.5 py-1 font-mono text-xs hover:bg-muted"
                  to={ids[code] ? `/progetti/${ids[code]}?tab=sessioni` : "/progetti"}
                >
                  {code}
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-muted-foreground">
            Da{" "}
            <Link className="text-accent hover:underline" to="/progetti">
              Progetti
            </Link>{" "}
            l&apos;azione «Pianifica verifiche» le crea in blocco.
          </p>
        </>
      )}
    </Panel>
  );
}

/** Dashboard KPI di portafoglio (Discovery §5.5-A). Tutti i valori arrivano dal backend. */
export function HomePage() {
  const { session } = useSession();
  const [search, setSearch] = useSearchParams();
  const filters = useMemo(() => filtersFromSearch(search), [search]);
  const [drill, setDrill] = useState<Drill>(null);
  const [viewMode, setViewMode] = useState<"kpi" | "pipeline">("kpi");
  const dashboard = useDashboard(filters);
  const anomalies = useList<{ id: string; decision: string; requires_decision?: boolean }>(
    "anomalies",
    "/imports/anomalies",
    canRunImports(session),
  );
  // le anomalie solo informative (INFO senza correzione proposta) non richiedono decisione
  const pending = anomalies.data?.filter(
    (a) => a.decision === "" && a.requires_decision !== false,
  ).length;

  const onFilters = (next: DashboardFilters) => setSearch(filtersToSearch(next), { replace: true });
  const data = dashboard.data;
  const names = useMemo(
    () => Object.fromEntries((data?.ranking ?? []).map((r) => [r.code, r.name])),
    [data],
  );
  const toggle = (value: Exclude<Drill, null>) => setDrill((cur) => (cur === value ? null : value));

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Panoramica"
        title="Aderenza architetturale"
        description={
          data
            ? `Situazione al ${formatDate(data.as_of)} · trend e flussi dal ${formatDate(data.from)}. Gli indicatori di stato fotografano la data di riferimento.`
            : "Indicatori di portafoglio."
        }
        actions={
          canGenerateReports(session) && <PortfolioReportButton filters={filters} data={data} />
        }
      />

      {/* Callout operativo, non un KPI: è un'azione da fare, non una misura da leggere. */}
      {pending !== undefined && pending > 0 && (
        <Link
          to="/import"
          data-testid="anomalies-callout"
          className="flex items-center gap-3 rounded-lg border border-warn/40 bg-warn-subtle px-4 py-2.5 text-sm text-warn transition-colors duration-fast hover:border-warn/70"
        >
          <TriangleAlert className="size-4 shrink-0" aria-hidden />
          <span className="min-w-0 flex-1">
            <strong className="font-semibold tabular-nums">{pending}</strong>{" "}
            {pending === 1 ? "anomalia di import da decidere" : "anomalie di import da decidere"}
          </span>
          <span className="inline-flex shrink-0 items-center gap-0.5 font-medium">
            Apri Import <ChevronRight className="size-4" aria-hidden />
          </span>
        </Link>
      )}

      <FiltersBar filters={filters} options={data?.options} onChange={onFilters} />

      <div role="tablist" aria-label="Vista panoramica" className="flex gap-2">
        <button
          role="tab"
          type="button"
          aria-selected={viewMode === "kpi"}
          onClick={() => setViewMode("kpi")}
          className={cn(
            "rounded-full border px-3.5 py-1.5 text-xs font-medium transition-colors",
            viewMode === "kpi"
              ? "border-accent bg-accent-subtle text-accent"
              : "border-border bg-card text-muted-foreground hover:text-foreground",
          )}
        >
          Controlli KPI
        </button>
        <button
          role="tab"
          type="button"
          aria-selected={viewMode === "pipeline"}
          onClick={() => setViewMode("pipeline")}
          className={cn(
            "rounded-full border px-3.5 py-1.5 text-xs font-medium transition-colors",
            viewMode === "pipeline"
              ? "border-accent bg-accent-subtle text-accent"
              : "border-border bg-card text-muted-foreground hover:text-foreground",
          )}
        >
          Pipeline & Carico
        </button>
      </div>

      {viewMode === "pipeline" && <LifecyclePipelinePanel filters={filters} />}

      {viewMode === "kpi" && dashboard.isError && !data && (
        <ErrorState title="Dati KPI non disponibili" detail="Controlla i filtri e riprova." />
      )}
      {viewMode === "kpi" && dashboard.isLoading && <LoadingState rows={6} />}
      {viewMode === "kpi" && data && (
        <div
          className={cn("space-y-6 transition-opacity", dashboard.isFetching && "opacity-60")}
          aria-busy={dashboard.isFetching}
        >
          {/*
            Griglia asimmetrica: l'IAA banca occupa una colonna propria e due righe (valore
            dominante + sparkline), i cinque KPI compatti stanno in tre colonne accanto. Così
            l'ordine di lettura è «come va» → «cosa richiede attenzione» → «dove approfondire»,
            e nessun avviso impone la propria altezza a tutta la riga.
          */}
          <div
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-[minmax(19rem,1.05fr)_repeat(3,minmax(0,1fr))]"
            data-testid="tiles"
          >
            <div className="sm:col-span-2 lg:col-span-3 xl:col-span-1 xl:row-span-2">
              <HeroKpi
                testId="tile-iaa"
                label="IAA banca"
                help={`Media semplice degli IAA di progetto: Conformi / (controlli − N.A.) sull'ultima sessione eseguita. Pooled (tutti i controlli insieme): ${pct(data.cards.iaa_banca.pooled)}. «Da revisionare» vale come non conforme.`}
                value={pct(data.cards.iaa_banca.value)}
                delta={formatPp(data.cards.iaa_banca.delta_pp)}
                periodLabel="vs 30 giorni prima"
                trend={data.trend}
                footnotes={[
                  {
                    label: `Ponderato ${data.applied.weight_blocking}/${data.applied.weight_non_blocking}`,
                    value: pct(data.cards.iaa_weighted_banca),
                  },
                  { label: "Valutato al", value: pct(data.cards.completeness_banca, 0) },
                ]}
              />
            </div>

            <Tile
              testId="tile-projects"
              label="Progetti"
              help="Progetti nel perimetro dei filtri (default: attivi, in chiusura, sospesi)."
              value={data.cards.projects.total}
              sub={
                data.cards.projects.without_sessions > 0
                  ? `${data.cards.projects.without_sessions} senza sessioni eseguite`
                  : "tutti con almeno una sessione"
              }
            />
            <Tile
              testId="tile-blocking"
              label="BLOCCANTI aperti"
              help="Controlli BLOCCANTI il cui ultimo esito non è Conforme né N.A.: Non conformi + Da revisionare."
              value={data.cards.blocking.total}
              tone={data.cards.blocking.total > 0 ? "warn" : "ok"}
              sub={
                // I due conteggi in grassetto rendono immediata la distinzione NC/DR, ma la
                // frase resta quella di prima: il numero di progetti coinvolti è informazione,
                // non ornamento, e non va perso.
                <>
                  di cui{" "}
                  <strong className="font-semibold tabular-nums text-foreground">
                    {data.cards.blocking.non_conformi}
                  </strong>{" "}
                  non conformi ·{" "}
                  <strong className="font-semibold tabular-nums text-foreground">
                    {data.cards.blocking.da_revisionare}
                  </strong>{" "}
                  da revisionare · {data.cards.blocking.projects} progetti
                </>
              }
              onSelect={() => toggle("blocking")}
              selected={drill === "blocking"}
            />
            <Tile
              testId="tile-risk"
              label="A rischio go-live"
              help={`Rosso: bloccanti aperti e go-live entro ${data.applied.readiness_days} giorni (o già passato). Arancione: bloccanti con go-live più lontano o mancante, non bloccanti aperti senza debito, prossima verifica assente. Il go-live mancante non produce mai Rosso.`}
              value={data.cards.at_risk.red}
              tone={data.cards.at_risk.red > 0 ? "danger" : "neutral"}
              sub={`${data.cards.at_risk.orange} arancioni · ${data.cards.at_risk.green} verdi`}
              onSelect={() => toggle("risk")}
              selected={drill === "risk"}
            >
              {/* Un «0 a rischio» non è un via libera se mancano le date: il numero resta in
                  chiaro nel tile, senza aprire il dettaglio. */}
              {data.cards.at_risk.without_golive > 0 && (
                <TileWarning testId="golive-alert">
                  <strong className="font-semibold">
                    {data.cards.at_risk.without_golive} di {data.cards.at_risk.projects}
                  </strong>{" "}
                  progetti senza data di go-live: la readiness non è valutabile.
                </TileWarning>
              )}
            </Tile>
            <Tile
              testId="tile-debts"
              label="Debiti tecnici"
              help="Debiti aperti alla data di riferimento; scaduti = scadenza precedente a oggi."
              value={data.cards.debts.open}
              tone={data.cards.debts.overdue > 0 ? "danger" : "neutral"}
              sub={`${data.cards.debts.overdue} scaduti`}
            >
              <Link
                to="/debiti"
                className="mt-auto inline-block pt-2 text-xs font-medium text-accent hover:underline"
              >
                Scadenzario
              </Link>
            </Tile>
            <Tile
              testId="tile-coverage"
              label="Copertura"
              help={`Progetti attivi con una sessione eseguita negli ultimi ${data.applied.coverage_days} giorni, sul totale degli attivi (compresi quelli mai verificati).`}
              // Il valore resta la sola percentuale: il denominatore sta nella riga sotto, dove
              // stava prima, così il numero grande non diventa una frase.
              value={pct(data.cards.coverage.pct, 1)}
              sub={`${data.cards.coverage.covered} su ${data.cards.coverage.total} · soglia ${data.applied.coverage_days} gg · ${data.cards.coverage.without_next_verification.length} senza prossima verifica`}
              onSelect={() => toggle("coverage")}
              selected={drill === "coverage"}
            >
              <div className="mt-2">
                <MiniBar
                  value={
                    data.cards.coverage.pct === null
                      ? null
                      : Number.parseFloat(data.cards.coverage.pct)
                  }
                  label={`Copertura ${pct(data.cards.coverage.pct, 1)}: ${data.cards.coverage.covered} progetti su ${data.cards.coverage.total}`}
                />
              </div>
            </Tile>
          </div>

          {drill && <DrillPanel drill={drill} data={data} />}

          <div className="grid gap-6 xl:grid-cols-[1.6fr_1fr]">
            <Panel
              title="Trend IAA as-of"
              help="Per ogni data, IAA banca con l'ultima sessione eseguita fino a quel giorno, sui soli progetti già avviati. Con 6 mesi o meno i punti sono settimanali, oltre sono mensili."
            >
              <TrendChart points={data.trend} />
            </Panel>
            <Panel
              title="IAA per gruppo"
              help="Media semplice degli IAA di progetto per ufficio, architetto (dell'ultima sessione) o ambito (IAA ristretto ai controlli dell'ambito)."
            >
              <Breakdowns data={data} />
            </Panel>
          </div>

          <Panel
            title="Ranking progetti"
            help="Dal peggiore al migliore per IAA. Clic su una riga per aprire il progetto."
          >
            <RankingTable rows={data.ranking} />
          </Panel>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel
              title="Controlli critici"
              help="Per ogni controllo: progetti con esito non conforme o da revisionare, sui progetti in cui è applicabile."
            >
              <CriticalControls rows={data.critical_controls} />
            </Panel>
            <Panel
              title="Aging dei non conformi"
              help="Giorni da quando un controllo è Non conforme alla prima sessione successiva Conforme o N.A.; per i non risolti, giorni alla data di riferimento."
            >
              <AgingPanel
                data={data.aging}
                ids={Object.fromEntries(data.ranking.map((r) => [r.code, r.id]))}
              />
            </Panel>
          </div>

          <Panel
            title="Heatmap controlli × progetti"
            help="Ultimo esito di ogni controllo in ogni progetto. Le colonne sono gli ultimi tre numeri del codice progetto."
          >
            <Heatmap data={data.heatmap} names={names} />
          </Panel>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel
              title="Effort del team"
              help="Sessioni eseguite e progetti seguiti per architetto nel periodo scelto."
            >
              <EffortPanel rows={data.effort} />
            </Panel>
            <Panel
              title="Debiti e Board"
              help="Debiti aperti e scaduti alla data di riferimento; creati e chiusi nel periodo; escalation per stato attuale."
            >
              <DebtsBoardPanel data={data.debts_board} />
            </Panel>
          </div>
        </div>
      )}
    </section>
  );
}
