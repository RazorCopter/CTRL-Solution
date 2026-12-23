# Handover M10 + M11 — Integrazione Redmine / Distinta:Next, Excel v2, purge

> **Milestone**: M10 (Redmine & UX) e M11 (Distinta:Next, Excel v2, purge) · **Stato**: **FATTO**
> (rilascio interno, ambiente di laboratorio) · **Versioni rilasciate**: 1.3.1 → 2.0.0 → 2.1.0 → 2.1.1 (poi 2.2.0 con M12)
>
> Documento ricostruito **ispezionando il codice** (non i recap dei blocchi). Dove un punto non è
> verificabile dal codice è dichiarato. La remediation successiva è in `docs/HANDOVER_M12.md`.

---

## 1. Contesto e decisioni

| Tema | Decisione |
|---|---|
| Ambiente | **Laboratorio / demo**. M10/M11/M12 non sono in produzione; il deploy è fuori dal perimetro dello sviluppo. |
| Autenticazione | Login applicativo a sessione Django. **SSO Entra ID futuro**: `core/auth/providers.py` non va toccato fino ad allora (cfr. IL-055). |
| Redmine | **Master del dato** per i debiti tecnici; CTRL è in **sola lettura** verso Redmine (nessuna scrittura, D6 di M12). |
| Purge | La cancellazione totale dei progetti (report PDF inclusi) è **voluta**: serve a rifare un re-import Excel pulito in laboratorio. Non va "corretta". |
| Sicurezza dell'estensione | Rimandata a un **audit** dedicato (vedi §3.6 e §6): non è stata irrobustita in M10/M11/M12. |

---

## 2. Cosa è stato fatto

### 2.1 Redmine Bridge (estensione browser) — M10

Estensione **Manifest V3** Chrome/Edge in `browser-extension/` (v0.3.0 al momento di M11), zero
build, caricabile non pacchettizzata; lo ZIP scaricabile è `frontend/public/ctrl-redmine-bridge.zip`.

- **Perché esiste**: Redmine (`redmine.gbm.lan`) e Distinta (`deploy.gbm.lan`) sono raggiungibili solo
  dalla rete/VPN dell'utente; il server CTRL (anche su Azure) non li vede. Il browser dell'utente fa da ponte.
- **Protocollo**: la pagina CTRL parla con `content.js` via `window.postMessage` sul canale
  `CTRL_REDMINE_BRIDGE` (`source: "ctrl-solution-app"` → risposta `source: "ctrl-solution-extension"`),
  e `content.js` inoltra al service worker `background.js`.
- **Azioni** (`background.js::handleAction`): `PING`, `TEST_CONNECTION`, `FETCH_ISSUES`
  (`limit`/`offset`/`status_id`/`tracker_id`/`project_id`/`sort`), `FETCH_ISSUE`, `DISTINTA_GET_SD`,
  `DISTINTA_SEARCH_SD`. `GET_CONFIG`/`SAVE_CONFIG` sono **bloccate** dal content script (solo popup).
- **Credenziali**: API key Redmine e token Distinta in `chrome.storage.local` (mai sincronizzate).
  Senza chiave si usano i cookie di sessione (`credentials: "include"`).
- **Sola lettura**: Redmine solo `GET`; Distinta usa `POST /graphql` ma solo per la query `solutionDesign`
  e `GET /api/solution_designs`.
- **Lato frontend**: `frontend/src/lib/redmineBridge.ts` (client + helper `getCustomField`,
  `normalizeRedmineId`, `extractDistintaSdId`), `components/RedmineBridgeWizard.tsx` (micro-wizard
  di installazione/verifica all'avvio, con rilevamento `data-ctrl-redmine-bridge="ready"`).
- **Fix di stabilità** (log commit M10): timeout di risveglio del service worker MV3 (2500 ms) e gestione
  del reload del content script ("premi F5 per ricollegarla").

### 2.2 `UserRedmineSettings` — M10

- Modello `core.UserRedmineSettings` (migrazioni `core.0002`, `core.0003`): 1:1 con l'utente, con
  `base_url`, `api_key_encrypted` (+ `api_key_last4`), `sa_project`/`sa_tracker_id` (default
  `richieste-sa` / `259`), `debt_project`/`debt_tracker_id` (default `gestione-debito-tecnico`),
  `connection_mode` (`AUTO` | `BRIDGE` | `DIRECT`). Storico `simple_history` che **esclude** la chiave cifrata.
- API (`api/auth_views.py`): `RedmineSettingsView` (GET/PUT; la chiave è write-only, si restituisce
  solo `has_api_key` e `last4`; `clear_api_key` per cancellarla) e `RedmineSettingsTestView`
  (verifica diretta lato server `GET /users/current.json`, per quando l'app gira in intranet).
  Audit `user.redmine_settings_updated` senza segreti.
- Cifratura: `core/secrets.py` (`encrypt_secret`/`decrypt_secret`).
- UI: pagina `/impostazioni` (`features/settings/PersonalSettingsPage.tsx`).
- Test: `backend/tests/test_m10_redmine_settings.py`.

### 2.3 Funzioni Redmine in CTRL — M10

- **Intake**: pannello "Richieste SA" (`features/intake/RedmineTicketsPanel.tsx`) = vista live in sola
  lettura dei ticket Redmine in `/intake`, **separata dai progetti**; import in Intake con auto-mapping
  di Ufficio Change, Architetto e CI. Codice `TKT-AAAA-NNN` per le richieste (`domain/census.py`),
  escluse da `/progetti` fino alla promozione al gate G1; cancellazione dalla coda Intake.
- **Debiti**: tab "Quadratura Redmine" in `/debiti` (`features/governance/RedmineDebtSyncPanel.tsx`):
  confronto debiti Redmine ↔ CTRL (buckets: da importare, allineati, mismatch, solo in CTRL),
  import dei debiti con owner obbligatorio e categoria valida (fix `DOCUMENTALE`). Modale di dettaglio
  debito completo con link a Redmine.
- Evoluzione in M12 (Task 5): vedi `HANDOVER_M12.md` §Task 5.

### 2.4 Distinta:Next — M11

- **Campi su `Project`** (`projects.0005`, `projects.0006`): `distinta_sd_id`, `distinta_sd_url`,
  `subproject_name`, `redmine_project_id`; esposti da `api/project_views.py`.
- **Aggancio SD**: `features/projects/DistintaSdPicker.tsx` (ricerca SD per id/nome tramite
  `DISTINTA_SEARCH_SD`, cache 5 min nell'estensione, fino a 15000 SD; recupero CI dal SD con
  `DISTINTA_GET_SD`), usato in "Nuovo progetto" e in Panoramica.
- **Sync CI** (`domain/census.py::sync_distinta_cis`): crea/associa `ApplicationCI` con
  `domain_area="Distinta"`; vedi M12 Task 6 per codice `DIST-<id>`/`SLUG-hash6` e orfani.
- Pulsante "Test Distinta" accanto a "Test Redmine" nel popup dell'estensione.

### 2.5 Excel v2 — M11

Parser `importers/controlli_parser.py` + apply `importers/controlli_apply.py` (rilevamento automatico del layout, il v1 resta supportato):

- **Foglio "Controlli Template" v2**: `A5 == "Codice controllo"`, righe da 6 con A=codice, B=testo, C=scopo, D=priorità. Il layout v1 (righe 6..20 verificate contro `SEED_2026_1`) resta il fallback. Se il foglio manca: anomalia IMP-17.
- **Foglio progetto v2**: `A1 == "Progetto DISTINTA"` (B1 = `"<id> <nome>"`, es. `1308 Adeguamento BCBS239: RISK`, interpretato da `parse_distinta_header`), `A2 = SOTTO-PROGETTO` (B2), intestazioni da riga 3, date/architetto/PM/ufficio righe 4-7, controlli dalla riga 8.
- Nome progetto v2 = `"<nome SD> — <sotto-progetto>"` se entrambi presenti. Il `distinta_sd_id` e l'URL `https://deploy.gbm.lan/admin/solution_designs/<id>?locale=it` vengono salvati sul progetto (**URL Distinta hardcoded** in `controlli_apply.py`).
- `to_date` accetta anche annotazioni tipo `"01/12/2026 [PRODUZIONE]"`.
- Fix M11: i progetti importati ricevono `lifecycle_phase=ANALISI` e sono visibili in `/progetti` come attivi.
- Test: `backend/tests/test_m11_excel_v2_and_purge.py`.

### 2.6 Purge progetti (Admin) — M11

- **Endpoint** `POST /api/v1/system/purge-projects` (`api/system_views.py::PurgeProjectsView`), permesso `backups.manage` (Admin), conferma testuale esatta `"ELIMINA TUTTI I PROGETTI"` + `reason` ≥ 5 caratteri (altrimenti `RuleViolation("ADMIN")`).
- **Dominio** `domain/system_admin.py::purge_all_projects`: in una transazione imposta `SET LOCAL app.allow_admin_purge = 'on'` (solo PostgreSQL), cancella `reports_reportfile` e `reports_reportsnapshot`, poi per ogni progetto debiti, decisioni Board, sessioni, progetto, infine tutti gli `ImportBatch`. Audit `admin.projects_purged` (primi 50 codici).
- **Trigger**: migrazione `reports.0003_allow_admin_purge_setting` modifica il trigger di immutabilità degli snapshot (IL-044) per consentire il `DELETE` **solo** con quel setting di sessione attivo.
- **UI**: pulsante con dialog di conferma in Amministrazione → Database & Backup (`features/admin/DatabaseBackupPanel.tsx`).

---

## 3. File chiave

| Area | File |
|---|---|
| Estensione | `browser-extension/{manifest.json,background.js,content.js,popup.*,README.md}`, `frontend/public/ctrl-redmine-bridge.zip` |
| Client bridge | `frontend/src/lib/redmineBridge.ts`, `frontend/src/components/RedmineBridgeWizard.tsx` |
| Impostazioni | `backend/core/models.py::UserRedmineSettings`, `backend/api/auth_views.py`, `backend/core/secrets.py`, `frontend/src/features/settings/PersonalSettingsPage.tsx` |
| Intake / debiti Redmine | `frontend/src/features/intake/RedmineTicketsPanel.tsx`, `frontend/src/features/governance/RedmineDebtSyncPanel.tsx` |
| Distinta | `frontend/src/features/projects/DistintaSdPicker.tsx`, `backend/domain/census.py`, `backend/projects/models.py` |
| Excel v2 | `backend/importers/controlli_parser.py`, `backend/importers/controlli_apply.py` |
| Purge | `backend/domain/system_admin.py`, `backend/api/system_views.py`, `backend/reports/migrations/0003_allow_admin_purge_setting.py` |
| Test | `test_m10_redmine_settings.py`, `test_m11_excel_v2_and_purge.py` |

---

## 4. Limiti noti

1. **Redmine è raggiungibile solo via browser** (bridge) o via connessione diretta dal server se in intranet: nessuna integrazione server-to-server pianificata né sincronizzazione schedulata.
2. **Sola lettura**: nessuna scrittura su Redmine/Distinta (decisione D6). I debiti "solo in CTRL" vanno creati a mano su Redmine.
3. **Dipendenza dall'estensione** installata e configurata per ogni utente; ricarica dell'estensione ⇒ F5 sulla pagina.
4. **Host hardcoded** `redmine.gbm.lan` / `deploy.gbm.lan` (manifest, default di `background.js`, URL SD nell'importer): da parametrizzare se cambia l'ambiente.
5. **Il purge è non reversibile** e cancella anche i report PDF; non esiste un "undo" (usare il backup applicativo prima).
6. **Sicurezza dell'estensione non verificata** (§6).
7. `RedmineSettingsTestView` effettua una richiesta HTTP verso un URL scelto dall'utente (rischio SSRF): perimetro dell'audit.
8. Test backend dipendenti da PostgreSQL (trigger, `pg_dump`, `SET CONSTRAINTS`, `SET LOCAL`): la suite su SQLite non li esercita; il purge completo con trigger va verificato su PostgreSQL.

---

## 5. Decisioni (riepilogo)

- **Ambiente di laboratorio**: l'hardening di produzione resta quello di M5; M10-M12 non sono stati rilasciati.
- **SSO Entra ID futuro**: nessun lavoro sull'autenticazione in M10-M12.
- **Purge voluta**: resta com'è, incluso l'effetto sui report.
- **Sicurezza estensione rimandata ad audit**: nessuna modifica a `content.js`/`manifest.json` in M12.

## 6. Da includere nell'audit di sicurezza (non trattato)

Evidenze dall'ispezione del codice, **non** corrette in M10-M12:

- `manifest.json`: `content_scripts` su `https://*/*` e `http://*/*` (e `optional_host_permissions` sugli stessi pattern): lo script gira su qualunque sito.
- `content.js`: accetta messaggi da qualunque pagina dello stesso `window` (controlla solo `event.source`, non l'origine), e risponde con `postMessage(..., "*")`; ogni pagina in cui è iniettato può quindi invocare `FETCH_ISSUES`/`FETCH_ISSUE`/`DISTINTA_*` con le credenziali dell'utente.
- `background.js`: `baseUrlOverride`/`apiKeyOverride` arrivano dal payload della pagina (le richieste GET partono verso l'URL indicato).
- `RedmineSettingsTestView`: SSRF potenziale.
- Cifratura `core/secrets.py`: gestione chiave da rivedere.

## 7. Come verificare

- Backend (SQLite o PostgreSQL): `pytest backend/tests/test_m10_redmine_settings.py backend/tests/test_m11_excel_v2_and_purge.py`.
- Purge e trigger: solo con PostgreSQL di sviluppo.
- Bridge: installare l'estensione, aprire `/impostazioni`, "Test connessione", poi `/intake` (Richieste SA) e `/debiti` (Quadratura Redmine).
