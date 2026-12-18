# CTRL Solution · Redmine Bridge (Estensione Chrome / Edge)

Estensione **Manifest V3** in sola lettura che permette di interrogare Redmine aziendale (`https://redmine.gbm.lan`) direttamente dal browser dell'utente connesso in intranet/VPN, facendo da ponte sicuro verso CTRL Solution (anche quando l'app gira in locale o su Azure).

## Caratteristiche
- **Zero dipendenze / zero build**: pronta da caricare così com'è.
- **Sola lettura (`GET`)**: non modifica né crea ticket su Redmine.
- **API Key solo locale**: salvata in `chrome.storage.local` (mai sincronizzata su cloud e non leggibile in chiaro dalle pagine web). Se lasciata vuota, utilizza automaticamente i cookie della sessione Redmine già aperta nel browser.
- **Test integrato nel popup**: verifica `/users/current.json`, `richieste-sa` (`tracker_id=259`), `gestione-debito-tecnico` o un singolo ticket (es. `#313868`) con pulsante *Copia JSON* per ispezionare gli ID dei `custom_fields`.

## Installazione (Chrome o Microsoft Edge)

1. Apri `chrome://extensions` (o `edge://extensions`).
2. Attiva **Modalità sviluppatore** (in alto a destra / a sinistra).
3. Clicca **Carica estensione non pacchettizzata** (*Load unpacked*).
4. Seleziona la cartella `browser-extension` di questo repository.
5. Fissa l'estensione nella barra del browser e clicca sull'icona **CTRL Solution · Redmine Bridge**.

## Primo test su Redmine

1. Verifica l'URL (`https://redmine.gbm.lan`).
2. Inserisci la tua **API Key Redmine** (su Redmine: *Il mio account* → colonna destra → *Chiave di accesso API* → *Mostra*). *(In alternativa puoi lasciarla vuota se sei già loggato su Redmine nello stesso browser).*
3. Clicca **Test connessione**: dovresti vedere il tuo nome utente Redmine.
4. Clicca **Prova Richieste SA**, **Prova Debito Tecnico** oppure inserisci `313868` e clicca **Leggi singolo #**.

## Protocollo Bridge per CTRL Solution (M10)

La pagina CTRL Solution comunica con l'estensione tramite `window.postMessage` sul canale `CTRL_REDMINE_BRIDGE`:

```js
window.postMessage({
  channel: "CTRL_REDMINE_BRIDGE",
  source: "ctrl-solution-app",
  requestId: "req-1",
  action: "FETCH_ISSUES", // PING | TEST_CONNECTION | FETCH_ISSUES | FETCH_ISSUE
  payload: { project_id: "gestione-debito-tecnico", status_id: "open", limit: 25 }
}, "*");
```
