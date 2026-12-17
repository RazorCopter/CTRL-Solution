# 02 · Backend, Moduli di Dominio e API v1

## 1. Organizzazione del codice (`backend/`)

Il backend segue una separazione netta:
- **Modelli** (`<app>/models.py`): schema DB, vincoli e validazioni di base.
- **Dominio** (`backend/domain/*.py`): logica di business pura/transazionale senza dipendenze HTTP; solleva `DomainError` / `RuleViolation` (gestite da `core.exceptions.problem_detail_handler` in formato RFC 7807).
- **API** (`backend/api/*.py`): serializzazione, permessi (`core/permissions.py`), paginazione a cursore (`StandardCursorPagination`), lock ottimistico (`concurrency.py`), delega al dominio.

### Mappa dei moduli di dominio (`backend/domain/`)

| Modulo | Responsabilità |
|---|---|
| `census.py` | Censimento progetto, generazione codice `SOL-AAAA-NNN`, inizializzazione `ProjectControl` da catalogo pubblicato, prima sessione |
| `sessions.py` | Creazione sessione (con copia-avanti R2), salvataggio bozza, esecuzione (R1/R4/R7), annullamento, pianificazione batch |
| `governance.py` | Gestione `TechnicalDebt` (apertura/chiusura) e `BoardDecision` (richiesta escalation, decisione/modifica con motivo ≥ 5 char e audit `board.decision_changed`) |
| `closure.py` | Calcolo checklist R5, richiesta chiusura, approvazione/rifiuto (aggiorna fase a `CHIUSURA` e gate G6 per R9) |
| `lifecycle.py` | (M6.B2) Ciclo di vita E2E: intake/triage G1 (R8 + R3), coerenza stato↔fase (R9), valutazione gate G1–G6 & override Lead (R10), ritorno fase (R11), riassegnazione tracciata (R12), correzione massiva fasi (Q6) |
| `deliverables.py` | (M7.B1) Deliverable architetturali: approvazione Solution Design (`deliverables.approve`), auto-numerazione ADR, decisioni su Deroghe |
| `timeline.py` | (M7.B3) Feed cronologico unificato di progetto con whitelist esplicita (`TIMELINE_ACTION_WHITELIST`, mai eventi admin/auth/backup/import) |
| `effort.py` | (M8.B1) Effort stime & consuntivo (R13: `0 < hours <= 24`, IL-043: separazione `effort.view_aggregate` vs `effort.view_team`) |
| `lifecycle_kpi.py` | (M8.B2) Motore KPI E2E a query fisse (pipeline fasi, scadenze debiti multi-origine/RAID/deroghe, effort aggregato, carico team IL-043) |
| `kpi.py` | Motore KPI puro: `load_portfolio()` (query fisse, esclude archiviati), `compute_dashboard()`, formule IAA/readiness/aging/trend/copertura/effort |
| `kpi_present.py` | Presentazione deterministica del risultato di `compute_dashboard()` (percentuali 2 decimali, date ISO, nessun float) — condivisa da API M3 e snapshot M4 |
| `report_payload.py` | Assemblatori dei payload canonici `PORTFOLIO` e `PROJECT` a partire da `kpi`/`kpi_present` |
| `reports.py` | Creazione `ReportSnapshot` (con `payload_sha256`), verifica integrità, orchestrazione `render_snapshot()`, registrazione `ReportFile` (`READY`/`FAILED`), `read_verified()`, `safe_error()` |
| `project_admin.py` | (M5) `deletion_blockers()`, `hard_delete_project()`, `archive_project()` / `unarchive_project()` |
| `system_admin.py` | (M5) Stato DB/MEDIA_ROOT/report/import, invocazione backup applicativo, verifica integrità SHA-256, piano di ripristino CLI |

### Altri package chiave
- `backend/importers/`: `controlli_parser.py` (parsing puro Excel), `controlli_apply.py` (preview, apply idempotente con snapshot pre-import, rollback), `anomaly_report.py`.
- `backend/exporters/xlsx.py`: export Excel del singolo progetto e del portafoglio.
- `backend/reports/render/`: renderer PDF ReportLab (`document.py`, `styles.py`, `components.py`, `charts.py`, `portfolio.py`, `project.py`) + asset locali (`assets/fonts/Inter-*.ttf`, `assets/logo.png`). **Zero query DB e zero import da `api/`**.

## 2. Mappa completa Endpoint `/api/v1/`

Fonte: `backend/api/urls.py` (OpenAPI live su `/api/v1/schema` e `/api/v1/docs`; healthcheck non autenticato su `/health`).

| Area | Endpoint | View / File | Note e permessi |
|---|---|---|---|
| **Auth** | `POST /auth/login`, `POST /auth/logout`, `GET /auth/session` | `auth_views.py` | Session cookie + CSRF (`ag_csrftoken`); login throttled (`10/min`) |
| **KPI** | `GET /kpi/dashboard`, `GET /kpi/lifecycle` | `kpi_views.py` | `portfolio.read`; `/kpi/lifecycle` include `team_workload` solo per `effort.view_team` (IL-043) |
| **KPI Settings** | `GET / PATCH /kpi/settings` | `kpi_views.py` | Lettura tutti; `PATCH` solo Admin + lock ottimistico + audit |
| **Progetti** | `CRUD /projects`, `POST /projects/:id/archive`, `unarchive`, `PATCH /:id/controls`, `POST /plan-batch` | `project_views.py` | `DELETE`/`archive`/`unarchive` solo `projects.delete` (Admin); lista esclude archiviati di default (`?archived=true`) |
| **Progetti (viste)** | `GET /projects/:id/matrix`, `GET /projects/export`, `GET /projects/:id/export` | `project_views.py` | Matrice controlli×sessioni; export `.xlsx` (`exports.run`) |
| **Chiusura** | `GET /projects/:id/closure`, `POST .../closure/request`, `approve`, `reject` | `project_views.py` | Checklist R5; `closure.request` / `closure.approve` |
| **Sessioni** | `GET/POST /projects/:id/sessions`, `GET/PATCH /sessions/:id`, `POST /sessions/:id/save`, `execute`, `cancel` | `project_views.py` | `sessions.execute_own` (o Lead/Admin); R1/R2/R4/R7 |
| **Evidenze** | `POST /assessments/:id/evidences`, `DELETE /evidences/:id`, `GET /evidences/:id/download` | `project_views.py` | Upload max 10 MB, whitelist estensioni; download autenticato con `nosniff` |
| **Governance** | `CRUD /debts`, `POST /debts/:id/close`, `GET /debts/schedule`, `CRUD /board` | `governance_views.py` | `debts.manage`, `board.record` (richiesta), `board.decide` (decisione/modifica) |
| **Catalogo** | `CRUD /catalog/versions` (`changelog`, `diff`, `publish`, `retire`), `CRUD /catalog/definitions` | `catalog_views.py` | `catalog.manage`; immutabile dopo `publish` (R6) |
| **Anagrafiche** | `CRUD /registry/suppliers`, `offices`, `persons`, `applications`, `GET /registry/architects` | `views.py`, `project_views.py` | `registry.manage`; `DELETE` elimina se non referenziato, altrimenti disattiva |
| **Ciclo di vita (M6)** | `GET/POST /intake`, `POST /intake/:id/triage`, `GET /projects/:id/lifecycle`, `POST /projects/:id/phase/advance`, `revert`, `GET /projects/:id/gates/:code`, `POST /projects/:id/assignments`, `GET/POST /projects/:id/stakeholders`, `PATCH/DELETE /stakeholders/:id`, `POST /lifecycle/phases/bulk-correct` | `lifecycle_views.py` | R8–R12 + Q6; `intake.submit`, `intake.triage`, `lifecycle.advance`, `gates.override`, lock ottimistico, `managed_in_app=True` (IL-012) |
| **Deliverable (M7)** | `GET/POST /projects/:id/designs|adrs|integrations|derogations`, `PATCH/DELETE /designs|adrs|integrations|derogations/:id`, `POST /designs/:id/approve`, `GET /designs/:id/download`, `POST /derogations/:id/decide` | `deliverable_views.py` | `deliverables.manage` / `deliverables.approve`; upload max 10 MB whitelist + `nosniff`/`no-store`; lock ottimistico |
| **RAID & Timeline (M7)** | `GET/POST /projects/:id/raid|minutes`, `PATCH/DELETE /raid|minutes/:id`, `POST /minutes/:id/create-action`, `GET /minutes/:id/download`, `GET /projects/:id/timeline` | `raid_views.py` | `raid.manage`; timeline solo `portfolio.read` con whitelist stretta |
| **Effort (M8)** | `CRUD /effort/entries`, `GET/PUT /projects/:id/effort`, `GET /effort/team` | `effort_views.py` | R13, IL-043 (`effort.log_own`, `effort.view_aggregate`, `effort.view_team` solo Lead/Admin) |
| **Import** | `GET /imports/batches`, `POST /imports/batches/preview`, `apply`, `POST /:id/rollback`, `GET/PATCH /imports/anomalies` | `import_views.py`, `views.py` | Riservato `imports.run` (Admin) |
| **Report PDF** | `GET/POST /reports`, `GET /reports/:id`, `POST /reports/:id/render`, `GET /reports/:id/download` | `report_views.py` | `reports.generate`; sincrono; download verifica SHA-256 + audit `report.downloaded` |
| **Admin utenti & Audit** | `GET/POST /admin/users`, `GET/PATCH /admin/users/:id`, `POST /admin/users/:id/password`, `GET/PUT /admin/roles/capabilities`, `GET /admin/audit` | `admin_views.py` | Riservato Admin (`users.manage` / `privileges.manage` / `IsAdminOnly`); `/admin/audit` paginato a cursore, filtrabile per utente (`user`/`actor`), periodo (`from`/`to`), area (`action`) e testo (`q`) |
| **Sistema & Backup** | `GET /system/status`, `GET/POST /system/backups`, `POST /system/backups/:id/verify`, `GET /system/backups/:id/restore-plan` | `system_views.py` | Riservato `backups.manage` (Admin); **nessun endpoint esegue restore o reset** |

## 3. Management commands (`backend/core/management/commands/`)

- `bootstrap_roles`: crea/allinea i 4 gruppi Django (`solution_architect`, `lead_solution`, `monitoraggio`, `admin`).
- `seed_demo_users`: crea gli utenti demo (`demo.architect|lead|monitoraggio|admin`) — rifiuta `DEBUG=False` senza bypass.
- `import_controlli_xlsx`: import CLI dell'Excel (`--dry-run`, `--as-of`, `--anomalies-xlsx`).
- `backup` / `restore`: backup/restore applicativo con `pg_dump`, archivio `MEDIA_ROOT`, manifest JSON e verifica SHA-256.
- `status_report`: riepilogo operativo non distruttivo (DB, storage, report, ultimo backup/import).
- `e2e_reset`: reset DB dedicato `archgate_e2e` prima dei test Playwright.
- `reset_test_environment --confirm <db>`: reset dati applicativi **solo in dev/test** (`ALLOW_TEST_RESET=true` e settings ≠ `config.settings.prod`), con backup preventivo verificato obbligatorio e rispetto di `ReportSnapshot.PROTECT`.
