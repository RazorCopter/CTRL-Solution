# Handover M12 — Remediation da assessment funzionale

> **Milestone**: M12 · **Stato**: **sviluppo completato (Task 1-7); regressione completa su PostgreSQL DA ESEGUIRE (Task 8)**
> **Versione**: 2.2.0 · **Piano**: `docs/PIANO_AZIONE_M12.md` · **Voci Issue Log**: IL-065 … IL-083
>
> Ambiente di laboratorio: M10/M11/M12 non sono in produzione; il deploy è fuori dal perimetro dello sviluppo.
> Contesto M10/M11 in `docs/HANDOVER_M10_M11.md`.

---

## 1. Perimetro e vincoli rispettati

- **Non toccati** (fuori perimetro, rimandati ad audit/SSO): `domain/system_admin.py::purge_all_projects`,
  `core/auth/providers.py`, `browser-extension/content.js` e `manifest.json`, `RedmineSettingsTestView`,
  `core/secrets.py`, effort, notifiche/scheduler, chiusura one-step dello stesso Lead (IL-082).
- Logica di business in `backend/domain/*`; violazioni con `core.exceptions.RuleViolation(<regola>, …)`;
  audit con `AdminAuditEvent.record(...)`; API estese solo con campi/parametri opzionali.
- Redmine è master per i **debiti tecnici**, in sola lettura (D5, D6).

## 2. Cosa è stato fatto (Task 1-7)

Diff reale al momento della stesura (`git status` / `git diff --stat`, **nessun commit ancora eseguito**):
22 file tracciati modificati (+1012 / −287) più i nuovi file elencati sotto.

### Task 1 + 4 — Archiviazione intake respinti e chiusura bypass di processo

- **Intake RIFIUTATA ⇒ archiviazione automatica** (`domain/lifecycle.py::triage_intake` → `project_admin.archive_project`,
  motivo «Intake respinto: …», audit `project.archived`). `IN_ATTESA` **non** si archivia e resta nei KPI (D1, IL-065).
  Migrazione dati `backend/projects/migrations/0007_archive_rejected_intakes.py` (archivia i respinti esistenti, reverse no-op).
- **Bulk correct verso `CHIUSURA` rifiutato** (`lifecycle.py::bulk_correct_phases`, `RuleViolation("R5", …)`): la fase Chiusura si raggiunge solo con la chiusura formale.
- **PATCH progetto con `owner`/`co_architects`** (`api/project_views.py`): su progetti non BOZZA, **solo se owner/co-architetti cambiano davvero**, serve `reason` (≥5 caratteri, altrimenti **R12**) e si delega a `lifecycle.reassign_project` (storico `ProjectAssignmentHistory` + audit). Su BOZZA invariato.
- **Riapertura** (`domain/closure.py::reopen_project`, view `ClosureReopenSerializer`, UI `ClosureTab.tsx`): `next_verification_date` obbligatoria e non passata (**R3**); ripristino della `lifecycle_phase` alla `from_phase` dell'ultima transizione verso `CHIUSURA` (fallback `GO_LIVE`) con transizione inversa tracciata; **nuova sessione pianificata** (`plan_session`); la riga `ProjectClosure` resta come storico; audit `project.reopened` con `closure_id`, `reason`, `restored_phase`, `session_id`.
- **File**: `backend/domain/{lifecycle,closure}.py`, `backend/api/project_views.py`, `frontend/src/features/projects/ClosureTab.tsx`, `projects/migrations/0007…`.
- **Test nuovi**: `test_m12_intake_archive.py`, `test_m12_process_bypass.py`. **Test esistenti adeguati** al nuovo contratto di riapertura: `test_m2b_r5.py`, `test_m7_b2_extended_debts.py`; E2E `frontend/e2e/closure.spec.ts`.
- **Problema aperto**: `EditProjectPage` non ha il campo `reason` ⇒ un Lead che cambia owner da lì riceve **R12** (IL-075).

### Task 2 + 3 — Gate legati ai deliverable e integrità approvazioni

- **Gate** (`lifecycle.py::evaluate_gate`, `_gate_item(..., blocking=True)`):
  - **G3**: `solution_design_approved` (SD `APPROVATO`) e `no_open_adr` (nessuna ADR `PROPOSTA`), bloccanti.
  - **G4**: `integrazioni_censite` **non bloccante** (`ok=False`, `blocking=False`): **deviazione dal piano** (che prevedeva `ok=True`), motivata dalla UI che lo mostra come avviso giallo (IL-066). Il flag `blocking` è nel payload; `LifecyclePanel.tsx` lo rende come avviso.
  - **G5**: `test_evidence` (l'ultima sessione eseguita ha ≥1 `Evidence`) e `no_expired_derogation` (nessuna deroga APPROVATA scaduta), bloccanti (D2, IL-067). L'override Lead (`gates.override`, motivo obbligatorio) resta invariato (R10).
- **SD approvato modificato** (`domain/deliverables.py`, logica spostata dalla view): cambio di `title`/`version_label`/`document_url`/`file` ⇒ `IN_REVIEW`, `approved_by/at` azzerati, audit `deliverable.approval_reset`; solo `notes` non resetta.
- **ADR**: stato `ACCETTATA`/`RESPINTA` impostabile solo con la capability `deliverables.approve`; l'Architect può `PROPOSTA`/`SUPERATA`; `status` non è più liberamente scrivibile dalla view.
- **Deroghe scadute calcolate in lettura** (nessun job): `derogation_is_expired`; stato effettivo `SCADUTA`, campi `stored_status` e `is_expired` nel serializer; usate anche da `evaluate_gate` (IL-080).
- **File**: `backend/domain/{lifecycle,deliverables}.py`, `backend/api/deliverable_views.py`, `frontend/src/features/projects/{LifecyclePanel,DeliverablesTab,types}.ts(x)`.
- **Test nuovi**: `test_m12_gates_deliverables.py`, `test_m12_deliverables_integrity.py`, `GateChecklistWarning.test.tsx`. **Test esistente adeguato**: `test_m7_b1_deliverables.py` (ADR ACCETTATA ora solo da Lead).
- **Problema aperto**: un Architect può riportare un'ADR già decisa a `PROPOSTA` (IL-076).
- **Da verificare**: le fixture E2E che avanzano di fase (`frontend/e2e/`, `e2e_reset`) **non risultano modificate** nel diff: gli scenari che attraversano G3/G5 vanno controllati nella regressione E2E (§4).

### Task 5 — Quadratura debiti con Redmine (Redmine master)

- **5a**: logica pura in `frontend/src/lib/redmineDebtSync.ts` (`mapSeverity`, `mapCategory`, `isRedmineClosed`, `parseRedmineDate`, `computeReconciliation`, `buildAlignmentPlan`, `isOnlyCtrlReliable`, `buildRedmineNewIssueUrl`) con test `redmineDebtSync.test.ts`.
- **5b**: paginazione completa a passi di 100 fino a `total_count` (tetto 2000 con avviso) in `lib/redmineIssuesPaging.ts` (test `redmineIssuesPaging.test.ts`), usata da `RedmineDebtSyncPanel.tsx` e `RedmineTicketsPanel.tsx`.
- **5c**: `create_debt`/update accettano `source` (`CTRL`|`REDMINE`; `REDMINE` + `external_id` ⇒ scadenza passata ammessa); il frontend invia `due_date` Redmine e `source="REDMINE"`, senza ripiego +30gg; senza scadenza su Redmine l'import è bloccato con messaggio (`importBlockReason`).
- **5d**: azione «Allinea da Redmine» (singola e massiva); audit `debt.synced_from_redmine` con i campi cambiati. D4: Redmine riaperto + CTRL chiuso ⇒ solo avviso (IL-069).
- **5e**: bucket «Solo in CTRL» con testo «crealo su Redmine» e link alla *new issue* (nessuna scrittura, D6).
- **Decisioni proprie da confermare**: bucket «Solo in CTRL» affidabile solo con caricamento completo **e** filtro «Tutti gli stati», altrimenti «n/d» (IL-072); debiti CTRL chiusi non generano mismatch di scadenza (IL-073); Redmine chiuso + CTRL aperto ⇒ solo chiusura (IL-074).
- **File**: `backend/domain/governance.py`, `backend/api/governance_views.py`, `frontend/src/features/governance/RedmineDebtSyncPanel.tsx`, `frontend/src/features/intake/RedmineTicketsPanel.tsx`, `frontend/src/lib/redmine*.ts`.
- **Test nuovi**: `test_m12_redmine_debt_source.py`, `features/governance/__tests__/` (pannello), `features/intake/__tests__/RedmineTicketsPanel.test.tsx`, test Vitest delle librerie.
- **Problema aperto**: `mapCategory` può restituire stringa vuota mentre il backend richiede la categoria per debiti `MANUAL` (IL-077).

### Task 6 — Sincronizzazione CI da Distinta

- `domain/census.py::sync_distinta_cis`: codice CI `DIST-<id>` (se Distinta fornisce l'id) oppure `SLUG-hash6` (hash del nome intero normalizzato, niente collisioni su `name[:40]`); ricerca per codice, poi per **nome esatto**; **nessuna rimozione** automatica; `orphans` nella risposta (nel PATCH progetto come `distinta_sync`); retrocompatibile con i CI legacy.
- UI: `DistintaOrphansNotice` (in `DistintaSdPicker.tsx`/`OverviewTab.tsx`); i CI Distinta passano come `{id, name}` (`DistintaCIField`, anche stringhe storiche).
- **Test nuovi**: `test_m12_distinta_ci_sync.py`, `DistintaOrphansNotice.test.tsx`.
- **Problema aperto (preesistente)**: riga «Sotto-progetto» duplicata in `OverviewTab.tsx` (IL-078).

### Task 7 — Versione e documentazione (questo blocco)

- Versione unica **2.2.0**: `backend/core/__init__.py`, `backend/pyproject.toml`, `frontend/src/lib/version.ts`, `frontend/package.json`, `frontend/package-lock.json` (solo versione radice, righe 3 e 9), `SPECTACULAR_SETTINGS["VERSION"]` (`backend/config/settings/base.py`). Nessun test asserisce la versione (IL-083).
- Documentazione: questo file, `docs/HANDOVER_M10_M11.md`, righe M10/M11/M12 in `docs/STATO_SVILUPPO.md`, stato milestone in `README.md`, `docs/ISSUE_LOG.md` (IL-065…IL-083).

## 3. Decisioni aperte del piano (D1-D6) — default applicati

| ID | Tema | Default applicato | Voce |
|---|---|---|---|
| D1 | Intake IN_ATTESA nei KPI | restano conteggiati | IL-065 |
| D2 | Requisiti G4/G5 | G4 informativo non bloccante; G5 bloccante su evidenze | IL-066, IL-067 |
| D3 | Chiusura da qualsiasi fase | invariato, non implementato | IL-068 |
| D4 | Debito riaperto su Redmine, chiuso in CTRL | nessuna riapertura, solo avviso | IL-069 |
| D5 | Perimetro master Redmine | solo debiti tecnici | IL-070 |
| D6 | Scrittura verso Redmine | esclusa (sola lettura) | IL-071 |

Tutte da confermare con il referente.

## 4. Verifica — stato reale e checklist (Task 8)

### Cosa è stato eseguito

- **PostgreSQL NON era raggiungibile** durante lo sviluppo. I test backend sono stati eseguiti **solo su SQLite**:
  stream B = **550 passati, 19 falliti**; i 19 fallimenti dipendono tutti da PostgreSQL (trigger di
  immutabilità, `pg_dump`/backup, `SET CONSTRAINTS`) e non sono regressioni funzionali note.
- Le esecuzioni frontend/E2E complete **non** sono riportate in questo documento: vanno rieseguite nella regressione.
- Nessun numero di test, esito o durata di una regressione completa è dichiarato qui perché **non è stata eseguita**.

### Checklist da eseguire (NON ancora fatta)

- [ ] Avviare PostgreSQL di sviluppo (porta 5434, vedi `docs/STATO_SVILUPPO.md` §1) e applicare le migrazioni (`projects.0007` inclusa).
- [ ] `ci/run-all.sh --with-e2e` (backend `ruff` + `pytest` su PostgreSQL, frontend `lint`/`prettier`/`tsc`/`vitest`/build, E2E Playwright).
- [ ] Confermare che i 19 test falliti su SQLite passino su PostgreSQL (trigger snapshot, `pg_dump`/backup, `SET CONSTRAINTS`); verificare anche il purge (`reports.0003`).
- [ ] Verificare gli scenari E2E che avanzano di fase (G3/G5 ora richiedono SD approvato ed evidenze) e `closure.spec.ts` (riapertura con data).
- [ ] Verificare che l'unico rosso residuo sia, se presente, tra i noti IL-063/IL-064.
- [ ] Annotare in questo file: esito, numero di test (backend/frontend/E2E) e tempi.
- [ ] Solo dopo: commit per task (stile `git log --oneline -10`); nessun deploy a cura dell'agente.

## 5. Problemi aperti (riassunto)

| Voce | Problema |
|---|---|
| IL-075 | `EditProjectPage` senza campo `reason` ⇒ R12 su cambio owner da quella pagina |
| IL-076 | Architect può riportare un'ADR decisa a `PROPOSTA` |
| IL-077 | `mapCategory` può restituire vuoto, il backend richiede la categoria per debiti `MANUAL` |
| IL-078 | Riga «Sotto-progetto» duplicata in `OverviewTab.tsx` (preesistente) |
| IL-081 | Regressione completa su PostgreSQL non eseguita |
| IL-082 | Audit di sicurezza (estensione, SSRF, cifratura) e SSO Entra ID da pianificare |
