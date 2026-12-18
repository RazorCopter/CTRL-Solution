import { CheckCircle2, Download, ExternalLink, Puzzle, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/Controls";
import { Modal } from "@/components/Modal";
import { pingRedmineBridge, type RedmineBridgePing } from "@/lib/redmineBridge";

const DISMISS_KEY = "ctrl.redmineWizard.dismissed";

export function RedmineBridgeWizard({
  forceOpen = false,
  onForceOpenChange,
  autoPrompt = true,
}: {
  forceOpen?: boolean;
  onForceOpenChange?: (open: boolean) => void;
  autoPrompt?: boolean;
}) {
  const [internalOpen, setInternalOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [ping, setPing] = useState<RedmineBridgePing | null>(null);
  const [checkedOnce, setCheckedOnce] = useState(false);

  const open = forceOpen || internalOpen;
  const close = () => {
    setInternalOpen(false);
    onForceOpenChange?.(false);
  };

  const runCheck = async (showIfMissing: boolean) => {
    setChecking(true);
    const res = await pingRedmineBridge(2500);
    setPing(res);
    setCheckedOnce(true);
    setChecking(false);
    if (!res && showIfMissing) {
      try {
        if (localStorage.getItem(DISMISS_KEY) !== "true") {
          setInternalOpen(true);
        }
      } catch {
        setInternalOpen(true);
      }
    }
  };

  useEffect(() => {
    if (!autoPrompt) return;
    // Breve attesa per dare tempo al content_script di agganciarsi al caricamento pagina
    const timer = window.setTimeout(() => {
      void runCheck(true);
    }, 600);
    return () => window.clearTimeout(timer);
  }, [autoPrompt]);

  const dismissForever = () => {
    try {
      localStorage.setItem(DISMISS_KEY, "true");
    } catch {
      /* ignore */
    }
    close();
  };

  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
      title="Collega Redmine · Installazione rapida estensione"
      description="Per interrogare Redmine aziendale (Richieste SA e Gestione Debito Tecnico) direttamente dal tuo browser in intranet, installa il Redmine Bridge."
      wide
    >
      <div className="space-y-4">
        {ping?.installed ? (
          <div className="flex items-start gap-3 rounded-lg border border-ok/30 bg-ok/10 p-4 text-sm">
            <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-ok" aria-hidden />
            <div>
              <p className="font-medium text-foreground">
                Estensione Redmine Bridge v{ping.version} rilevata e attiva!
              </p>
              <p className="mt-1 text-muted-foreground">
                URL configurato: <code>{ping.baseUrl}</code> ·{" "}
                {ping.configured
                  ? "API Key configurata nel browser."
                  : "API Key non ancora salvata (usa sessione cookie o aprila dal popup)."}
              </p>
            </div>
          </div>
        ) : (
          <ol className="space-y-3 text-sm">
            <li className="rounded-lg border border-border bg-muted/40 p-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="font-medium text-foreground">1. Scarica ed estrai il pacchetto</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Scarica lo ZIP dell&apos;estensione ed estrai la cartella{" "}
                    <code>ctrl-redmine-bridge</code> sul tuo PC.
                  </p>
                </div>
                <a
                  href="/ctrl-redmine-bridge.zip"
                  download="ctrl-redmine-bridge.zip"
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-accent-foreground hover:opacity-90"
                >
                  <Download className="size-3.5" aria-hidden /> Scarica ZIP
                </a>
              </div>
            </li>

            <li className="rounded-lg border border-border bg-muted/40 p-3">
              <p className="font-medium text-foreground">
                2. Carica l&apos;estensione in Edge o Chrome
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Apri <code>edge://extensions</code> (o <code>chrome://extensions</code>), attiva{" "}
                <strong>Modalità sviluppatore</strong>, clicca{" "}
                <strong>Carica estensione non pacchettizzata</strong> e seleziona la cartella
                estratta.
              </p>
            </li>

            <li className="rounded-lg border border-border bg-muted/40 p-3">
              <p className="font-medium text-foreground">
                3. Inserisci la tua API Key Redmine e verifica
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Apri il popup <Puzzle className="inline size-3.5" aria-hidden />{" "}
                <strong>CTRL Solution · Redmine Bridge</strong> dalla barra del browser, incolla la
                tua chiave da{" "}
                <a
                  href="https://redmine.gbm.lan/my/account"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-0.5 text-accent underline"
                >
                  Il mio account Redmine <ExternalLink className="size-3" aria-hidden />
                </a>{" "}
                (oppure lascia vuoto se sei già autenticato) e poi clicca{" "}
                <strong>Verifica installazione</strong>.
              </p>
            </li>
          </ol>
        )}

        {checkedOnce && !ping?.installed && !checking && (
          <p className="text-xs text-muted-foreground">
            Suggerimento: dopo aver caricato l&apos;estensione in Edge/Chrome, ricarica questa
            scheda (F5) se la verifica non la rileva subito.
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
          <div className="flex items-center gap-2">
            {!ping?.installed && (
              <Button variant="plain" onClick={dismissForever}>
                Non mostrare più
              </Button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" onClick={close}>
              {ping?.installed ? "Chiudi" : "Più tardi"}
            </Button>
            <Button variant="primary" disabled={checking} onClick={() => void runCheck(false)}>
              <RefreshCw className={`size-3.5 ${checking ? "animate-spin" : ""}`} aria-hidden />
              {checking ? "Verifica in corso…" : "Verifica installazione"}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
}
