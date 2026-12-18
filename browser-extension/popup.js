const CHANNEL = "CTRL_REDMINE_BRIDGE";

const $ = (id) => document.getElementById(id);

const statusBox = $("status-box");
const outputBox = $("output-box");
const outputTitle = $("output-title");
const outputPre = $("output-pre");

let lastJsonText = "";

function send(action, payload = {}) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendMessage({ channel: CHANNEL, action, payload }, (res) => {
      if (chrome.runtime.lastError) {
        reject(new Error(chrome.runtime.lastError.message));
        return;
      }
      if (!res?.ok) {
        reject(new Error(res?.error || "Errore sconosciuto"));
        return;
      }
      resolve(res.result);
    });
  });
}

function showStatus(type, text) {
  statusBox.className = `status ${type}`;
  statusBox.textContent = text;
}

function showOutput(title, data) {
  lastJsonText = JSON.stringify(data, null, 2);
  outputTitle.textContent = title;
  outputPre.textContent = lastJsonText;
  outputBox.classList.remove("hidden");
}

function readFormValues() {
  return {
    baseUrl: $("baseUrl").value.trim(),
    apiKey: $("apiKey").value.trim(),
    saProject: $("saProject").value.trim(),
    saTrackerId: $("saTrackerId").value.trim(),
    debtProject: $("debtProject").value.trim(),
    debtTrackerId: $("debtTrackerId").value.trim(),
    distintaBaseUrl: $("distintaBaseUrl").value.trim(),
    distintaToken: $("distintaToken").value.trim(),
  };
}

async function ensureHostPermission(urlStr) {
  try {
    if (!urlStr) return;
    const origin = `${new URL(urlStr).origin}/*`;
    const has = await chrome.permissions.contains({ origins: [origin] });
    if (!has) {
      await chrome.permissions.request({ origins: [origin] });
    }
  } catch {
    // ignore
  }
}

async function loadInitialConfig() {
  const cfg = await send("GET_CONFIG");
  $("baseUrl").value = cfg.baseUrl || "https://redmine.gbm.lan";
  $("apiKey").value = cfg.apiKey || "";
  $("saProject").value = cfg.saProject || "richieste-sa";
  $("saTrackerId").value = cfg.saTrackerId || "259";
  $("debtProject").value = cfg.debtProject || "gestione-debito-tecnico";
  $("debtTrackerId").value = cfg.debtTrackerId || "";
  $("distintaBaseUrl").value = cfg.distintaBaseUrl || "https://deploy.gbm.lan";
  $("distintaToken").value = cfg.distintaToken || "";
}

$("config-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
    await ensureHostPermission(vals.distintaBaseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("ok", "Configurazione salvata localmente nel browser.");
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-test").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", "Connessione a Redmine in corso...");
    const res = await send("TEST_CONNECTION", vals);
    const fullName =
      [res.user?.firstname, res.user?.lastname].filter(Boolean).join(" ") ||
      res.user?.login ||
      "utente autenticato";
    showStatus("ok", `Redmine OK! Autenticato come: ${fullName} (id ${res.user?.id ?? "n.d."}).`);
    showOutput("Utente Redmine", res.user);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-test-distinta").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.distintaBaseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", "Connessione a Distinta:Next (SD #1322) in corso...");
    const res = await send("DISTINTA_GET_SD", {
      sd_id: "1322",
      distintaBaseUrl: vals.distintaBaseUrl,
      distintaToken: vals.distintaToken,
    });
    showStatus(
      "ok",
      `Distinta OK! SD #${res.id}: "${res.name}" (${res.configurationItems.length} CI).`
    );
    showOutput(`Solution Design #${res.id}`, res);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-sa").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura ticket ${vals.saProject}...`);
    const res = await send("FETCH_ISSUES", {
      project_id: vals.saProject,
      tracker_id: vals.saTrackerId,
      status_id: "open",
      limit: 5,
    });
    showStatus("ok", `Richieste SA OK: ${res.total_count} ticket aperti.`);
    showOutput(`Richieste SA (${res.issues.length}/${res.total_count})`, res.issues);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-debt").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura ticket ${vals.debtProject}...`);
    const res = await send("FETCH_ISSUES", {
      project_id: vals.debtProject,
      tracker_id: vals.debtTrackerId || undefined,
      status_id: "open",
      limit: 5,
    });
    showStatus("ok", `Debito Tecnico OK: ${res.total_count} ticket aperti.`);
    showOutput(`Debito Tecnico (${res.issues.length}/${res.total_count})`, res.issues);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-sd").addEventListener("click", async () => {
  const raw = $("singleSdId").value.trim();
  const match = raw.match(/solution_designs\/(\d+)/) || raw.match(/^(\d+)$/);
  if (!match) {
    showStatus("err", "Inserisci un ID Solution Design (es. 1322) o un link Distinta.");
    return;
  }
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.distintaBaseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura Solution Design #${match[1]} da Distinta:Next...`);
    const res = await send("DISTINTA_GET_SD", {
      sd_id: match[1],
      distintaBaseUrl: vals.distintaBaseUrl,
      distintaToken: vals.distintaToken,
    });
    showStatus(
      "ok",
      `Distinta OK! SD #${res.id}: "${res.name}" (${res.configurationItems.length} CI, Redmine project: ${res.redmineProjectId || "n.d."}).`
    );
    showOutput(`Solution Design #${res.id}`, res);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-copy").addEventListener("click", async () => {
  if (!lastJsonText) return;
  await navigator.clipboard.writeText(lastJsonText);
  showStatus("ok", "JSON copiato negli appunti.");
});

loadInitialConfig().catch((err) => showStatus("err", err.message));
