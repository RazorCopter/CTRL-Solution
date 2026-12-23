import { useMutation } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { useState } from "react";

import { HelpDot } from "@/components/Hint";
import { StatusBadge } from "@/components/StatusBadge";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { daysFromToday, formatDate, relativeDays } from "@/lib/dates";
import { formatPercent } from "@/lib/format";
import { type DistintaSolutionDesign } from "@/lib/redmineBridge";
import { PROJECT_TYPE_LABEL, SCOPE_LABEL } from "@/lib/sessions";
import { cn } from "@/lib/utils";

import { ApplicabilityDialog } from "./ApplicabilityDialog";
import { DistintaOrphansNotice, DistintaSdPicker } from "./DistintaSdPicker";
import { StakeholdersAndCisSection } from "./LifecyclePanel";
import { errorMessage, useRefreshProject } from "./queries";
import type { DistintaOrphanCI, DistintaSyncResult, ProjectDetail } from "./types";
import { DefinitionList, SectionCard } from "./ui";

function Tile({
  label,
  value,
  sub,
  help,
}: {
  label: string;
  value: string;
  sub?: string;
  help: string;
}) {
  return (
    <article className="rounded-xl border border-border bg-card p-4 shadow-subtle">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
        <HelpDot label={label} side="top" offset={26}>
          {help}
        </HelpDot>
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{value}</p>
      {sub && <p className="mt-1 text-xs text-muted-foreground">{sub}</p>}
    </article>
  );
}
const LINK_KIND: Record<string, string> = {
  RFC: "RFC",
  REPO: "Repository",
  SHAREPOINT: "SharePoint",
  ALTRO: "Altro",
};

export function OverviewTab({ project: p }: { project: ProjectDetail }) {
  const refresh = useRefreshProject();
  const { toast } = useToast();
  const applicable = p.controls.filter((c) => c.applicable);
  const notApplicable = p.controls.filter((c) => !c.applicable);
  const golive = p.golive_planned_date;

  const [orphans, setOrphans] = useState<DistintaOrphanCI[]>([]);

  const linkDistinta = useMutation({
    mutationFn: (sd: DistintaSolutionDesign) =>
      api.patch<ProjectDetail & { distinta_sync?: DistintaSyncResult }>(`/projects/${p.id}`, {
        distinta_sd_id: sd.id,
        distinta_sd_url: sd.url,
        redmine_project_id: sd.redmineProjectId,
        distinta_cis: sd.configurationItems.map((c) => ({ id: c.id, name: c.name })),
        expected_version: p.version,
      }),
    onSuccess: async (updated, sd) => {
      setOrphans(updated.distinta_sync?.orphans ?? []);
      await refresh();
      toast({
        title: `Solution Design #${sd.id} agganciato (${sd.configurationItems.length} CI sincronizzati)`,
        tone: "ok",
      });
    },
    onError: (err) => toast({ title: errorMessage(err), tone: "danger" }),
  });
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Tile
          label="IAA"
          value={p.iaa === null ? "–" : formatPercent(p.iaa, 2)}
          sub={p.last_session ? `Sessione #${p.last_session.seq}` : "Nessuna sessione eseguita"}
          help="Indice di Aderenza Architetturale: controlli Conformi / (controlli − Non applicabili), calcolato sull'ultima sessione eseguita."
        />
        <Tile
          label="Sessioni eseguite"
          value={String(p.sessions_executed)}
          sub={
            p.last_verification_date ? `Ultima: ${formatDate(p.last_verification_date)}` : undefined
          }
          help="Le sessioni pianificate e quelle annullate non contano."
        />
        <Tile
          label="Prossima verifica"
          value={formatDate(p.next_verification.date)}
          sub={p.next_verification.date ? relativeDays(p.next_verification.date) : "Da pianificare"}
          help="Regola R3: un progetto attivo ha sempre una prossima verifica."
        />
        <Tile
          label="Go-live"
          value={formatDate(golive)}
          sub={
            golive
              ? daysFromToday(golive) >= 0
                ? `tra ${daysFromToday(golive)} giorni`
                : "data superata"
              : "Non indicato"
          }
          help="Data di go-live prevista indicata al censimento."
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <SectionCard title="Anagrafica">
          <DefinitionList
            items={[
              ["Descrizione", p.description || null],
              ["Tipologia", PROJECT_TYPE_LABEL[p.type] ?? null],
              ["ID demand", p.demand_id || null],
              [
                "Solution Design (Distinta)",
                p.distinta_sd_id ? (
                  <a
                    href={
                      p.distinta_sd_url ||
                      `https://deploy.gbm.lan/admin/solution_designs/${p.distinta_sd_id}?locale=it`
                    }
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-accent hover:underline"
                  >
                    SD #{p.distinta_sd_id} <ExternalLink className="size-3" aria-hidden />
                  </a>
                ) : (
                  <span className="text-muted-foreground">Non agganciato</span>
                ),
              ],
              ["Progetto Redmine", p.redmine_project_id || null],
              ...(p.subproject_name
                ? [["Sotto-progetto", p.subproject_name] as [string, string]]
                : []),
              ...(p.subproject_name
                ? [["Sotto-progetto", p.subproject_name] as [string, string]]
                : []),
              ["Catalogo", `Versione ${p.catalog_version_code}`],
              [
                "Origine",
                p.legacy_sheet_name ? `Excel · ${p.legacy_sheet_name}` : "Censito in app",
              ],
            ]}
          />
        </SectionCard>
        <SectionCard title="Organizzazione e pianificazione">
          <DefinitionList
            items={[
              ["Ufficio Change", p.change_office_name],
              ["Project Manager", p.pm_name ?? <span className="text-warn">Da completare</span>],
              ["Architetto", p.owner_name],
              ["Co-architetti", p.co_architects.map((u) => u.name).join(", ") || null],
              ["Fornitori", p.suppliers.map((s) => s.name).join(", ") || null],
              ["Avvio", formatDate(p.start_date)],
              ["Fine prevista", formatDate(p.end_planned_date)],
            ]}
          />
        </SectionCard>
      </div>

      {p.can_edit && p.status !== "CHIUSO" && (
        <DistintaSdPicker
          compact
          title={
            p.distinta_sd_id
              ? `Solution Design Distinta:Next agganciato (SD #${p.distinta_sd_id}) — aggiorna / risincronizza CI`
              : "Aggancia questo progetto a un Solution Design su Distinta:Next"
          }
          initialUrl={p.distinta_sd_url || (p.distinta_sd_id ? String(p.distinta_sd_id) : "")}
          linkedSd={
            p.distinta_sd_id
              ? {
                  id: p.distinta_sd_id,
                  name: p.name,
                  url:
                    p.distinta_sd_url ||
                    `https://deploy.gbm.lan/admin/solution_designs/${p.distinta_sd_id}?locale=it`,
                  redmineProjectId: p.redmine_project_id,
                }
              : null
          }
          onSelect={(sd) => linkDistinta.mutate(sd)}
        />
      )}
      <DistintaOrphansNotice orphans={orphans} />

      <SectionCard title="Riferimenti">
        {p.links.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nessun riferimento indicato.</p>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2">
            {p.links.map((link) => (
              <li key={link.id ?? link.url}>
                <a
                  href={link.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-3 rounded-lg border border-border p-3 text-sm hover:bg-muted"
                >
                  <span className="rounded bg-muted px-1.5 py-0.5 text-2xs font-semibold uppercase tracking-wider text-muted-foreground">
                    {LINK_KIND[link.kind] ?? link.kind}
                  </span>
                  <span className="min-w-0 flex-1 truncate">{link.label}</span>
                  <ExternalLink className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                </a>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      <SectionCard
        title="Controlli e applicabilità"
        action={
          <div className="flex items-center gap-3">
            <span className="text-xs text-muted-foreground">
              {applicable.length} applicabili · {notApplicable.length} non applicabili
            </span>
            {p.can_edit && !["IN_CHIUSURA", "CHIUSO"].includes(p.status) && (
              <ApplicabilityDialog project={p} />
            )}
          </div>
        }
      >
        <ul className="divide-y divide-border">
          {p.controls.map((c) => (
            <li
              key={c.id}
              className={cn(
                "flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2.5 text-sm",
                !c.applicable && "text-muted-foreground",
              )}
            >
              <span className="w-16 shrink-0 font-mono font-semibold text-foreground">
                {c.code}
              </span>
              <StatusBadge status={c.priority} />
              <span className="min-w-0 flex-1">{c.title}</span>
              <span className="text-xs text-muted-foreground">
                {SCOPE_LABEL[c.scope] ?? c.scope} · {c.procedure_ref}
              </span>
              {!c.applicable && (
                <p className="basis-full pl-[4.75rem] text-xs">
                  <StatusBadge status="NON_APPLICABILE" /> {c.na_reason}
                </p>
              )}
            </li>
          ))}
        </ul>
      </SectionCard>

      <StakeholdersAndCisSection project={p} />
    </div>
  );
}
