/**
 * CTRL Solution · Intranet Bridge — Service Worker (Manifest V3)
 *
 * Esegue richieste REST/GraphQL in sola lettura verso:
 * - Redmine aziendale (https://redmine.gbm.lan, header X-Redmine-API-Key)
 * - Distinta:Next (https://deploy.gbm.lan, header Authentication-Token)
 *
 * Le chiavi API sono salvate solo in chrome.storage.local (mai sincronizzate su cloud).
 */

const DEFAULT_CONFIG = {
  baseUrl: "https://redmine.gbm.lan",
  apiKey: "",
  saProject: "richieste-sa",
  saTrackerId: "259",
  debtProject: "gestione-debito-tecnico",
  debtTrackerId: "",
  distintaBaseUrl: "https://deploy.gbm.lan",
  distintaToken: "",
};

const DISTINTA_SD_QUERY = `
query GetSD($id: Int!) {
  solutionDesign(id: $id) {
    id
    name
    redmineProjectId
    needs {
      configurationItem {
        id
        name
      }
    }
  }
}
`;

let cachedSdList = null;
let cachedSdListAt = 0;
const SD_CACHE_TTL_MS = 5 * 60 * 1000;

function normalizeBaseUrl(url, fallback) {
  return (url || fallback).trim().replace(/\/+$/, "");
}

async function getConfig() {
  const stored = await chrome.storage.local.get("redmineConfig");
  return { ...DEFAULT_CONFIG, ...(stored.redmineConfig || {}) };
}

async function saveConfig(partial) {
  const current = await getConfig();
  const next = {
    ...current,
    ...partial,
    baseUrl: normalizeBaseUrl(partial.baseUrl ?? current.baseUrl, DEFAULT_CONFIG.baseUrl),
    distintaBaseUrl: normalizeBaseUrl(
      partial.distintaBaseUrl ?? current.distintaBaseUrl,
      DEFAULT_CONFIG.distintaBaseUrl
    ),
  };
  await chrome.storage.local.set({ redmineConfig: next });
  cachedSdList = null;
  return next;
}

async function redmineRequest(path, { query = {}, baseUrlOverride, apiKeyOverride } = {}) {
  const cfg = await getConfig();
  const baseUrl = normalizeBaseUrl(baseUrlOverride || cfg.baseUrl, DEFAULT_CONFIG.baseUrl);
  const apiKey = (apiKeyOverride !== undefined ? apiKeyOverride : cfg.apiKey || "").trim();

  if (!baseUrl) {
    throw new Error("URL Redmine non configurato.");
  }

  const url = new URL(`${baseUrl}${path.startsWith("/") ? path : `/${path}`}`);
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== "") {
      url.searchParams.set(k, String(v));
    }
  });

  const headers = { Accept: "application/json" };
  if (apiKey) {
    headers["X-Redmine-API-Key"] = apiKey;
  }

  let response;
  try {
    response = await fetch(url.toString(), {
      method: "GET",
      headers,
      credentials: apiKey ? "omit" : "include",
    });
  } catch (err) {
    throw new Error(
      `Errore di rete verso ${url.origin}: ${err?.message || String(err)}. ` +
        "Verifica di essere in rete aziendale/VPN e che il certificato HTTPS sia accettato dal browser."
    );
  }

  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail =
      (data && (data.errors?.join("; ") || data.error)) ||
      text.slice(0, 200) ||
      response.statusText;
    throw new Error(`HTTP ${response.status} da Redmine (${url.pathname}): ${detail}`);
  }

  if (data === null) {
    throw new Error(
      `Risposta non JSON da Redmine (${url.pathname}). Verifica API Key e sessione.`
    );
  }

  return { url: url.toString(), status: response.status, data };
}

async function distintaFetch(path, { method = "GET", body = null, baseUrlOverride, tokenOverride } = {}) {
  const cfg = await getConfig();
  const baseUrl = normalizeBaseUrl(
    baseUrlOverride || cfg.distintaBaseUrl,
    DEFAULT_CONFIG.distintaBaseUrl
  );
  const token = (tokenOverride !== undefined ? tokenOverride : cfg.distintaToken || "").trim();

  if (!baseUrl) {
    throw new Error("URL Distinta:Next non configurato.");
  }

  const url = `${baseUrl}${path.startsWith("/") ? path : `/${path}`}`;
  const headers = { Accept: "application/json" };
  if (body !== null) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["Authentication-Token"] = token;
  }

  let response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body !== null ? JSON.stringify(body) : undefined,
      credentials: token ? "omit" : "include",
    });
  } catch (err) {
    throw new Error(
      `Errore di rete verso ${baseUrl}: ${err?.message || String(err)}. ` +
        "Verifica VPN/intranet e certificato HTTPS di deploy.gbm.lan."
    );
  }

  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail =
      (data && (data.error || JSON.stringify(data.errors || data).slice(0, 200))) ||
      text.slice(0, 200) ||
      response.statusText;
    throw new Error(`HTTP ${response.status} da Distinta (${path}): ${detail}`);
  }

  if (data === null) {
    throw new Error(
      `Risposta non JSON da Distinta (${path}). Verifica Authentication-Token o sessione attiva.`
    );
  }

  return { url, status: response.status, data };
}

async function getSolutionDesign(sdId, { baseUrlOverride, tokenOverride } = {}) {
  const idNum = parseInt(String(sdId).trim(), 10);
  if (!Number.isFinite(idNum) || idNum <= 0) {
    throw new Error(`ID Solution Design non valido: ${sdId}`);
  }
  const cfg = await getConfig();
  const baseUrl = normalizeBaseUrl(
    baseUrlOverride || cfg.distintaBaseUrl,
    DEFAULT_CONFIG.distintaBaseUrl
  );
  const res = await distintaFetch("/graphql", {
    method: "POST",
    body: { query: DISTINTA_SD_QUERY, variables: { id: idNum } },
    baseUrlOverride,
    tokenOverride,
  });

  if (res.data?.errors?.length) {
    throw new Error(`Errore GraphQL Distinta: ${JSON.stringify(res.data.errors)}`);
  }
  const sd = res.data?.data?.solutionDesign;
  if (!sd) {
    throw new Error(`Solution Design #${idNum} non trovato su Distinta:Next.`);
  }
  const cis = [];
  for (const need of sd.needs || []) {
    const ci = need?.configurationItem;
    if (ci && ci.name) {
      cis.push({ id: ci.id, name: String(ci.name).trim() });
    }
  }
  return {
    ok: true,
    id: Number(sd.id || idNum),
    name: String(sd.name || `Solution Design ${idNum}`).trim(),
    redmineProjectId: sd.redmineProjectId != null ? String(sd.redmineProjectId).trim() : "",
    url: `${baseUrl}/admin/solution_designs/${idNum}?locale=it`,
    configurationItems: cis,
  };
}

async function searchSolutionDesigns(queryText = "", { limit = 30, forceRefresh = false } = {}) {
  const now = Date.now();
  if (forceRefresh || !cachedSdList || now - cachedSdListAt > SD_CACHE_TTL_MS) {
    const res = await distintaFetch("/api/solution_designs?per_page=15000");
    let rawList = [];
    if (Array.isArray(res.data)) {
      rawList = res.data;
    } else if (res.data && typeof res.data === "object") {
      const firstArr = Object.values(res.data).find((v) => Array.isArray(v));
      rawList = firstArr || [];
    }
    cachedSdList = rawList
      .filter((item) => item && typeof item === "object" && item.id != null)
      .map((item) => ({
        id: Number(item.id),
        name: String(item.name || `ID ${item.id}`).trim(),
      }));
    cachedSdListAt = now;
  }

  const q = String(queryText || "").trim().toLowerCase();
  const filtered = q
    ? cachedSdList.filter(
        (sd) => String(sd.id).includes(q) || sd.name.toLowerCase().includes(q)
      )
    : cachedSdList;

  return {
    ok: true,
    total_count: filtered.length,
    items: filtered.slice(0, limit),
  };
}

async function handleAction(action, payload = {}) {
  switch (action) {
    case "PING": {
      const cfg = await getConfig();
      return {
        installed: true,
        version: chrome.runtime.getManifest().version,
        configured: Boolean(cfg.baseUrl && cfg.apiKey),
        distintaConfigured: Boolean(cfg.distintaBaseUrl && cfg.distintaToken),
        baseUrl: cfg.baseUrl,
        saProject: cfg.saProject,
        saTrackerId: cfg.saTrackerId,
        debtProject: cfg.debtProject,
        debtTrackerId: cfg.debtTrackerId,
        distintaBaseUrl: cfg.distintaBaseUrl,
      };
    }

    case "GET_CONFIG":
      return await getConfig();

    case "SAVE_CONFIG":
      return await saveConfig(payload);

    case "TEST_CONNECTION": {
      const res = await redmineRequest("/users/current.json", {
        baseUrlOverride: payload.baseUrl,
        apiKeyOverride: payload.apiKey,
      });
      return { ok: true, url: res.url, user: res.data.user || res.data };
    }

    case "FETCH_ISSUES": {
      const cfg = await getConfig();
      const query = {
        project_id: payload.project_id ?? cfg.saProject,
        tracker_id: payload.tracker_id,
        status_id: payload.status_id ?? "open",
        limit: payload.limit ?? 25,
        offset: payload.offset ?? 0,
        sort: payload.sort ?? "updated_on:desc",
      };
      const res = await redmineRequest("/issues.json", {
        query,
        baseUrlOverride: payload.baseUrl,
        apiKeyOverride: payload.apiKey,
      });
      return {
        ok: true,
        url: res.url,
        total_count: res.data.total_count ?? (res.data.issues || []).length,
        offset: res.data.offset ?? 0,
        limit: res.data.limit ?? query.limit,
        issues: res.data.issues || [],
      };
    }

    case "FETCH_ISSUE": {
      if (!payload.issue_id) throw new Error("Parametro issue_id mancante.");
      const res = await redmineRequest(`/issues/${encodeURIComponent(payload.issue_id)}.json`, {
        query: { include: payload.include || "relations,journals,attachments" },
        baseUrlOverride: payload.baseUrl,
        apiKeyOverride: payload.apiKey,
      });
      return { ok: true, url: res.url, issue: res.data.issue || res.data };
    }

    case "DISTINTA_GET_SD": {
      return await getSolutionDesign(payload.sd_id, {
        baseUrlOverride: payload.distintaBaseUrl,
        tokenOverride: payload.distintaToken,
      });
    }

    case "DISTINTA_SEARCH_SD": {
      return await searchSolutionDesigns(payload.query || "", {
        limit: payload.limit || 30,
        forceRefresh: Boolean(payload.forceRefresh),
      });
    }

    default:
      throw new Error(`Azione non supportata: ${action}`);
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || message.channel !== "CTRL_REDMINE_BRIDGE") {
    return false;
  }
  handleAction(message.action, message.payload)
    .then((result) => sendResponse({ ok: true, result }))
    .catch((err) => sendResponse({ ok: false, error: err?.message || String(err) }));
  return true;
});
