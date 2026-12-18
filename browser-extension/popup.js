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
  };
}

async function ensureHostPermission(baseUrl) {
  try {
    const origin = `${new URL(baseUrl).origin}/*`;
    const has = await chrome.permissions.contains({ origins: [origin] });
    if (!has) {
      await chrome.permissions.request({ origins: [origin] });
    }
  } catch {
    // URL non valido o permesso già coperto da host_permissions
  }
}

async function loadInitialConfig() {
  const cfg = await send("GET_CONFIG");
  $("baseUrl").value = cfg.baseUrl || "";
  $("apiKey").value = cfg.apiKey || "";
  $("saProject").value = cfg.saProject || "richieste-sa";
  $("saTrackerId").value = cfg.saTrackerId || "259";
  $("debtProject").value = cfg.debtProject || "gestione-debito-tecnico";
  $("debtTrackerId").value = cfg.debtTrackerId || "";
}

$("config-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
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
    showStatus("ok", `Connessione OK! Autenticato come: ${fullName} (id ${res.user?.id ?? "n.d."}).`);
    showOutput("Utente corrente (/users/current.json)", res.user);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-sa").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura ticket ${vals.saProject} (tracker ${vals.saTrackerId})...`);
    const res = await send("FETCH_ISSUES", {
      project_id: vals.saProject,
      tracker_id: vals.saTrackerId,
      status_id: "open",
      limit: 5,
    });
    showStatus(
      "ok",
      `Richieste SA OK: trovati ${res.total_count} ticket aperti (mostrati i primi ${res.issues.length}).`
    );
    showOutput(`Richieste SA (${res.issues.length}/${res.total_count})`, res.issues);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-debt").addEventListener("click", async () => {
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura ticket ${vals.debtProject}...`);
    const res = await send("FETCH_ISSUES", {
      project_id: vals.debtProject,
      tracker_id: vals.debtTrackerId || undefined,
      status_id: "open",
      limit: 5,
    });
    showStatus(
      "ok",
      `Debito Tecnico OK: trovati ${res.total_count} ticket aperti (mostrati i primi ${res.issues.length}).`
    );
    showOutput(`Debito Tecnico (${res.issues.length}/${res.total_count})`, res.issues);
  } catch (err) {
    showStatus("err", err.message);
  }
});

$("btn-single").addEventListener("click", async () => {
  const issueId = $("singleIssueId").value.trim().replace(/^#/, "");
  if (!issueId) {
    showStatus("err", "Inserisci un numero di ticket (es. 313868).");
    return;
  }
  try {
    const vals = readFormValues();
    await ensureHostPermission(vals.baseUrl);
    await send("SAVE_CONFIG", vals);
    showStatus("info", `Lettura ticket #${issueId}...`);
    const res = await send("FETCH_ISSUE", { issue_id: issueId });
    showStatus("ok", `Ticket #${issueId} recuperato: ${res.issue?.subject || ""}`);
    showOutput(`Ticket #${issueId}`, res.issue);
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
