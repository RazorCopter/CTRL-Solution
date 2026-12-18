/**
 * CTRL Solution · Redmine Bridge — Content Script
 *
 * Collega la pagina web CTRL Solution al service worker dell'estensione
 * tramite window.postMessage su un canale dedicato.
 */

const CHANNEL = "CTRL_REDMINE_BRIDGE";
const FROM_PAGE = "ctrl-solution-app";
const FROM_EXT = "ctrl-solution-extension";

// Marca il DOM in modo sincrono così la pagina sa che lo script è agganciato
try {
  document.documentElement.dataset.ctrlRedmineBridge = "ready";
} catch {
  /* ignore */
}

// Segnala alla pagina web che il bridge è disponibile
window.postMessage(
  {
    channel: CHANNEL,
    source: FROM_EXT,
    event: "READY",
  },
  "*"
);

window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const msg = event.data;
  if (!msg || msg.channel !== CHANNEL || msg.source !== FROM_PAGE) return;

  // Non permettiamo alla pagina web di leggere l'API key in chiaro
  if (msg.action === "GET_CONFIG" || msg.action === "SAVE_CONFIG") {
    window.postMessage(
      {
        channel: CHANNEL,
        source: FROM_EXT,
        requestId: msg.requestId,
        ok: false,
        error: "Configurazione gestibile solo dal popup dell'estensione.",
      },
      "*"
    );
    return;
  }

  try {
    chrome.runtime.sendMessage(
      {
        channel: CHANNEL,
        action: msg.action,
        payload: msg.payload || {},
      },
      (response) => {
        if (chrome.runtime.lastError) {
          const errMsg = chrome.runtime.lastError.message || "Errore estensione";
          const friendly = errMsg.toLowerCase().includes("invalidated")
            ? "Estensione aggiornata o ricaricata: premi F5 su questa pagina per ricollegarla."
            : errMsg;
          window.postMessage(
            {
              channel: CHANNEL,
              source: FROM_EXT,
              requestId: msg.requestId,
              ok: false,
              error: friendly,
            },
            "*"
          );
          return;
        }
        window.postMessage(
          {
            channel: CHANNEL,
            source: FROM_EXT,
            requestId: msg.requestId,
            ok: Boolean(response?.ok),
            result: response?.result,
            error: response?.error,
          },
          "*"
        );
      }
    );
  } catch (err) {
    const errMsg = err?.message || String(err);
    const friendly = errMsg.toLowerCase().includes("invalidated")
      ? "Estensione aggiornata o ricaricata: premi F5 su questa pagina per ricollegarla."
      : errMsg;
    window.postMessage(
      {
        channel: CHANNEL,
        source: FROM_EXT,
        requestId: msg.requestId,
        ok: false,
        error: friendly,
      },
      "*"
    );
  }
});
