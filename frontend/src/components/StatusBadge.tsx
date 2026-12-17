import { cn } from "@/lib/utils";

type Tone = "neutral" | "ok" | "warn" | "danger";

const LABELS: Record<string, string> = {
  // esiti di un controllo
  CONFORME: "Conforme",
  NON_CONFORME: "Non conforme",
  DA_REVISIONARE: "Da revisionare",
  NON_APPLICABILE: "Non applicabile",
  // stato progetto / sessione / catalogo
  BOZZA: "Bozza",
  ATTIVO: "Attivo",
  SOSPESO: "Sospeso",
  IN_CHIUSURA: "In chiusura",
  CHIUSO: "Chiuso",
  PIANIFICATA: "Pianificata",
  ESEGUITA: "Eseguita",
  ANNULLATA: "Annullata",
  DRAFT: "Bozza",
  PUBLISHED: "Pubblicata",
  RETIRED: "Ritirata",
  // import
  APPLIED: "Applicato",
  FAILED: "Fallito",
  ROLLED_BACK: "Annullato",
  INFO: "Info",
  WARNING: "Attenzione",
  ERROR: "Errore",
  BLOCCANTE: "Bloccante",
  NON_BLOCCANTE: "Non bloccante",
  // governance (R4) e chiusura (R5)
  APERTO: "Aperto",
  IN_ATTESA: "In attesa",
  APPROVATA_DEROGA: "Deroga approvata",
  RESPINTA: "Respinta",
  RICHIESTA: "Richiesta",
  APPROVATA: "Approvata",
  CERTIFICATO: "Certificato",
  CHIUSO_CON_DEBITI: "Chiuso con debiti",
  CHIUSO_CON_DEROGA: "Chiuso con deroga Board",
  // M6: ciclo di vita, triage, gate e criticità
  INTAKE: "Intake",
  ANALISI: "Analisi",
  SOLUTION_DESIGN: "Solution Design",
  REALIZZAZIONE: "Realizzazione",
  TEST: "Test",
  GO_LIVE: "Go-live",
  CHIUSURA: "Chiusura",
  DA_VALUTARE: "Da valutare",
  ACCETTATA: "Accettata",
  RIFIUTATA: "Rifiutata",
  NON_AVVIATO: "Non avviato",
  IN_VALUTAZIONE: "In valutazione",
  APPROVATO: "Approvato",
  APPROVATO_CON_RISERVA: "Approvato con riserva",
  RESPINTO: "Respinto",
  ALTA: "Alta",
  MEDIA: "Media",
  BASSA: "Bassa",
  CRITICA: "Critica",
  // M7: deliverable, origine debiti, RAID
  IN_REVIEW: "In review",
  SUPERATO: "Superato",
  PROPOSTA: "Proposta",
  SUPERATA: "Superata",
  IDENTIFICATA: "Identificata",
  IN_DESIGN: "In design",
  CONFERMATA: "Confermata",
  DEPRECATA: "Deprecata",
  SCADUTA: "Scaduta",
  RIENTRATA: "Rientrata",
  CONTROL: "Controllo",
  ADR: "ADR",
  DEROGATION: "Deroga",
  MANUAL: "Manuale",
  IN_CORSO: "In corso",
  MITIGATO: "Mitigato",
};

// Colore + testo (mai solo colore): l'icona/testo resta leggibile anche per i daltonici.
const TONES: Record<string, Tone> = {
  CONFORME: "ok",
  ATTIVO: "ok",
  ESEGUITA: "ok",
  PUBLISHED: "ok",
  APPLIED: "ok",
  NON_CONFORME: "danger",
  FAILED: "danger",
  ERROR: "danger",
  DA_REVISIONARE: "warn",
  WARNING: "warn",
  PIANIFICATA: "warn",
  IN_CHIUSURA: "warn",
  DRAFT: "warn",
  APERTO: "warn",
  IN_ATTESA: "warn",
  RICHIESTA: "warn",
  APPROVATA_DEROGA: "ok",
  APPROVATA: "ok",
  CERTIFICATO: "ok",
  CHIUSO_CON_DEBITI: "warn",
  CHIUSO_CON_DEROGA: "warn",
  RESPINTA: "danger",
  DA_VALUTARE: "warn",
  ACCETTATA: "ok",
  RIFIUTATA: "danger",
  APPROVATO: "ok",
  APPROVATO_CON_RISERVA: "warn",
  RESPINTO: "danger",
  IN_VALUTAZIONE: "warn",
  ALTA: "danger",
  CRITICA: "danger",
  MEDIA: "warn",
  BASSA: "neutral",
  IN_REVIEW: "warn",
  PROPOSTA: "warn",
  IDENTIFICATA: "neutral",
  IN_DESIGN: "warn",
  CONFERMATA: "ok",
  DEPRECATA: "neutral",
  SCADUTA: "danger",
  RIENTRATA: "ok",
  IN_CORSO: "warn",
  MITIGATO: "ok",
};

export function StatusBadge({ status }: { status: string }) {
  const tone: Tone = TONES[status] ?? "neutral";
  const label = LABELS[status] ?? status.replaceAll("_", " ").toLocaleLowerCase("it");
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium",
        tone === "ok" && "border-ok/30 bg-ok-subtle text-ok",
        tone === "warn" && "border-warn/30 bg-warn-subtle text-warn",
        tone === "danger" && "border-danger/30 bg-danger-subtle text-danger",
        tone === "neutral" && "border-border bg-muted text-muted-foreground",
        status === "BLOCCANTE" && "border-foreground bg-foreground text-background",
      )}
    >
      {label}
    </span>
  );
}
