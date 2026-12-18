import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  KeyRound,
  Plug,
  Puzzle,
  RefreshCw,
  Save,
  Trash2,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Button, Input, Select } from "@/components/Controls";
import { Field } from "@/components/Field";
import { PageHeader } from "@/components/PageHeader";
import { RedmineBridgeWizard } from "@/components/RedmineBridgeWizard";
import { useToast } from "@/components/Toast";
import { ErrorState, LoadingState } from "@/components/UiState";
import { errorMessage } from "@/features/projects/queries";
import { api } from "@/lib/api";
import {
  pingRedmineBridge,
  testRedmineBridgeConnection,
  type RedmineBridgePing,
} from "@/lib/redmineBridge";

interface UserRedmineSettings {
  base_url: string;
  has_api_key: boolean;
  api_key_last4: string;
  sa_project: string;
  sa_tracker_id: string;
  debt_project: string;
  debt_tracker_id: string;
  connection_mode: "AUTO" | "BRIDGE" | "DIRECT";
  updated_at: string;
}

export function PersonalSettingsPage() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const [wizardOpen, setWizardOpen] = useState(false);
  const [bridgeStatus, setBridgeStatus] = useState<RedmineBridgePing | null>(null);
  const [bridgeChecking, setBridgeChecking] = useState(true);
  const [bridgeTestResult, setBridgeTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);
  const [serverTestResult, setServerTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  const settingsQuery = useQuery({
    queryKey: ["redmine-settings"],
    queryFn: () => api.get<UserRedmineSettings>("/auth/redmine-settings"),
  });

  const [baseUrl, setBaseUrl] = useState("https://redmine.gbm.lan");
  const [apiKey, setApiKey] = useState("");
  const [saProject, setSaProject] = useState("richieste-sa");
  const [saTrackerId, setSaTrackerId] = useState("259");
  const [debtProject, setDebtProject] = useState("gestione-debito-tecnico");
  const [debtTrackerId, setDebtTrackerId] = useState("");
  const [connectionMode, setConnectionMode] = useState<"AUTO" | "BRIDGE" | "DIRECT">("AUTO");

  useEffect(() => {
    if (!settingsQuery.data) return;
    setBaseUrl(settingsQuery.data.base_url || "https://redmine.gbm.lan");
    setSaProject(settingsQuery.data.sa_project || "richieste-sa");
    setSaTrackerId(settingsQuery.data.sa_tracker_id || "259");
    setDebtProject(settingsQuery.data.debt_project || "gestione-debito-tecnico");
    setDebtTrackerId(settingsQuery.data.debt_tracker_id || "");
    setConnectionMode(settingsQuery.data.connection_mode || "AUTO");
  }, [settingsQuery.data]);

  const checkBridge = async () => {
    setBridgeChecking(true);
    const res = await pingRedmineBridge(2500);
    setBridgeStatus(res);
    setBridgeChecking(false);
  };

  useEffect(() => {
    void checkBridge();
  }, []);

  const saveMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      api.put<UserRedmineSettings>("/auth/redmine-settings", payload),
    onSuccess: () => {
      setApiKey("");
      void qc.invalidateQueries({ queryKey: ["redmine-settings"] });
      toast({ title: "Impostazioni Redmine salvate.", tone: "ok" });
    },
    onError: (err) => toast({ title: errorMessage(err), tone: "danger" }),
  });

  const serverTestMutation = useMutation({
    mutationFn: () =>
      api.post<{ ok: boolean; user?: string; id?: number; detail?: string }>(
        "/auth/redmine-settings/test",
      ),
    onSuccess: (res) => {
      if (res.ok) {
        setServerTestResult({
          ok: true,
          message: `Connessione diretta OK: autenticato come ${res.user} (id ${res.id ?? "n.d."}).`,
        });
      } else {
        setServerTestResult({
          ok: false,
          message: res.detail || "Connessione diretta non riuscita.",
        });
      }
    },
    onError: (err) => setServerTestResult({ ok: false, message: errorMessage(err) }),
  });

  const runBridgeTest = async () => {
    setBridgeTestResult(null);
    try {
      const res = await testRedmineBridgeConnection();
      const name =
        [res.user?.firstname, res.user?.lastname].filter(Boolean).join(" ") ||
        res.user?.login ||
        "utente Redmine";
      setBridgeTestResult({
        ok: true,
        message: `Bridge OK! Autenticato su Redmine come ${name} (id ${res.user?.id ?? "n.d."}).`,
      });
    } catch (err) {
      setBridgeTestResult({
        ok: false,
        message: err instanceof Error ? err.message : "Errore di connessione via Bridge.",
      });
    }
  };

  return (
    <section className="space-y-6">
      <PageHeader
        eyebrow="Profilo personale"
        title="Impostazioni personali"
        description="Configura l'integrazione personale con Redmine (URL, API Key cifrata, progetti e stato dell'estensione browser Redmine Bridge)."
      />

      {/* Sezione 1: Stato Redmine Bridge (Estensione Browser) */}
      <div className="space-y-4 rounded-xl border border-border bg-card p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
              <Puzzle className="size-4 text-accent" aria-hidden />
              Estensione Browser · Redmine Bridge
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Permette a CTRL Solution di interrogare Redmine aziendale direttamente dal tuo browser
              connesso in intranet, senza esporre la rete interna verso Azure.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="secondary" onClick={() => void checkBridge()}>
              <RefreshCw
                className={`size-3.5 ${bridgeChecking ? "animate-spin" : ""}`}
                aria-hidden
              />
              Verifica
            </Button>
            <Button variant="primary" onClick={() => setWizardOpen(true)}>
              Wizard installazione
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/40 px-4 py-3 text-sm">
          {bridgeChecking ? (
            <span className="text-muted-foreground">Ricerca estensione nel browser…</span>
          ) : bridgeStatus?.installed ? (
            <div className="flex items-center gap-2 text-ok">
              <CheckCircle2 className="size-4 shrink-0" aria-hidden />
              <span>
                Attiva (v{bridgeStatus.version}) · URL: <code>{bridgeStatus.baseUrl}</code>
              </span>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-muted-foreground">
              <XCircle className="text-nc size-4 shrink-0" aria-hidden />
              <span>Estensione non rilevata in questo browser.</span>
            </div>
          )}

          {bridgeStatus?.installed && (
            <Button variant="secondary" onClick={() => void runBridgeTest()}>
              <Plug className="size-3.5" aria-hidden /> Test connessione via Bridge
            </Button>
          )}
        </div>

        {bridgeTestResult && (
          <div
            className={`rounded-lg border px-3.5 py-2.5 text-sm ${
              bridgeTestResult.ok
                ? "border-ok/30 bg-ok/10 text-ok"
                : "border-nc/30 bg-nc/10 text-nc"
            }`}
          >
            {bridgeTestResult.message}
          </div>
        )}
      </div>

      {/* Sezione 2: Configurazione personale Redmine */}
      <div className="space-y-4 rounded-xl border border-border bg-card p-5">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
            <KeyRound className="size-4 text-accent" aria-hidden />
            Parametri personali Redmine (profilo utente)
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Questi parametri sono salvati solo sul tuo profilo. La chiave API viene cifrata a riposo
            e non è mai visibile ad altri utenti; sarà usata anche per la connessione diretta quando
            l&apos;applicativo girerà in intranet.
          </p>
        </div>

        {settingsQuery.isLoading && <LoadingState />}
        {settingsQuery.isError && (
          <ErrorState title="Impossibile caricare le impostazioni Redmine" />
        )}

        {settingsQuery.data && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              saveMutation.mutate({
                base_url: baseUrl.trim(),
                ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
                sa_project: saProject.trim(),
                sa_tracker_id: saTrackerId.trim(),
                debt_project: debtProject.trim(),
                debt_tracker_id: debtTrackerId.trim(),
                connection_mode: connectionMode,
              });
            }}
          >
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="URL base Redmine">
                <Input
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://redmine.gbm.lan"
                />
              </Field>
              <Field label="Modalità connessione">
                <Select
                  value={connectionMode}
                  onChange={(e) =>
                    setConnectionMode(e.target.value as "AUTO" | "BRIDGE" | "DIRECT")
                  }
                >
                  <option value="AUTO">Automatica (Bridge se presente, altrimenti diretta)</option>
                  <option value="BRIDGE">Solo Estensione Browser (Redmine Bridge)</option>
                  <option value="DIRECT">Diretta dal server (Intranet)</option>
                </Select>
              </Field>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Progetto Richieste SA">
                <Input
                  value={saProject}
                  onChange={(e) => setSaProject(e.target.value)}
                  placeholder="richieste-sa"
                />
              </Field>
              <Field label="Tracker ID Richieste SA">
                <Input
                  value={saTrackerId}
                  onChange={(e) => setSaTrackerId(e.target.value)}
                  placeholder="259"
                />
              </Field>
              <Field label="Progetto Debito Tecnico">
                <Input
                  value={debtProject}
                  onChange={(e) => setDebtProject(e.target.value)}
                  placeholder="gestione-debito-tecnico"
                />
              </Field>
              <Field label="Tracker ID Debito Tecnico (opzionale)">
                <Input
                  value={debtTrackerId}
                  onChange={(e) => setDebtTrackerId(e.target.value)}
                  placeholder="Vuoto = tutti i tracker del progetto"
                />
              </Field>
            </div>

            <Field label="API Key personale Redmine (X-Redmine-API-Key)">
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  type="password"
                  autoComplete="off"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={
                    settingsQuery.data.has_api_key
                      ? `Chiave già salvata (••••${settingsQuery.data.api_key_last4}) — inserisci per sostituire`
                      : "Incolla la tua API Key Redmine"
                  }
                  className="max-w-lg"
                />
                {settingsQuery.data.has_api_key && (
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={saveMutation.isPending}
                    onClick={() => saveMutation.mutate({ clear_api_key: true })}
                  >
                    <Trash2 className="size-3.5" aria-hidden /> Rimuovi chiave
                  </Button>
                )}
              </div>
            </Field>

            <div className="flex flex-wrap items-center gap-2 pt-2">
              <Button type="submit" variant="primary" disabled={saveMutation.isPending}>
                <Save className="size-4" aria-hidden />
                {saveMutation.isPending ? "Salvataggio…" : "Salva impostazioni"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={serverTestMutation.isPending}
                onClick={() => serverTestMutation.mutate()}
              >
                <Plug className="size-4" aria-hidden />
                {serverTestMutation.isPending
                  ? "Test server…"
                  : "Test connessione diretta (Intranet)"}
              </Button>
            </div>

            {serverTestResult && (
              <div
                className={`rounded-lg border px-3.5 py-2.5 text-sm ${
                  serverTestResult.ok
                    ? "border-ok/30 bg-ok/10 text-ok"
                    : "border-border bg-muted/40 text-muted-foreground"
                }`}
              >
                {serverTestResult.message}
              </div>
            )}
          </form>
        )}
      </div>

      <RedmineBridgeWizard
        forceOpen={wizardOpen}
        onForceOpenChange={setWizardOpen}
        autoPrompt={false}
      />
    </section>
  );
}
