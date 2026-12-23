# STATO SVILUPPO - Controlli Solution

> File di ripresa del lavoro. **Aggiornarlo alla fine di ogni task/blocco** (riga di stato, commit, test, prossimo passo).
> Ultimo aggiornamento: 2026-12-23 - **M12 sviluppo completato (v2.2.0), regressione completa su PostgreSQL ancora da eseguire** (vedi `docs/HANDOVER_M12.md` §4). M10 e M11 fatte (`docs/HANDOVER_M10_M11.md`). Evolutiva M6–M9: **100% (15/15 blocchi)**, `docs/HANDOVER_M9.md`.

## 1. Come riprendere in 2 minuti

1. Leggi la sezione 3 (dove siamo) e la sezione 6 (prossimo passo).
2. Ambiente (Windows / PowerShell):
   - PostgreSQL portatile (porta 5434): `C:\dev\pg-download\extract17\pgsql\bin\pg_ctl.exe -D C:\dev\pgdata-solution -o "-p 5434" start`
   - venv: `C:\dev\solution-controls\.venv`
   - Backend test: `cd backend; ..\.venv\Scripts\python -m pytest -q -p no:cacheprovider` (~8 min, 311 test)
   - Solo M4: `... -m pytest -q -p no:cacheprovider tests/test_m4_snapshot.py tests/test_m4_snapshot_real.py tests/test_m4_render.py tests/test_m4_render_db.py tests/test_m4_render_real.py`
   - Anteprima PDF (sviluppo): `python scripts/render_preview.py <payload.json> --png --out <cartella>` (richiede pymupdf, solo dev)
   - Lint: `cd backend; ..\.venv\Scripts\python -m ruff check .`
   - Frontend: `npm run lint`, `npx tsc -b --noEmit`, `npx vitest run`, `npm run e2e` (Edge, DB `archgate_e2e`, backend 8100, Vite 8181)
   - Utenti demo: `demo.architect|lead|monitoraggio|admin`, password `ArchGate-Demo-2026!`
   - L'Excel reale `doc/ControlliSolution_2026.xlsx` e' gitignored: i test marcati `xlsx` si saltano se manca.
3. Verifica lo stato: `git status` (deve essere pulito) e `git log --oneline -5`.

## 2. Stack e regole di lavoro

- Backend Django 5.2 + DRF, Postgres; frontend React/Vite/TS; testo utente in italiano.
- Lavoro per milestone e per blocchi: Fase 1 (analisi) -> decisioni -> blocchi; commit atomico per blocco; `git status` pulito; test a ogni blocco; problemi non bloccanti in `docs/ISSUE_LOG.md`; niente over-engineering; niente lavoro della milestone successiva.
- Recap finale di ogni blocco: cosa fatto, test, valori, issue, hash commit, % completamento, proposta blocco successivo.
- Principio M4: i PDF NON ricalcolano KPI. Pipeline: `dominio KPI (compute_dashboard / present) -> ReportSnapshot (immutabile) -> view model -> renderer PDF`.

## 3. Stato per milestone

| Milestone | Stato | Commit chiave | Note |
|---|---|---|---|
| M0 Discovery | CHIUSA | - | `docs/00_DISCOVERY.md` |
| M1 Import + dominio base | CHIUSA | - | `docs/HANDOVER_M1.md` |
| M2a/M2b Censimento, sessioni, governance, chiusura, import UI | CHIUSA | `e2aa748` (IL-030) | `docs/HANDOVER_M2.md`, `HANDOVER_M2a.md` |
| M3 KPI e dashboard | CHIUSA (approvata) | `6f67708` B1, `4652561` B2, `b16fb06` B3, `cf1ca00` B4, `85fb172` chiusura | `docs/M3_KPI.md`, `docs/HANDOVER_M3.md` |
| M4 Report PDF | CHIUSA (APPROVATA) | B1 `204eed2`, B2 `eb3e66d`, B3 `3ce8979`, B4 `eebae17` | `docs/M4_REPORT.md`, `docs/M4_SNAPSHOT.md`, `docs/HANDOVER_M4.md` |
| M5 Hardening / deploy / code | **CHIUSA** | B1 `8fe7beb`, B2 `0bdceff`/`176ceeb`/`47b6ac4`, B2.2 Blocco A `6a9ae92`, B3 `8493e4b`, B2.2 Blocco B `eca5367`, B4 | `docs/M5_ASSESSMENT.md`, `docs/HANDOVER_M5.md`. Gate finale verde: backend 445/445, frontend 56/56 + build, E2E 20/20. |
| M6 Intake, Ciclo di Vita, Gate & Assegnazione | **CHIUSA** | B1 `d7773d6`, B2 `3d034d2`, B3 `268f89a`, B4 `ae4108d` | `docs/HANDOVER_M6.md`. |
| M7 Deliverable, Debito Esteso & RAID | **CHIUSA** | B1 `98d461d`, B2 `ee8fbf4`, B3 `2a9e125`, B4 `2b021a7`, B5 `3a86681` | `docs/HANDOVER_M7.md`. |
| M8 Effort & Cruscotti Lifecycle | **CHIUSA** | B1 `af422d9`, B2 `953a706`, B3 `cbc4a39`, B4 `e8a2dfd` | `docs/HANDOVER_M8.md`. |
| M9 Report PDF v2 & Chiusura Evolutiva | **CHIUSA** | B1 `322a43f`, B2 `3c4ce3e` | `docs/HANDOVER_M9.md`. Evolutiva M6–M9 completata al 100% (15/15). |
| M10 Integrazione Redmine & UX | **CHIUSA** (laboratorio, non in produzione) | `9d790c6`, `fd74f4d`, `c7d8fb3`, `2079afe`, `254674c`, `c413bf5`, `dd63909`, `0798e76` (bump 1.3.1) | Estensione Edge/Chrome `browser-extension/` (Redmine Bridge, sola lettura, ZIP scaricabile), micro-wizard all'avvio, pagina `/impostazioni` (`UserRedmineSettings` con API key cifrata), vista live `Richieste SA` in `/intake`, codice `TKT-AAAA-NNN`, tab `Quadratura Redmine` in `/debiti`, modale dettaglio debito. `docs/HANDOVER_M10_M11.md`. |
| M11 Distinta:Next, Excel v2 & Purge | **CHIUSA** (laboratorio, non in produzione) | `584aded` (bump 2.0.0), `caed002`, `0964ea6` (bump 2.1.0), `17febb3` (bump 2.1.1), `dec5afd` | Estensione v0.3.0 con Distinta:Next, campi SD su `Project` (`distinta_sd_id/url`, `subproject_name`), aggancio SD e sync CI, import Excel v2 (Codice controllo, Progetto DISTINTA, SOTTO-PROGETTO), purge totale Admin da UI (report inclusi, voluto). `docs/HANDOVER_M10_M11.md`. |
| M12 Remediation da assessment funzionale | **SVILUPPO COMPLETATO, regressione PostgreSQL DA ESEGUIRE** (v2.2.0) | *(nessun commit ancora: modifiche nel working tree)* | Task 1-7 del `docs/PIANO_AZIONE_M12.md`: archiviazione intake respinti (`projects.0007`), gate G3/G4/G5 legati ai deliverable, integrità approvazioni SD/ADR/deroghe, chiusura bypass (bulk→CHIUSURA R5, owner via PATCH R12, riapertura R3), quadratura debiti Redmine master (paginazione, `source=REDMINE`, «Allinea da Redmine»), sync CI Distinta senza collisioni, versione unica 2.2.0. Backend solo su SQLite: 550 passati, 19 falliti dipendenti da PostgreSQL; **Task 8 (`ci/run-all.sh --with-e2e`) non eseguito**. `docs/HANDOVER_M12.md`, IL-065…IL-083. |

## 3.1 Tracker Evolutiva M6–M9 (tutti i blocchi)

| Blocco | Stato | Modello / Effort | Commit | Dettaglio attività svolte / da svolgere |
|---|---|---|---|---|
| **M6.B1** · Modelli base, Intake, CI, Stakeholder & RBAC | **FATTO** | Neon · Medium | `d7773d6` | `ApplicationCI`, campi intake/fase su `Project`, `ProjectStakeholder`, `VerificationSession.lifecycle_phase`, app `lifecycle` (`ProjectPhaseTransition`, `StageGateEvaluation`, `ProjectAssignmentHistory`), migrazione Q6, 30 capability + `permissions.ts` |
| **M6.B2** · Dominio Fasi/Gate (R8–R12) & API | **FATTO** | Neon · Medium | `3d034d2` | `domain/lifecycle.py` (R8+R3, R9, R10, R11, R12, Q6), API `/intake`, fasi/gate, assegnazioni, stakeholder, `/registry/applications` (141/141 pytest) |
| **M6.B3** · UI Intake, Stepper Fasi, Stakeholder & CI | **FATTO** | Hydrogen · Medium | `268f89a` | Pagina `/intake` + triage G1, `ProjectLifecycleBar` + dialoghi gate/ritorno, stakeholder/CI, tab `Applicazioni / CI` in `/anagrafiche`, Vitest (62/62) + E2E `intake-to-gate.spec.ts` |
| **M6.B4** · Chiusura & Handover M6 | **FATTO** | Hydrogen · Light | `ae4108d` | `docs/HANDOVER_M6.md` + aggiornamento `STATO_SVILUPPO.md` |
| **M7.B1** · Deliverable Architetturali | **FATTO** | Hydrogen · Medium | `98d461d` | `SolutionDesign`, `ArchitecturalDecision` (ADR), `ProjectIntegration`, `StandardDerogation`, `domain/deliverables.py`, API CRUD + upload/download sicuro + approvazioni Lead |
| **M7.B2** · Debito Tecnico Esteso (R14/R14.b) | **FATTO** | Neon · High | `ee8fbf4` | `TechnicalDebt` multi-origine (`CONTROL\|ADR\|DEROGATION\|MANUAL`), `CheckConstraint` DB, invarianza KPI M3/v1 (IAA 65,91%), R14.b su R5 (111/111 pytest) |
| **M7.B3** · RAID Log, Verbali & Timeline | **FATTO** | Hydrogen · Medium | `2a9e125` | `MeetingMinute`, `RaidItem` (`R-001`/`A-001`), `create-action` da verbale, `domain/timeline.py` con whitelist stretta `TIMELINE_ACTION_WHITELIST` |
| **M7.B4** · UI Deliverable, Debiti Estesi, RAID & Timeline | **FATTO** | Hydrogen · Medium | `2b021a7` | Tab `Deliverable & ADR`, `RAID & Verbali`, `Timeline` su `ProjectDetailPage`, filtro/badge origine su `/debiti`, Vitest (63/63) + E2E `deliverables-raid-timeline.spec.ts` |
| **M7.B5** · Chiusura & Handover M7 | **FATTO** | Hydrogen · Light | `3a86681` | `docs/HANDOVER_M7.md` + tracker completo M6–M9 in `STATO_SVILUPPO.md` |
| **M8.B1** · Effort (Stime & Consuntivo) — Backend | **FATTO** | Hydrogen · Medium | `af422d9` | Modelli `EffortEstimate`, `EffortEntry`, `domain/effort.py` (R13, IL-043), API `/effort/entries`, `/projects/:id/effort`, `/effort/team` (57/57 pytest con security baseline) |
| **M8.B2** · Motore KPI Lifecycle & `/kpi/lifecycle` | **FATTO** | Neon · Medium | `953a706` | `domain/lifecycle_kpi.py` (pipeline fasi, scadenze multi-origine/RAID/deroghe, effort aggregato, `team_workload` solo `effort.view_team`), query fisse, 0 impatti su M3 |
| **M8.B3** · UI Effort & Cruscotto Pipeline/Carico | **FATTO** | Hydrogen · Medium | `cbc4a39` | Pagina `/effort` (mio effort + carico team IL-043), tab `Effort` su progetto, tab `Pipeline & Carico` su Home `/`, Vitest (65/65) + E2E `effort-lifecycle-kpi.spec.ts` |
| **M8.B4** · Chiusura & Handover M8 | **FATTO** | Hydrogen · Light | `e8a2dfd` | `docs/HANDOVER_M8.md` + aggiornamento `STATO_SVILUPPO.md` |
| **M9.B1** · Report PDF v2 (`schema_version="2"`) | **FATTO** | Neon · Medium | `322a43f` | `domain/report_payload.py` (`SCHEMA_VERSION="2"`, `GENERATOR_VERSION="reports-2.0"`, 0 float, sezioni `lifecycle`, `stakeholders`, `applications`, `deliverables`, `raid_open`, `debts_extended`, `effort_summary` aggregato IL-043) e `reports/render/project.py` (0 query, retrocompatibile con snapshot v1); 119/119 pytest M9.B1+M4 verdi |
| **M9.B2** · Regressione Finale, Security & Handover M9 | **FATTO** | Hydrogen · Light | *(questo commit)* | Regressione backend M6–M9 + M3/M4 reali (56/56 pytest), `ruff` + `pip check`, frontend (`lint`, `tsc`, `vitest` 65/65, `build`), `docs/HANDOVER_M9.md` |

**M0 CLOSED · M1 CLOSED · M2 CLOSED · M3 CLOSED · M4 CLOSED · M5 CLOSED — PROJECT RELEASE READY. M6–M9 CLOSED · M10–M11 FATTE · M12 in attesa di regressione su PostgreSQL (nessun deploy: M10/M11/M12 non sono in produzione).**

## 4. M4 - Report PDF: tracker dei task

Decisioni approvate (Fase 1) - non riaprire:

1. Renderer **ReportLab**, lato server, da snapshot; separazione netta snapshot -> renderer (il renderer deve essere sostituibile senza toccare dominio/API).
2. Scheda progetto **A4 landscape**.
3. Appendice A portafoglio opzionale, **default inclusa**: `include_project_appendix=true`, congelata nello snapshot.
4. Immutabilita': controllo applicativo + **trigger PostgreSQL** (minimale, testato). `ReportSnapshot` non aggiornabile/cancellabile. Un `ReportFile` READY non si sovrascrive: un rerender crea un nuovo `ReportFile`.
5. Permessi: `reports.generate` a Architect, Lead, Monitoraggio, Admin; nessun vincolo di appartenenza al progetto; generazione e download **auditati**.
6. Sezione Team **inclusa**, solo dati fattuali, dicitura "carico/presidio, non valutazione", nessun ranking qualitativo delle persone.
7. `as_of` storico ammesso (IL-038): avvertenza esplicita nel report per prossima verifica/Board = stato alla generazione.
8. Generazione sincrona (queue -> M5 solo se serve).
9. Font Inter locali e logo nel repository.
10. Niente tagged PDF (testo selezionabile, lingua e metadata, bookmark, stati con testo/simbolo oltre al colore).

Determinismo: requisito primario = snapshot immutabile + `payload_sha256` + `sha256` del PDF in `ReportFile`. Rigenerazione byte-identica desiderabile e da verificare, **non bloccante**.

| Blocco | Contenuto | Stato | Commit |
|---|---|---|---|
| Fase 1 | Analisi, decisioni | FATTO | - |
| **B1** Dominio e snapshot | ampliamenti dominio, assemblatori portafoglio e scheda progetto, `ReportSnapshot`/`ReportFile`, JSON canonico + `payload_sha256`, versioni schema/generatore, trigger immutabilita', test | FATTO, APPROVATO (279 test) | `204eed2` |
| B2 Renderer | ReportLab, font Inter, logo PNG, stili, grafici, indice, bookmark, header/footer; test rendering e riconciliazione testo PDF; controllo visivo | FATTO, APPROVATO (311 test backend) | `eb3e66d` |
| B3 API + UI | `POST /reports`, `GET /reports`, `GET /reports/:id`, `GET /reports/:id/download`, `POST /reports/:id/render` (retry); bottoni su dashboard e progetto; pagina Report; audit | FATTO, APPROVATO (118 test M4 backend, 48 test frontend) | `3ce8979` |
| B4 E2E + chiusura | E2E, `HANDOVER_M4.md`, `docs/M4_REPORT.md`, suite completa | FATTO, in attesa di approvazione (349 test backend, 48 Vitest, 18 E2E) | `git log --grep "M4 B4"` |

Checklist B1 (spuntare man mano):

- [x] Fix test M3 dipendenti dall'orologio (IL-042: debiti importati con `created_at` = oggi)
- [x] `present()` spostata in `domain/kpi_present.py` (API invariata)
- [x] Ampliamenti dominio: bloccanti per ufficio, debiti aperti/scaduti (elenco), Board in attesa (elenco), progetti senza go-live
- [x] App `reports`: `ReportSnapshot`, `ReportFile`, migrazioni
- [x] Trigger PostgreSQL di immutabilita' + controllo applicativo
- [x] JSON canonico + `payload_sha256` + `schema_version`/`generator_version`
- [x] Assemblatore portafoglio
- [x] Assemblatore scheda progetto
- [x] Servizio `create_snapshot` / `verify_snapshot` / registrazione `ReportFile` + audit
- [x] Test sintetici (immutabilita', hash, casi limite)
- [x] Test riconciliazione `payload["dashboard"]` == API M3 e valori reali (marker `xlsx`)
- [x] ruff pulito, suite completa verde, commit atomico, `git status` pulito

Checklist B2:

- [x] Package `backend/reports/render/` (`document`, `styles`, `components`, `charts`, `portfolio`, `project`) e interfaccia `render(snapshot) -> RenderResult(bytes, pages, renderer, version)`; nessuna query, nessun import dalle API
- [x] Asset locali: font Inter Regular/Medium/SemiBold/Bold + licenza OFL in `reports/render/assets/fonts/`; logo PNG ad alta risoluzione (3360x756, generato dall'SVG con il browser) in `reports/render/assets/logo.png`
- [x] Report portafoglio: copertina, indice, sintesi, trend, uffici e ambiti, classifica, heatmap (si spezza in blocchi di controlli), controlli critici, punti d'attenzione, team, Appendice A opzionale (solo da `meta.options`), Appendice B catalogo, Appendice C metodologia/parametri/note
- [x] Scheda progetto: anagrafica e KPI, readiness con motivazioni, matrice controlli x sessioni (blocchi se molte sessioni), bozze senza KPI, punti aperti, debiti, Board, aging, storico sessioni, evidenze (metadati), checklist R5 con riquadri firma
- [x] IL-045: banner nella prima pagina (sintesi / scheda) + nota fissa nel piè di pagina di ogni pagina quando `meta.historical`
- [x] Team solo da `payload["team"]` con dicitura "Carico/presidio, non valutazione" (test: nessun nome da `dashboard.by_architect`)
- [x] "Pag. X di Y" via passata aggiuntiva (nessun canvas differito: segnalibri e indice corretti), metadati (titolo, autore, soggetto, parole chiave con id snapshot e SHA-256, `/Lang it-IT`), font incorporati (nessun riferimento a Helvetica)
- [x] Test: 21 sintetici (`test_m4_render.py`), 4 su snapshot DB con zero query (`test_m4_render_db.py`), 6 sul dataset reale (`test_m4_render_real.py`); copertura del renderer 95-99%
- [x] Controllo visivo di portafoglio reale e schede Profittability / Target Market / Bonifici / Segnaletico + caso estremo sintetico (48 progetti x 34 controlli); correzioni applicate
- [x] IL-042 chiusa nell'importer (data apertura debito = `as_of` dell'import); fix del logo nel login (IL-049)
- [x] (B3) API, UI, download, audit del download
- [x] (B4) E2E, documentazione finale, suite completa

Checklist B3:

- [x] Dominio `domain/reports.py`: `render_snapshot`, `read_verified`, `verify_report_file`, `safe_error`, `ensure_snapshot_intact`, audit (`report.generated`, `report.rendered`, `report.rendered_again`, `report.failed`, `report.integrity_failed`)
- [x] API `ReportViewSet` (`backend/api/report_views.py`, `/api/v1/reports`): `POST` (portafoglio con stessi filtri del cruscotto / scheda progetto, sincrono), `GET` (elenco paginato a cursore + filtri + annotazione `latest_status` senza N+1), `GET /:id` (dettaglio + integrita'), `GET /:id/download` (sicuro con verifica SHA-256, `nosniff`, `no-store`, filename sanitizzato, audit `report.downloaded`), `POST /:id/render` (retry/nuovo rendering dallo snapshot immutabile)
- [x] Permessi: `CanGenerateReports` (`reports.generate`) su backend e `canGenerateReports` su frontend
- [x] Frontend `features/reports/`: `PortfolioReportButton` su Panoramica, `ProjectReportButton` su dettaglio progetto, `GenerateReportDialog` (riepilogo filtri, avvertenza storico IL-045, stato esito e retry), `ReportsPage` (`/report`, menu e Command Palette, filtri, download, dettaglio `ReportDetailsDialog`, retry rendering)
- [x] Test B3: 38 test API (`backend/tests/test_m4_api.py`), 31 test frontend (`lib.test.ts`, `ReportsPage.test.tsx`, `ReportButtons.test.tsx`), `ruff`, `eslint`/`prettier`, `tsc`, `vite build` verdi

Asset e dipendenze: `reportlab>=5.1,<6` (runtime); `pypdf`, `pymupdf` (solo dev: test e anteprima). Dettagli e rifiniture rimaste: IL-046..IL-050.

Decisioni B2: font Inter statici da rsms/inter v4.0 (OFL); logo = PNG (il testo dell'SVG usa Nunito, non incorporabile semplicemente); bozze indicate da intestazione grigia + bordo tratteggiato + esiti tra parentesi; ranking dei progetti senza la colonna architetto (le persone compaiono solo nel Team, nella scheda progetto e nell'Appendice A come attributo del progetto); rigenerazione dallo stesso snapshot risultata byte-identica (non e' un gate).

## 5. Decisioni di dominio consolidate (non riaprire)

- IL-016 chiusa: Fabio Rossi e' una persona distinta.
- IL-028/IL-036: R4 solo su Non conforme (NC). "Aperto" per readiness NON BLOCCANTI = NC + DR, con split NC/DR sempre mostrato. R5 piu' severa (DR blocca la chiusura).
- IL-030: decisioni Board solo con `board.decide` (Lead, Admin); l'architetto chiede l'escalation (`board.record`); modifica con motivo >= 5 caratteri e audit `board.decision_changed`.
- M3 A1-A17 (`docs/M3_KPI.md`, IL-034): bloccanti aperti = NC+DR; go-live mancante = ARANCIONE mai rosso; aging solo da NC; critici = (NC+DR)/applicabili; `to` = `as_of` per gli indicatori di stato, `from` solo per trend/effort/flussi; preset 30/90/365/ytd/custom.

Valori di riferimento (Excel reale, as_of 2026-11-25): IAA banca 65,91% (pooled 56,21%, ponderato 67,35%); uffici Data&BI 76,13 / Gestione Canali 72,62 / Canali Diretti IT 66,67 / Rete di Vendita IT 53,33; bloccanti 33 = 2 NC + 31 DR su 9 progetti; DOC-01 11/12, DOC-02 10/12; aging 14 episodi (12 aperti), media 86,2, mediana 68,0; copertura 14/15 = 93,3% (12 senza prossima verifica); 15/15 senza go-live (15 ARANCIONE, 0 ROSSO); completezza 74,67%; trend 66,67 -> 64,00 -> 64,09 -> 65,91; 27 sessioni eseguite; 0 evidenze nel dataset reale.

## 6. Prossimo passo

**M4 CHIUSA e APPROVATA** (B4 approvato dall'utente il 2026-11-26; commit finali B1 `204eed2`,
B2 `eb3e66d`, B3 `3ce8979`, B4 `eebae17`). **M5 Fase 1 APPROVATA**, **M5 B1 APPROVATO**
(`8fe7beb`). **M5 B2 (Docker/Portainer deploy + backup/restore) completato e verificato per
davvero su Docker Engine reale** (VM Azure Ubuntu, stack dedicato `ctrl-solution`, SupplyHUB/
Portainer/NPM rimasti operativi e inalterati): build, 4 container `healthy`, isolamento di rete,
test applicativi, persistenza, disaster restore end-to-end (~27s), backup corrotto rifiutato,
upgrade/redeploy, restart, Trivy — tutti eseguiti e confermati, non solo progettati. IL-020 e
IL-053 chiuse, IL-048 chiusa con tempi reali nel container. 3 bug reali trovati e corretti durante
la verifica (dettaglio in `deploy/README.md` §13).

**Esposizione HTTPS reale RAGGIUNTA**: baseline di produzione applicata e verificata sullo stack
CTRL (ALLOWED_HOSTS/CSRF/cookie sicuri/redirect), account applicativo `gianvito.admin` (ruolo
Admin, 17 capability, `is_staff=False`/`is_superuser=False` verificati) creato e verificato,
sanity check SupplyHUB ok. I due blocchi iniziali (DNS, credenziali NPM) sono stati risolti
**dall'utente** con l'hostname reale `ctrl-solution.italynorth.cloudapp.azure.com` (diverso da
quello ipotizzato in Fase 1); corretto l'allineamento di `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS`
sulla VM e verificato dall'esterno: `/` 200, `/health` 200, `/api/v1/auth/session` 401 corretto
(IL-056 chiusa). Dettaglio in `docs/M5_ASSESSMENT.md` §22. In attesa
di approvazione di B2 (incluso questo tentativo).
Prossimo: **M5 B3** (CI/observability/performance/retention), dopo l'approvazione di B2.

## 7. Issue aperte (dettaglio in `docs/ISSUE_LOG.md`)

Aperte: IL-029, IL-031, IL-032, IL-033 (Playwright non clicca i link di download: rilevante per l'E2E dei report), IL-035, IL-037..IL-041, IL-051 (npm audit: `react-router-dom`/`zod` HIGH runtime, decisione richiesta - NON da toccare prima di B3). M4: IL-042 e IL-049 chiuse; IL-043/IL-045 rispettate dal renderer; IL-046 (apostrofo raddoppiato in alcune note importate), IL-047 (rifiniture estetiche) sono note. IL-038: prossima verifica e Board non ricostruibili storicamente (stato alla generazione). M5 B1: IL-018 e IL-050 chiusi, IL-052 chiusa. M5 B2: **IL-020, IL-026, IL-048, IL-053 tutte chiuse con verifica reale su Docker Engine** (build/avvio/persistenza/disaster-restore eseguiti su VM Azure, non solo progettati); IL-044 nota (limite operativo confermato, mitigazione futura proposta); IL-054 nota (scelta locale DB, non un difetto); **IL-055 nota** (nessun cambio password obbligatorio al primo login, procedura manuale fino a SSO); **IL-056 chiusa** (esposizione HTTPS reale raggiunta su `ctrl-solution.italynorth.cloudapp.azure.com`, DNS/NPM risolti dall'utente, `ALLOWED_HOSTS` riallineato).

## 8. Storico aggiornamenti

| Data | Evento |
|---|---|
| 2026-11-26 | Creato il file; M4 Fase 1 approvata; avviato M4 B1 |
| 2026-11-26 | M4 B1 completato e approvato: app `reports`, assemblatori, trigger, 48 test nuovi (279 totali), `docs/M4_SNAPSHOT.md` (`204eed2`) |
| 2026-11-26 | B2 APPROVATO; avviato M4 B3 |
| 2026-11-26 | M4 B2 completato: renderer ReportLab (portafoglio 28 pagine, schede 5-6 pagine sul dataset reale), 31 test nuovi (311 totali), IL-042 chiusa nell'importer, fix logo login |
| 2026-11-26 | M4 B3 completato: API `/api/v1/reports` (generazione sincrona, elenco, dettaglio, download verificato, retry render, audit) e UI (bottoni su Panoramica/Progetto, pagina `/report`, dialoghi); 38 test API + 31 test frontend nuovi |
| 2026-11-26 | B3 APPROVATO (`3ce8979`); M4 B4 completato: 3 test E2E report (`reports.spec.ts`), `docs/M4_REPORT.md`, `docs/HANDOVER_M4.md`, suite completa verde (349 backend, 48 Vitest, 18 E2E) |
| 2026-11-26 | B4 APPROVATO (`eebae17`); **M4 CHIUSA**. Avviata M5 Fase 1 (hardening/deploy assessment, nessun codice ancora) |
| 2026-11-26 | M5 Fase 1 APPROVATA (decisioni definitive su HSTS/RPO-RTO/backup/retention/admin/CI/queue); M5 B1 completato: config prod verificata da test, upload evidenze rafforzato, dependency lock, pip-audit/npm audit, 54 test nuovi, suite completa verde, in attesa di approvazione |
| 2026-11-26 | B1 APPROVATO (`8fe7beb`); M5 B2 completato (stack Docker/Portainer, backup/restore cifrati, 9 test nuovi, 407 test verdi), APPROVATO PER L'IMPLEMENTAZIONE con il limite "build/avvio Docker reali da verificare" (IL-053) |
| 2026-11-26 | IL-053 chiusa: gate B2 eseguito realmente su Docker Engine reale (VM Azure Ubuntu, stack dedicato `ctrl-solution`, SupplyHUB/Portainer/NPM intatti) — build, 4 container healthy, isolamento di rete, test applicativi, persistenza, disaster restore (~27s), backup corrotto rifiutato, upgrade/redeploy, restart, Trivy; 3 bug reali trovati e corretti (permessi bind mount, utente exec backup, schema non vuoto nel restore); IL-020/IL-026/IL-048 chiuse con verifica reale; nessuna modifica al codice applicativo (solo deploy/Dockerfile.backend e deploy/scripts/*.sh) |
| 2026-11-26 | Tentativo di esposizione HTTPS reale (`ctrl-solution-bmed.italynorth.cloudapp.azure.com`): baseline prod applicata e verificata sullo stack CTRL, account applicativo `gianvito.admin` (Admin, is_staff/is_superuser=False) creato e verificato, sanity check SupplyHUB ok; bloccato su DNS inesistente e credenziali NPM non disponibili (IL-056, azione richiesta all'utente) |
| 2026-12-23 | M10/M11 documentate (`HANDOVER_M10_M11.md`); M12 Task 1-7 completati nel working tree (versione 2.2.0, `HANDOVER_M12.md`, IL-065…IL-083); Task 8 (regressione `ci/run-all.sh --with-e2e` su PostgreSQL) DA ESEGUIRE |

## 9. M5 - Hardening/Deploy: tracker dei blocchi

Fase 1 (assessment) approvata: decisioni definitive in `docs/M5_ASSESSMENT.md` §16 (no HSTS
preload, RPO 24h/RTO 4h target pre-prod, backup cifrato obbligatorio, retention baseline, Django
admin mantenuto ma non esposto pubblicamente, CI vendor-neutral, antimalware fuori scope, no
queue/worker con soglia di rivalutazione >15s). Piano a blocchi in `M5_ASSESSMENT.md` §13.

| Blocco | Contenuto | Stato |
|---|---|---|
| Fase 1 | Assessment hardening/deploy | FATTO, APPROVATO | 
| **B1** Production/security baseline | config prod verificata da test, utenti demo, login throttle, upload/download evidenze, error disclosure, matrice permessi, Django admin, dependency lock, pip-audit/npm audit | FATTO, APPROVATO (`8fe7beb`) |
| **B2** Docker/Portainer deploy + backup/restore | stack Docker (4 Dockerfile, compose, nginx interno), backup/restore cifrati con manifest+SHA-256, healthcheck estesa, documentazione Portainer/NPM | FATTO e **VERIFICATO su Docker Engine reale** (VM Azure Ubuntu, IL-053 chiusa): build, 4 container healthy, isolamento di rete, test applicativi, persistenza, disaster restore (~27s), backup corrotto rifiutato, upgrade/redeploy, restart, Trivy; 3 bug reali trovati e corretti (vedi `deploy/README.md` §13) — in attesa di approvazione |
| B3 CI/observability/performance/retention | pipeline CI, benchmark, retention scritta, comando di riepilogo operativo | DA FARE |
| B4 Full verification + release | gate finale M5 **incluso quanto non eseguibile in B2** (build/avvio Docker reali, disaster-restore end-to-end), `docs/HANDOVER_M5.md` | DA FARE |

Checklist B1:

- [x] `backend/config/settings/prod.py`: `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` obbligatori (fail-fast), `SECURE_HSTS_PRELOAD=False` fisso, `CORS_ALLOW_CREDENTIALS=False`, `MAX_UPLOAD_BYTES` allineato a 10MB, `ALLOWED_UPLOAD_EXTENSIONS` corretto a `[".xlsx"]` (IL-052)
- [x] `seed_demo_users`: rimosso `--force` (nessun bypass possibile di `DEBUG=False`)
- [x] Login throttle: 4 test deterministici (rate isolata via monkeypatch della classe DRF, nessuna attesa reale)
- [x] Upload evidenze: rifiuto file vuoto e nome >200 caratteri aggiunti; whitelist estensioni e limite dimensione già presenti, ora testati (9 test)
- [x] Download evidenze: `X-Content-Type-Options: nosniff` aggiunto (come i report M4); verificata autenticazione obbligatoria e assenza di `static()`/`serve()` pubblico su `MEDIA_ROOT`
- [x] Error disclosure: verificato nessun leak (stack trace, path, SQL) su 400/403/404, tutti via `problem_detail_handler`
- [x] Matrice di regressione permessi: 13 capability sensibili x 3 ruoli (parametrizzata) + test che le capability riservate non sono assegnabili via override
- [x] Django admin: verificato che nessun ruolo applicativo implica `is_staff`/`is_superuser`
- [x] Dependency lock: `backend/requirements-lock.txt` (runtime, 26 pkg) e `backend/requirements-dev-lock.txt` (runtime+dev, 50 pkg), generati da venv isolato pulito; `pip check` ok; `package-lock.json` frontend già riproducibile (`npm ci`)
- [x] `pip-audit` su runtime e dev: nessuna vulnerabilità nota; `npm audit`: 22 avvisi classificati in IL-051 (critical/high solo dev tranne `react-router-dom`/`zod`, decisione richiesta, nessun aggiornamento eseguito)
- [x] 54 nuovi test (`test_m5_production_settings.py` 10, `test_m5_security_baseline.py` 44), tutti in `backend/tests/`; `ruff check .` pulito; suite completa verde; frontend non toccato (nessun nuovo test UI necessario)

Asset nuovi: `backend/config/settings/prod.py` (modificato), `backend/core/management/commands/seed_demo_users.py` (modificato), `backend/api/project_views.py` (hardening evidenze, modificato), `backend/requirements-lock.txt`, `backend/requirements-dev-lock.txt`, `backend/tests/test_m5_production_settings.py`, `backend/tests/test_m5_security_baseline.py`.

Checklist B2:

- [x] Architettura a 4 container (`ctrl-db`, `ctrl-backend`, `ctrl-frontend`, `ctrl-nginx`), solo `ctrl-nginx` sulla rete esterna `proxy`, nessuna porta pubblicata sull'host, `ctrl-db` mai su `proxy`
- [x] `deploy/Dockerfile.backend` (Python 3.13-slim, `requirements-lock.txt` runtime-only, utente non-root uid 10001, `HEALTHCHECK` su `/health`, `ENTRYPOINT` dedicato)
- [x] `deploy/scripts/entrypoint.sh`: attende PostgreSQL (nessun sleep fisso), `migrate`, `bootstrap_roles`, `collectstatic`, poi `exec "$@"` (Gunicorn `--workers 3 --threads 2 --timeout 120`, margine sui ~10s del caso estremo M4/IL-048)
- [x] `deploy/Dockerfile.frontend` (multi-stage `npm ci && npm run build`, servito da `nginx-unprivileged`; `VITE_API_BASE_URL` resta same-origin `/api/v1`, nessun hostname incorporato nel bundle) + `deploy/nginx-frontend.conf`
- [x] `deploy/Dockerfile.nginx` + `deploy/nginx.conf`: aggregatore interno (`/`, `/api/`, `/admin/`, `/health`, `/static/`); **nessuna location `/media/`** (evidenze/report solo da endpoint Django autenticati); propaga `X-Forwarded-Proto` per `SECURE_PROXY_SSL_HEADER`
- [x] `docker-compose.yml` (Portainer-compatibile) + `docker-compose.override.yml` (solo build/test locali, non applicato da Portainer); rete `proxy` dichiarata `external: true`, mai creata automaticamente; segreti obbligatori `${VAR:?Serve VAR}`
- [x] `.dockerignore`/`.gitattributes` (nuovo: normalizzazione LF, essenziale per gli script shell nei container Linux); `deploy/.env.example`
- [x] Healthcheck estesa (`backend/core/views.py`): DB + `MEDIA_ROOT` (presenza/scrivibilità), nessun dettaglio interno nella risposta
- [x] `manage.py backup`/`manage.py restore` (manifest JSON + SHA-256 di DB e MEDIA_ROOT): **eseguiti realmente** contro il PostgreSQL di sviluppo (non un DB simulato), round-trip completo su un database usa-e-getta dedicato con verifica dei dati, e rifiuto verificato di un backup manomesso (SHA-256)
- [x] `deploy/scripts/backup.sh`/`restore.sh`: cifratura age/GPG (preferenza age, **GPG testato realmente** con una chiave di prova: cifra/decifra round-trip identico), retention 14 giornalieri + 3 mensili, pulizia del plaintext con `trap`, doppia conferma `--backup/--confirm-restore` identici; `deploy/scripts/smoke.sh`
- [x] `deploy/README.md`: architettura, differenze intenzionali vs SupplyHUB, procedura Portainer passo-passo, istruzioni Nginx Proxy Manager, Django admin (due opzioni documentate, nessuna allowlist inventata), limiti noti del blocco (§13)
- [x] 9 nuovi test (`test_m5_docker_deploy.py`): healthcheck estesa (3), backup/restore reali (6, `skipif` se `pg_dump` non disponibile)
- [x] Suite backend completa verde, `ruff check .` pulito; frontend non modificato: `tsc -b --noEmit`, `vitest run` (48/48), `npm run build` eseguiti come regressione, tutti verdi
- [x] **Eseguito e verificato su Docker Engine reale** (VM Azure Ubuntu, stack `ctrl-solution` dedicato, IL-053 chiusa): `docker compose build` (~2 min, 449/84/74MB), avvio da DB vuoto con i 4 container `healthy`, isolamento di rete (`ctrl-db`/`ctrl-backend`/`ctrl-frontend` solo su `default`, solo `ctrl-nginx` su `proxy`, nessuna porta host pubblicata, raggiungibilità confermata da `nginx-proxy-manager`), test applicativi (login, dashboard, progetto sintetico dichiarato, 3 report portafoglio + 1 scheda progetto, download con SHA-256 verificato, evidenza upload/download), persistenza (`down`/`up` senza `-v`, dati e SHA-256 invariati), backup cifrato reale (GPG), **disaster restore end-to-end completo** (~27s: distrutti solo `pgdata`/`media` di CTRL test, mai SupplyHUB, con stampa di verifica del project name e del path prima di ogni comando distruttivo), backup manomesso correttamente rifiutato, upgrade/redeploy e restart/recovery automatico, scansione Trivy (via container, nessuna installazione sull'host). 3 bug reali trovati e corretti durante la verifica: permessi dei bind mount (gosu), utente dell'`exec` del backup, schema non vuoto nel restore — dettaglio completo in `deploy/README.md` §13. SupplyHUB, Portainer e Nginx Proxy Manager rimasti operativi e inalterati per tutta la verifica.

Asset nuovi B2: `docker-compose.yml`, `docker-compose.override.yml`, `.dockerignore`, `.gitattributes`, `deploy/Dockerfile.backend`, `deploy/Dockerfile.frontend`, `deploy/Dockerfile.nginx`, `deploy/nginx.conf`, `deploy/nginx-frontend.conf`, `deploy/.env.example`, `deploy/README.md`, `deploy/scripts/entrypoint.sh`, `deploy/scripts/backup.sh`, `deploy/scripts/restore.sh`, `deploy/scripts/smoke.sh`, `backend/core/management/commands/backup.py`, `backend/core/management/commands/restore.py`, `backend/core/views.py` (modificato), `backend/tests/test_m5_docker_deploy.py`.

Esposizione HTTPS reale (tentativo):

- [x] `.env` dello stack su VM aggiornato (non versionato): `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` con l'hostname target, `COOKIE_SECURE=True`, `SECURE_SSL_REDIRECT=True`; `backend`/`nginx` ricreati, tutti i 4 container `healthy`
- [x] Verificato che `ctrl-nginx` propaga correttamente `X-Forwarded-Proto` (nessuna modifica necessaria); `/health` risponde 301 senza l'intestazione, 200 con l'intestazione che NPM invia davvero
- [x] `deploy/scripts/smoke.sh` corretto per simulare `X-Forwarded-Proto: https` nei controlli interni (altrimenti falliva con la nuova baseline, correttamente)
- [x] Account applicativo `gianvito.admin` (ruolo Admin, 17 capability) creato via ORM; password a 28 caratteri generata localmente, trasferita una sola volta nel container, hash verificato, poi rimossa da host e container; `is_staff=False`/`is_superuser=False` verificati; login/sessione/dashboard verificati; `/admin/` risponde 302 (nessun accesso) con questo account
- [x] Sanity check SupplyHUB (solo lettura): hostname pubblico risponde 200/301 come prima
- [x] **DNS e Proxy Host NPM risolti dall'utente** (hostname reale `ctrl-solution.italynorth.cloudapp.azure.com`, diverso da quello ipotizzato in Fase 1); `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` riallineati sulla VM, `ctrl-backend` ricreato; verificato dall'esterno: `/` 200, `/health` 200, `/api/v1/auth/session` 401 corretto (IL-056 chiusa)

## 10. M5 B2.2 — Amministrazione operativa (Blocco A: Progetti, Anagrafiche, Accessi)

Lavoro **locale** (nessun deploy sulla VM attiva, come richiesto): codice pronto e verificato,
non ancora distribuito sullo stack `ctrl-solution` in esecuzione (che resta sulla versione di
`0bdceff`/M5 B2).

**1. Progetti: elimina/archivia**
- Nuovi campi `Project.archived/archived_at/archived_reason/archived_by_*` (migrazione
  `projects.0003`); nuova capability riservata `projects.delete` (solo Admin).
- `domain/project_admin.py`: `deletion_blockers`/`can_delete` (nessuna sessione eseguita,
  evidenza, debito, Board, richiesta di chiusura, report — `ReportSnapshot.project` resta
  `PROTECT` a livello DB come garanzia finale); `hard_delete_project` (motivo >=5 caratteri,
  transazionale, audit `project.deleted`); `archive_project`/`unarchive_project` (reversibile,
  imposta `managed_in_app=True` così il re-import non lo riattiva, IL-012 già bastava).
- API: `DELETE /projects/:id` (motivo + `expected_version`/`If-Match`), `POST /projects/:id/archive`,
  `POST /projects/:id/unarchive`, tutte gated da `can_delete_project` (capability riservata);
  elenco esclude gli archiviati di default (`?archived=true` per vederli); dashboard KPI
  (`domain/kpi.py`) esclude gli archiviati dal portafoglio corrente, non dalle schede per id.
- Bug reale trovato e corretto: `project.delete()` falliva con `ProtectedError`
  (`ControlAssessment.project_control` è `PROTECT`) anche quando le sessioni che le contengono
  sono nella stessa cascata — Django non lo considera. Corretto cancellando prima gli esiti.
- UI: dettaglio progetto → `ProjectAdminActions` (Archivia/Elimina/Riattiva, visibile solo con
  `projects.delete`), badge "Archiviato" nell'header, filtro "Mostra solo archiviati" in
  `/progetti`.

**2. Anagrafiche**
- `RegistryViewSet.destroy` riscritto: elimina **davvero** un record non referenziato da nulla
  (scansione generica di `_meta.related_objects`, non una lista di modelli da mantenere a mano),
  altrimenti disattiva come prima e segnala dove è in uso (`{deleted, deactivated, references}`).
- UI: `RegistryPage.tsx` da sola lettura a CRUD completo (crea/modifica/attiva-disattiva/elimina)
  per Uffici Change, Fornitori, Persone; filtro "Solo attivi"; nessuna promozione automatica
  Persona → account (richiesta esplicita, non implementata).

**3. Accessi**
- Backend già completo (M1): confermato con l'esplorazione del codice, nessuna modifica
  necessaria salvo un bug reale trovato e corretto: **un utente disattivato con una sessione
  browser già aperta continuava ad accedere alle API** (`is_authenticated` non controllava
  `is_active`). Corretto in `IsAuthenticatedRole` (base di quasi tutti i permessi) e in
  `SessionView`/`LogoutView` (che usavano l'`IsAuthenticated` di DRF, non la nostra classe).
  La revoca di ruolo era già immediata (nessuna cache).
- UI: `UsersPanel.tsx` (crea utente, ruoli, attiva/disattiva, reset password — distingue account
  "importati senza credenziali" da quelli abilitati, attivandoli invece di duplicarli) e
  `CapabilityMatrixPanel.tsx` (matrice ruoli×capability editabile, Admin e capability riservate
  sempre non modificabili) sostituiscono le tabelle in sola lettura di `AdminPage.tsx`.

**Test**: 9 nuovi (`test_m5_b22_admin.py`) + 2 test esistenti aggiornati (comportamento
intenzionalmente cambiato: elimina-se-non-referenziato, nuovi record riservati). Suite completa
**416/416** backend verdi, `ruff` pulito. Frontend: `tsc`, `eslint`, `vitest` 48/48, `build` verdi
(nessun test frontend preesistente copriva le aree toccate: nessuna regressione da verificare lì).

**Smoke M5B2 individuato** (istanza attiva, solo lettura, non rimosso): progetto
`SOL-2026-001 "Progetto Smoke M5 B2"` — 1 sessione eseguita, 1 evidenza, contribuisce ai 6 report
presenti sull'istanza. Impatto: ha occupato lo slot di codice `SOL-2026-001` (la sequenza reale
2026 parte da `SOL-2026-002`); con lo storico che ha oggi sarebbe solo archiviabile, non
eliminabile. **Rimozione non eseguita senza approvazione separata**, come richiesto.

**Blocco B (Backup/Ripristino/Reset) non iniziato in questa sessione**: proposta di disegno in
`docs/ISSUE_LOG.md` IL-057.

## 11. M5 B3 — CI / Observability / Performance / Retention / Supply chain

**Roadmap residua** (così resta chiara, come richiesto):

```
M5 B3 (questo blocco)
    ↓
Admin Blocco B (backup/restore/reset UI, IL-057)
    ↓
M5 B4 finale (verifica completa + handover)
```

Lavoro **locale** (nessun deploy sulla VM attiva, nessuna modifica all'istanza attiva).

- **IL-051**: `react-router-dom` 6.27.0 → 6.30.6 (fix non-major); `zod` non aggiornato (fix solo
  major, rischio residuo documentato e valutato a impatto pratico basso, allowlisted in
  `ci/run-security.sh`) — issue lasciata aperta solo per questo residuo.
- **Supply chain**: `pip-audit` runtime/dev senza vulnerabilità note, `pip check` pulito; `npm
  audit` 21 avvisi, tutti dev-only tranne `zod` (allowlisted e motivato).
- **CI**: `ci/run-backend.sh`, `run-frontend.sh`, `run-security.sh`, `run-e2e.sh`,
  `run-deploy-checks.sh`, `run-all.sh` + `ci/README.md` — vendor-neutral, **eseguiti realmente**
  (non solo scritti), nessun file di workflow di un provider specifico committato.
- **Observability**: `manage.py status_report` (nuovo comando non distruttivo, testato con e
  senza backup disponibile); logging applicativo del rendering PDF (`reports.render`, distinto
  dall'audit utente); nessuno stack di osservabilità aggiuntivo introdotto.
- **Performance**: benchmark reale (`backend/scripts/benchmark_m5_b3.py`, dataset reale 15
  progetti) — dashboard ~0,07s (7 query fisse), portafoglio ~4,8-5,2s/28 pagine, scheda
  progetto ~1,1-1,3s/5 pagine. **Decisione queue confermata: NO**.
- **Retention**: formalizzata anche per `ImportBatch` (proposta di pulizia del solo `snapshot`
  dei batch non più ultimi, non implementata) ed Evidenze (nessuna cancellazione aggressiva).

Dettaglio completo in `docs/M5_ASSESSMENT.md` §22-24. Test: 4 nuovi (`test_m5_b3_observability.py`).

## 12. M5 B2.2 — Admin Blocco B: Database & Backup

**Roadmap residua aggiornata:**

```
Admin Blocco B (questo blocco, CHIUSO)
    ↓
M5 B4
    ↓
RELEASE
```

Lavoro **locale** (nessun deploy sulla VM attiva, come richiesto; i file sorgenti aggiornati
sulla VM durante il tentativo di rebuild interrotto in precedenza non sono stati costruiti né
usati per ricreare container).

Nuova sezione "Database & Backup" in Amministrazione, riservata (`backups.manage`, capability
riservata ad Admin, già introdotta in M5 B2.2 Blocco A):

- **Stato**: database (connessione, versione, nome, dimensione, migrazioni pendenti), MEDIA_ROOT
  (presenza, scrivibilità, spazio disco), ultimo backup, report (snapshot/file/FAILED), ultimo
  import (riuso di `rollback_blockers`, non duplicato). Nessun segreto esposto (verificato con
  test dedicato).
- **Backup manuale**: riusa `manage.py backup` (nessuna reimplementazione di pg_dump/manifest/
  SHA-256 nel backend o nel frontend). **Distinzione esplicita**: backup **applicativo** (in
  chiaro, prodotto e verificabile da qui) ≠ backup **operativo cifrato**
  (`deploy/scripts/backup.sh`, M5 B2, chiave dell'operatore — mai nel container web).
- **Storico e verifica integrità**: SHA-256 ricalcolato e confrontato col manifest, mai un
  restore; stati INTEGRO/NON_INTEGRO/INCOMPLETO.
- **Piano di ripristino**: solo informazioni + comando CLI per l'operatore (`deploy/scripts/
  restore.sh --backup <id> --confirm-restore <id>`). **Nessun endpoint esegue un ripristino.**
- **Reset ambiente di test**: nuovo comando `manage.py reset_test_environment --confirm <nome>`.
  Due cancelli indipendenti: `ALLOW_TEST_RESET=true` **e** settings module ≠ `config.settings.
  prod` (non `DEBUG`, che il test runner di Django forza sempre a `False` — bug di progettazione
  trovato e corretto durante lo sviluppo). Backup preventivo verificato obbligatorio (se fallisce
  o non è INTEGRO, il reset non parte). Elimina solo dati applicativi (progetti e cascata,
  anagrafiche, import): **mai bypassa `ReportSnapshot.PROTECT`** — un progetto con report resta
  protetto, viene saltato e segnalato nel report finale, non forzato. Bootstrap dei ruoli dopo.
  **Mai raggiungibile da un endpoint HTTP** (nessuna rotta esiste). UI: solo visibilità (card
  disabilitata in produzione, comando mostrato — mai eseguibile da qui — se il flag è attivo).

Bug reali trovati e corretti durante lo sviluppo:
- Verifica integrità con logica booleana ambigua (`INCOMPLETO` vs `NON_INTEGRO` non distinti
  correttamente) — corretta.
- `reset_test_environment` controllava `settings.DEBUG`, che Django forza sempre a `False` nei
  test: avrebbe reso il comando sempre rifiutato sotto pytest. Corretto controllando il settings
  module attivo (`config.settings.prod`), l'unico segnale realmente affidabile.
- Due violazioni reali di accessibilità (WCAG, trovate dall'E2E con axe-core): un `<p>` e una
  lista `<dt>/<dd>` senza `<dl>` ancestor, entrambe corrette.

Test: **25 nuovi backend** (`test_m5_b22_blockB.py`: permessi, backup/verify/tampering, reset
rifiutato senza flag/in produzione/senza conferma/se il backup preventivo fallisce, reset reale
con dati committati, reset che salta un progetto con report, nessun endpoint di restore/reset,
nessun socket Docker/chiave privata nel dominio), **8 nuovi frontend** (Vitest), **2 E2E**
(`database-backup.spec.ts`: Admin crea backup/verifica/vede import; un ruolo non Admin non vede
la sezione). Regressione finale: backend 445/445 (1 flake Windows noto, non legato a queste
modifiche, riconfermato verde isolato), frontend lint/tsc/vitest(56)/build verdi, security
pip-audit+npm audit verdi (stessa politica di B3, nessun nuovo rischio).

Verifiche di sicurezza esplicite (richieste): nessuna chiave privata nel repository, nessun
socket Docker montato, nessun endpoint HTTP esegue restore/reset, reset impossibile con
`config.settings.prod` attivo — tutte confermate.

## 13. M5 B4 — Final Release Gate (chiusura milestone e progetto)

**Fase A (finalizzazione)**: nessun TODO tecnico bloccante trovato in `backend/`/`frontend/src`;
nessuna nuova feature introdotta. Revisione statica degli artefatti Docker (`docker-compose.yml`,
`deploy/Dockerfile.*`, `deploy/.env.example`): coerenti con quanto verificato realmente in M5 B2
(IL-053), nessuna modifica necessaria. Confermato che `ALLOW_TEST_RESET`/`BACKUP_DIR` (M5 B2.2
Blocco B) non compaiono in nessun file del deploy di produzione: il reset di test resta
strutturalmente irraggiungibile in un deploy reale, per costruzione (non per configurazione).

**Fase B (unica regressione finale)**:

| Area | Comando | Risultato |
|---|---|---|
| Backend lint | `ruff check .` | pulito |
| Backend test | `pytest -q -p no:cacheprovider` | **445 passed** in 452s (0:07:32) |
| Frontend lint | `npm run lint` (eslint + prettier scoped) | pulito |
| Frontend tipi | `tsc -b --noEmit` | pulito |
| Frontend test | `vitest run` | **56 passed** (7 file) |
| Frontend build | `vite build` | pulito (763 KB min / 223 KB gzip, warning dimensione non bloccante) |
| E2E | `npm run e2e` (Playwright) | **20 passed** in 4.0m (incl. le 2 nuove `database-backup.spec.ts`) |
| Security | `pip check`, `pip-audit` (runtime+dev), `npm audit` | pip pulito; npm: solo residui non bloccanti già politicati (IL-051) o nuovi non bloccanti (IL-061) |
| Deploy | revisione statica compose/Dockerfile/env | coerente, nessuna ri-verifica reale su Azure (non richiesta, non eseguita per costruzione del blocco) |

Nessun fix necessario dopo la regressione: **zero ricicli**, una sola passata completa come
richiesto.

**Issue log**: IL-061 (nuovo residuo `react-router`/`react-router-dom`, stessa classe di
`zod`/IL-051, major non applicato per policy) e IL-062 (chiusura formale del gate B4) aggiunte.
Nessuna voce di categoria A (blocker release): tutte le voci aperte residue sono B (backlog
post-release: IL-025, IL-029, IL-032, IL-060), C (dati/processo: IL-035, IL-037, IL-038, IL-039,
IL-040, IL-041, IL-046, IL-047, IL-055) o D (decisione futura: IL-051, IL-061).

**Documentazione finale**: creato `docs/HANDOVER_M5.md` (operativo, architettura/deploy/
Portainer/NPM/backup-restore/health/accessi/test/manutenzione/issue residue, senza duplicare gli
altri documenti); aggiornato `README.md` con lo stato finale M0-M5 CLOSED e il deploy reale
verificato.

**Nessun deploy eseguito sulla VM Azure in questo blocco**, come richiesto: resta una decisione
successiva, separata da questa chiusura.

## M5 CLOSED — 100%
## PROJECT RELEASE READY — 100%
