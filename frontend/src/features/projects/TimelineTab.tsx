import { useState } from "react";

import { Select } from "@/components/Controls";
import { StatusBadge } from "@/components/StatusBadge";
import { ErrorState, LoadingState } from "@/components/UiState";
import { formatDate } from "@/lib/dates";

import { useProjectTimeline } from "./queries";
import type { ProjectDetail } from "./types";
import { SectionCard } from "./ui";

export function TimelineTab({ project }: { project: ProjectDetail }) {
  const timeline = useProjectTimeline(project.id);
  const [category, setCategory] = useState("");

  const events = (timeline.data?.events ?? []).filter((e) => !category || e.category === category);

  return (
    <SectionCard
      title="Timeline del progetto"
      action={
        <Select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          aria-label="Filtra categoria timeline"
          className="w-44"
        >
          <option value="">Tutte le categorie</option>
          <option value="FASE">Fasi</option>
          <option value="ASSEGNAZIONE">Assegnazioni</option>
          <option value="CONTROLLO">Controlli</option>
          <option value="DELIVERABLE">Deliverable</option>
          <option value="ADR">ADR</option>
          <option value="DEROGA">Deroghe</option>
          <option value="DEBITO">Debiti</option>
          <option value="BOARD">Board</option>
          <option value="RAID">RAID</option>
          <option value="VERBALE">Verbali</option>
        </Select>
      }
    >
      {timeline.isLoading && <LoadingState rows={5} />}
      {timeline.isError && <ErrorState title="Impossibile caricare la timeline" />}
      {!timeline.isLoading && !timeline.isError && events.length === 0 && (
        <p className="text-sm text-muted-foreground">Nessun evento registrato.</p>
      )}
      {events.length > 0 && (
        <ol className="space-y-3 border-l-2 border-border pl-4">
          {events.map((ev) => (
            <li key={ev.id} className="relative text-sm">
              <span
                className="absolute -left-[21px] top-1.5 size-2.5 rounded-full bg-accent"
                aria-hidden
              />
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                  {ev.category}
                </span>
                <strong className="font-medium">{ev.title}</strong>
                {ev.badge && <StatusBadge status={ev.badge} />}
              </div>
              {ev.detail && <p className="mt-0.5 text-xs text-muted-foreground">{ev.detail}</p>}
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {formatDate(ev.occurred_at.slice(0, 10))}
                {ev.actor ? ` · ${ev.actor}` : ""}
              </p>
            </li>
          ))}
        </ol>
      )}
    </SectionCard>
  );
}
