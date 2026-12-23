import { AlertTriangle, CheckCircle2, ExternalLink, Link2, Loader2, Search } from "lucide-react";
import { useState } from "react";

import { Button, Input } from "@/components/Controls";
import {
  extractDistintaSdId,
  fetchDistintaSolutionDesign,
  pingRedmineBridge,
  searchDistintaSolutionDesigns,
  type DistintaSolutionDesign,
} from "@/lib/redmineBridge";

import type { DistintaOrphanCI } from "./types";

/**
 * Avviso dei CI presenti in CTRL ma non (più) nel Solution Design di Distinta.
 * La sincronizzazione non li rimuove mai: la verifica/rimozione resta all'utente.
 */
export function DistintaOrphansNotice({ orphans }: { orphans: DistintaOrphanCI[] }) {
  if (orphans.length === 0) return null;
  return (
    <div
      role="status"
      className="flex items-start gap-2 rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs"
    >
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium text-foreground">
          {orphans.length} CI in CTRL non presenti nel Solution Design di Distinta
        </p>
        <p className="text-muted-foreground">
          Non sono stati rimossi dal progetto: verificali e, se non più impattati, scollegali a
          mano.
        </p>
        <ul className="list-inside list-disc text-muted-foreground">
          {orphans.map((ci) => (
            <li key={ci.id}>
              <span className="font-mono text-foreground">{ci.code}</span> · {ci.name}
              {ci.from_distinta ? "" : " (censito a mano)"}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function DistintaSdPicker({
  initialUrl = "",
  linkedSd,
  onSelect,
  title = "Aggancia Solution Design da Distinta:Next",
  compact = false,
}: {
  initialUrl?: string;
  linkedSd?: {
    id: number;
    name?: string;
    url: string;
    redmineProjectId?: string;
    ciCount?: number;
  } | null;
  onSelect: (sd: DistintaSolutionDesign) => void;
  title?: string;
  compact?: boolean;
}) {
  const [input, setInput] = useState(initialUrl);
  const [loading, setLoading] = useState(false);
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<{ id: number; name: string }[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<DistintaSolutionDesign | null>(null);

  const loadById = async (sdId: number) => {
    setLoading(true);
    setError(null);
    setResults(null);
    try {
      const ping = await pingRedmineBridge(2500);
      if (!ping?.installed) {
        setError(
          "Estensione Intranet Bridge non rilevata. Aggiornala/ricaricala in Edge/Chrome (v0.3.0) e premi F5.",
        );
        return;
      }
      const sd = await fetchDistintaSolutionDesign(sdId);
      setLoaded(sd);
      setInput(sd.url);
      onSelect(sd);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore lettura Solution Design da Distinta.");
    } finally {
      setLoading(false);
    }
  };

  const handleAction = async () => {
    const trimmed = input.trim();
    if (!trimmed) {
      setError(
        "Incolla un link Distinta, un ID (es. 1322) oppure scrivi parte del nome per cercare.",
      );
      return;
    }
    const directId = extractDistintaSdId(trimmed);
    if (directId) {
      await loadById(directId);
      return;
    }
    // Ricerca per nome su /api/solution_designs
    setSearching(true);
    setError(null);
    try {
      const ping = await pingRedmineBridge(2500);
      if (!ping?.installed) {
        setError(
          "Estensione Intranet Bridge non rilevata. Aggiornala/ricaricala in Edge/Chrome (v0.3.0) e premi F5.",
        );
        return;
      }
      const res = await searchDistintaSolutionDesigns(trimmed, 15);
      setResults(res.items);
      if (res.items.length === 0) {
        setError(`Nessun Solution Design trovato su Distinta per «${trimmed}».`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore ricerca Solution Design su Distinta.");
    } finally {
      setSearching(false);
    }
  };

  const active = loaded ?? linkedSd;

  return (
    <div
      className={`rounded-xl border border-accent/30 bg-accent/5 ${compact ? "p-3.5" : "p-4"} space-y-3`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Link2 className="size-4 text-accent" aria-hidden />
          <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        </div>
        {active?.url && (
          <a
            href={active.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
          >
            Apri SD #{active.id} su Distinta <ExternalLink className="size-3" aria-hidden />
          </a>
        )}
      </div>

      <p className="text-xs text-muted-foreground">
        Incolla il link di Distinta:Next (es.{" "}
        <code>https://deploy.gbm.lan/admin/solution_designs/1322?locale=it</code>), un ID numerico o
        cerca per nome: il progetto erediterà automaticamente nome, Redmine Project ID e CI
        impattati.
      </p>

      <div className="flex flex-wrap gap-2">
        <Input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void handleAction();
            }
          }}
          placeholder="Link Distinta, ID (es. 1322) o nome Solution Design…"
          className="min-w-[260px] flex-1"
        />
        <Button
          type="button"
          variant="primary"
          disabled={loading || searching}
          onClick={() => void handleAction()}
        >
          {loading || searching ? (
            <Loader2 className="size-4 animate-spin" aria-hidden />
          ) : (
            <Search className="size-4" aria-hidden />
          )}
          {loading ? "Caricamento…" : searching ? "Ricerca…" : "Carica / Cerca"}
        </Button>
      </div>

      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}

      {results && results.length > 0 && (
        <ul className="max-h-48 divide-y divide-border overflow-y-auto rounded-lg border border-border bg-card text-xs">
          {results.map((item) => (
            <li
              key={item.id}
              className="flex items-center justify-between gap-2 px-3 py-2 hover:bg-elevated"
            >
              <span>
                <strong className="font-mono text-accent">#{item.id}</strong> · {item.name}
              </span>
              <Button type="button" variant="secondary" onClick={() => void loadById(item.id)}>
                Seleziona
              </Button>
            </li>
          ))}
        </ul>
      )}

      {loaded && (
        <div className="flex items-start gap-2 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div>
            <p className="font-medium">
              Agganciato SD #{loaded.id}: {loaded.name}
            </p>
            <p className="text-muted-foreground">
              {loaded.configurationItems.length} Configuration Item rilevati
              {loaded.redmineProjectId ? ` · Progetto Redmine: ${loaded.redmineProjectId}` : ""}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
