/**
 * CTRL Solution · Redmine Bridge — Service Worker (Manifest V3)
 *
 * Esegue le richieste REST verso Redmine aziendale (es. https://redmine.gbm.lan)
 * usando l'API Key salvata localmente in chrome.storage.local (mai sincronizzata su cloud).
 */

const DEFAULT_CONFIG = {
  baseUrl: "https://redmine.gbm.lan",
  apiKey: "",
  saProject: "richieste-sa",
  saTrackerId: "259",
  debtProject: "gestione-debito-tecnico",
  debtTrackerId: "",
};

function normalizeBaseUrl(url) {
  return (url || DEFAULT_CONFIG.baseUrl).trim().replace(/\/+$/, "");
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
    baseUrl: normalizeBaseUrl(partial.baseUrl ?? current.baseUrl),
  };
  await chrome.storage.local.set({ redmineConfig: next });
  return next;
}

async function redmineRequest(path, { query = {}, baseUrlOverride, apiKeyOverride } = {}) {
  const cfg = await getConfig();
  const baseUrl = normalizeBaseUrl(baseUrlOverride || cfg.baseUrl);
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

  const headers = {
    Accept: "application/json",
  };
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
      `Risposta non JSON da Redmine (${url.pathname}). Verifica che le REST API siano abilitate su Redmine e che l'API Key sia valida.`
    );
  }

  return {
    url: url.toString(),
    status: response.status,
    data,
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
        baseUrl: cfg.baseUrl,
        saProject: cfg.saProject,
        saTrackerId: cfg.saTrackerId,
        debtProject: cfg.debtProject,
        debtTrackerId: cfg.debtTrackerId,
      };
    }

    case "GET_CONFIG": {
      return await getConfig();
    }

    case "SAVE_CONFIG": {
      return await saveConfig(payload);
    }

    case "TEST_CONNECTION": {
      const res = await redmineRequest("/users/current.json", {
        baseUrlOverride: payload.baseUrl,
        apiKeyOverride: payload.apiKey,
      });
      return {
        ok: true,
        url: res.url,
        user: res.data.user || res.data,
      };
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
      if (!payload.issue_id) {
        throw new Error("Parametro issue_id mancante.");
      }
      const res = await redmineRequest(`/issues/${encodeURIComponent(payload.issue_id)}.json`, {
        query: { include: payload.include || "relations,journals,attachments" },
        baseUrlOverride: payload.baseUrl,
        apiKeyOverride: payload.apiKey,
      });
      return {
        ok: true,
        url: res.url,
        issue: res.data.issue || res.data,
      };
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
  return true; // risposta asincrona
});
