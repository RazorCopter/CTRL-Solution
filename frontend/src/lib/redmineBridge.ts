/**
 * Client per l'estensione Chrome/Edge "CTRL Solution · Redmine Bridge".
 *
 * Comunica con `content.js` via `window.postMessage` sul canale `CTRL_REDMINE_BRIDGE`.
 * Non accede mai all'API Key salvata nell'estensione.
 */

const CHANNEL = "CTRL_REDMINE_BRIDGE";
const FROM_PAGE = "ctrl-solution-app";
const FROM_EXT = "ctrl-solution-extension";

export interface RedmineBridgePing {
  installed: boolean;
  version: string;
  configured: boolean;
  distintaConfigured?: boolean;
  baseUrl: string;
  saProject: string;
  saTrackerId: string;
  debtProject: string;
  debtTrackerId?: string;
  distintaBaseUrl?: string;
}

export interface DistintaConfigurationItem {
  id: number;
  name: string;
}

export interface DistintaSolutionDesign {
  ok: boolean;
  id: number;
  name: string;
  redmineProjectId: string;
  url: string;
  configurationItems: DistintaConfigurationItem[];
}

export interface DistintaSearchResult {
  ok: boolean;
  total_count: number;
  items: { id: number; name: string }[];
}

export interface RedmineRef {
  id: number;
  name: string;
}

export interface RedmineCustomField {
  id: number;
  name: string;
  value?: string | string[] | null;
}

export interface RedmineIssue {
  id: number;
  project?: RedmineRef;
  tracker?: RedmineRef;
  status?: RedmineRef;
  priority?: RedmineRef;
  author?: RedmineRef;
  assigned_to?: RedmineRef;
  subject: string;
  description?: string;
  start_date?: string | null;
  due_date?: string | null;
  done_ratio?: number;
  created_on?: string;
  updated_on?: string;
  closed_on?: string | null;
  custom_fields?: RedmineCustomField[];
  relations?: {
    id: number;
    issue_id: number;
    issue_to_id: number;
    relation_type: string;
  }[];
  journals?: {
    id: number;
    user?: RedmineRef;
    notes?: string;
    created_on?: string;
  }[];
}

export interface RedmineIssuesResult {
  ok: boolean;
  url: string;
  total_count: number;
  offset: number;
  limit: number;
  issues: RedmineIssue[];
}

export interface RedmineTestResult {
  ok: boolean;
  url: string;
  user: {
    id?: number;
    login?: string;
    firstname?: string;
    lastname?: string;
    mail?: string;
  };
}

let reqSeq = 0;

function sendBridgeRequest<T>(
  action: string,
  payload: Record<string, unknown> = {},
  timeoutMs = 15000,
): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    if (typeof window === "undefined") {
      reject(new Error("Ambiente browser non disponibile."));
      return;
    }
    const requestId = `ctrl-${Date.now()}-${++reqSeq}`;
    let settled = false;

    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      window.removeEventListener("message", onMessage);
      reject(new Error("Estensione Redmine Bridge non rilevata o timeout risposta."));
    }, timeoutMs);

    const onMessage = (event: MessageEvent<unknown>) => {
      if (event.source !== window) return;
      const msg = event.data as
        | {
            channel?: string;
            source?: string;
            requestId?: string;
            ok?: boolean;
            result?: T;
            error?: string;
          }
        | null
        | undefined;
      if (!msg || msg.channel !== CHANNEL || msg.source !== FROM_EXT) return;
      if (msg.requestId !== requestId) return;
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      window.removeEventListener("message", onMessage);
      if (!msg.ok) {
        reject(new Error(msg.error || "Errore dal Redmine Bridge."));
      } else {
        resolve(msg.result as T);
      }
    };

    window.addEventListener("message", onMessage);
    window.postMessage(
      {
        channel: CHANNEL,
        source: FROM_PAGE,
        requestId,
        action,
        payload,
      },
      "*",
    );
  });
}

export async function pingRedmineBridge(timeoutMs = 2500): Promise<RedmineBridgePing | null> {
  try {
    return await sendBridgeRequest<RedmineBridgePing>("PING", {}, timeoutMs);
  } catch {
    return null;
  }
}

export function isBridgeScriptPresent(): boolean {
  return (
    typeof document !== "undefined" &&
    document.documentElement?.dataset?.ctrlRedmineBridge === "ready"
  );
}

export function testRedmineBridgeConnection(): Promise<RedmineTestResult> {
  return sendBridgeRequest<RedmineTestResult>("TEST_CONNECTION", {}, 15000);
}

export function fetchRedmineIssues(params: {
  project_id?: string;
  tracker_id?: string;
  status_id?: string;
  limit?: number;
  offset?: number;
  sort?: string;
}): Promise<RedmineIssuesResult> {
  return sendBridgeRequest<RedmineIssuesResult>("FETCH_ISSUES", params, 25000);
}

export function fetchRedmineIssue(
  issueId: string | number,
): Promise<{ ok: boolean; issue: RedmineIssue }> {
  return sendBridgeRequest<{ ok: boolean; issue: RedmineIssue }>(
    "FETCH_ISSUE",
    { issue_id: String(issueId).replace(/^#/, "") },
    20000,
  );
}

/** Legge un custom_field Redmine per nome (case-insensitive, supporta più alias). */
export function getCustomField(issue: RedmineIssue, ...names: string[]): string {
  const fields = issue.custom_fields ?? [];
  const targets = names.map((n) => n.trim().toLowerCase());
  for (const target of targets) {
    const found = fields.find((f) => f.name.trim().toLowerCase() === target);
    if (found && found.value !== null && found.value !== undefined) {
      return Array.isArray(found.value)
        ? found.value.filter(Boolean).join(", ")
        : String(found.value).trim();
    }
  }
  return "";
}

/** Normalizza un ID ticket Redmine per il confronto ("#313868" -> "313868"). */
export function normalizeRedmineId(value: string | number | null | undefined): string {
  return String(value ?? "")
    .trim()
    .replace(/^#/, "");
}

/** Estrae l'ID numerico di un Solution Design da un link Distinta o da un numero. */
export function extractDistintaSdId(input: string): number | null {
  const s = input.trim();
  const match = s.match(/solution_designs\/(\d+)/i) || s.match(/^(\d+)$/);
  if (!match) return null;
  const n = Number(match[1]);
  return Number.isFinite(n) && n > 0 ? n : null;
}

export function fetchDistintaSolutionDesign(
  sdId: number | string,
): Promise<DistintaSolutionDesign> {
  return sendBridgeRequest<DistintaSolutionDesign>(
    "DISTINTA_GET_SD",
    { sd_id: String(sdId) },
    25000,
  );
}

export function searchDistintaSolutionDesigns(
  query: string,
  limit = 25,
): Promise<DistintaSearchResult> {
  return sendBridgeRequest<DistintaSearchResult>("DISTINTA_SEARCH_SD", { query, limit }, 30000);
}
