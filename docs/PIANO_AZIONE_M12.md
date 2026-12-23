# Piano d'azione M12 — Remediation da assessment funzionale

> Destinatario: agente di sviluppo esecutore. Documento autosufficiente: ogni task indica file,
> modifica attesa, criteri di accettazione e test. Eseguire i task **nell'ordine indicato**, uno per
> volta, con un commit per task (stile messaggi: vedi `git log --oneline -10`).

## 0. Contesto e vincoli (leggere prima di iniziare)

- Ambiente di **laboratorio / demo**. SSO Entra ID arriverà dopo: **non toccare** `core/auth/providers.py`.
- **Fuori perimetro — NON modificare**:
  - `domain/system_admin.py::purge_all_projects` (cancellare tutto, report inclusi, è voluto).
  - Sicurezza dell'estensione (`browser-extension/content.js`, `manifest.json`), SSRF su
    `RedmineSettingsTestView`, cifratura `core/secrets.py`: verranno trattati in fase di audit.
  - Effort (validazioni ore/giorno, membership): non alimenta rendicontazione.
  - Notifiche / scheduler.
  - Chiusura one-step dello stesso Lead (accettata).
- **Redmine è il master del dato** dei debiti tecnici: CTRL si allinea a Redmine, non il contrario.
- Logica di business **solo in `backend/domain/*`**; le view DRF chiamano il dominio. Ogni violazione
  di regola usa `core.exceptions.RuleViolation(<codice regola>, <messaggio IT>, field=...)`.
- Ogni azione rilevante registra `AdminAuditEvent.record(...)` come negli esempi esistenti.
- UI in italiano tramite i18next (`frontend/src/locales/` o equivalente già in uso): niente stringhe
  hardcoded nuove se il file circostante usa `t(...)`.
- Non cambiare API esistenti in modo incompatibile: aggiungere campi/parametri opzionali.
- Se un task richiede una decisione marcata **[DA CONFERMARE]**, applicare il default indicato e
  annotarlo in `docs/ISSUE_LOG.md`.

### Verifica (da eseguire a fine di ogni task)

- Backend: `ci/run-backend.sh` (ruff + pytest; richiede PostgreSQL di sviluppo). In alternativa,
  da `backend/`: `ruff check .` e `pytest -q <file di test toccati>`.
- Frontend: `ci/run-frontend.sh` (eslint, prettier, tsc, vitest, build). In alternativa, da
  `frontend/`: `npm run lint`, `npx tsc --noEmit`, `npx vitest run`.
- Un task è chiuso solo se i test nuovi passano **e** la suite esistente resta verde.

### Baseline (Task 0)

1. Eseguire `ci/run-backend.sh` e `ci/run-frontend.sh` prima di qualsiasi modifica.
2. Annotare i test già rossi/flaky (noti: IL-063, IL-064) in modo da non confonderli con regressioni.

---

## Task 1 — Archiviazione automatica degli intake respinti  · Priorità ALTA

**Problema**: `domain/lifecycle.py:234-262` (triage non ACCETTATA) aggiorna solo `triage_status`;
il progetto resta BOZZA/INTAKE non archiviato e viene contato da `domain/lifecycle_kpi.py:45`
(`filter(archived=False)`).

**Modifiche**
1. In `triage_intake` (blocco `decision != ACCETTATA`), se `decision == RIFIUTATA`, dopo il save
   chiamare `domain.project_admin.archive_project(project, user=user, reason=f"Intake respinto: {cleaned_notes}")`
   (riusa la funzione esistente, `project_admin.py:113`). Attenzione all'import circolare: import locale.
2. `IN_ATTESA` **non** va archiviato. **[DA CONFERMARE]** default: resta nei KPI.
3. Data migration in `backend/projects/migrations/` che archivia i progetti esistenti con
   `triage_status=RIFIUTATA` e `archived=False` (`archived_reason="Intake respinto (migrazione M12)"`,
   `archived_at=now`). Reversibile come no-op.
4. Verificare che la coda intake (`frontend/src/features/intake/IntakePage.tsx`) e l'API `intake`
   escludano gli archiviati di default; se non lo fanno, aggiungere il filtro lato API
   (`archived=False` salvo `?include_archived=1`).
5. Verificare che la disarchiviazione (`unarchive_project`) di un intake respinto lo riporti in coda:
   comportamento accettabile, nessuna modifica.

**Accettazione**
- Triage RIFIUTATA ⇒ `project.archived is True`, evento audit `project.archived` presente.
- `compute_lifecycle_dashboard` non conta più il progetto.
- Triage IN_ATTESA ⇒ non archiviato.

**Test**: nuovo `backend/tests/test_m12_intake_archive.py` (3 casi sopra + migrazione).

---

## Task 2 — Gate legati ai deliverable  · Priorità ALTA

**Problema**: `evaluate_gate` (`domain/lifecycle.py:400-545`) valuta solo requisiti formali.

**Modifiche in `evaluate_gate`** (aggiungere item con `_gate_item`, senza rimuovere quelli esistenti):

| Gate | Nuovo item (key) | Condizione `ok` |
|---|---|---|
| G3_DESIGN | `solution_design_approved` | esiste `SolutionDesign` del progetto con `status=APPROVATO` |
| G3_DESIGN | `no_open_adr` | nessun `ArchitecturalDecision` in `PROPOSTA` |
| G4_BUILD | `integrations_censite` | **[DA CONFERMARE]** default: almeno una `ProjectIntegration` **oppure** item non bloccante → implementarlo come item informativo `ok=True` con `detail` se assenti (vedi nota) |
| G5_TEST | `test_evidence` | **[DA CONFERMARE]** default: l'ultima sessione eseguita ha almeno una `Evidence` collegata |
| G5_TEST | `no_expired_derogation` | nessuna `StandardDerogation` APPROVATA con scadenza < oggi |

Nota: se serve un item informativo non bloccante, aggiungere a `_gate_item` un parametro opzionale
`blocking: bool = True` e calcolare `blocking` (riga 538) solo sugli item con `blocking=True`.
Esporre il flag nel payload; la UI (`LifecyclePanel.tsx`) deve mostrarlo come avviso (giallo).

- L'override Lead (`gates.override`) resta invariato.
- Messaggi `detail` in italiano, coerenti con gli esistenti.

**Accettazione**
- Avanzamento SOLUTION_DESIGN → REALIZZAZIONE senza SD approvato: `RuleViolation R10` (senza override),
  consentito con override Lead + motivo.
- Item visibili nella checklist gate in UI.

**Test**: estendere i test gate esistenti (cercare `evaluate_gate` / `G3_DESIGN` in `backend/tests/`)
o nuovo `test_m12_gates_deliverables.py`. Aggiornare eventuali fixture E2E che avanzano fase
(`frontend/e2e/`, `core/management/commands/e2e_reset.py`) creando un SD approvato.

---

## Task 3 — Integrità approvazioni deliverable  · Priorità MEDIA

**Modifiche**
1. **Solution Design**: in update (view `api/deliverable_views.py` → spostare la logica in
   `domain/deliverables.py`), se lo SD è `APPROVATO` e cambiano `title`, `version_label`,
   `document_url`, `file` ⇒ `status=IN_REVIEW`, `approved_by=None`, `approved_at=None`, audit
   `deliverable.approval_reset`. Modifica alle sole `notes` non resetta.
2. **ADR**: lo stato `ACCETTATA`/`RESPINTA` può essere impostato solo da chi ha la capability usata
   per l'approvazione SD (verificare quale in `domain/deliverables.py::approve_solution_design`, es.
   `designs.approve`). Architetto può solo `PROPOSTA`/`SUPERATA`. Rimuovere `status` dai campi
   liberamente scrivibili (`deliverable_views.py:97`) e passare dal dominio.
3. **Deroghe scadute**: calcolo lazy — nelle letture (serializer/lista) e in `evaluate_gate` una
   deroga APPROVATA con data scadenza passata è trattata come `SCADUTA` (se lo stato esiste nel
   modello `StandardDerogation.Status`; altrimenti esporre campo calcolato `is_expired`). Niente job.

**Accettazione / Test**: `test_m12_deliverables_integrity.py` (reset su modifica, ADR 403/RuleViolation
per architetto, deroga scaduta).

---

## Task 4 — Chiusura dei bypass di processo  · Priorità MEDIA

1. **Bulk correct** (`domain/lifecycle.py:756`): rifiutare `target_phase == CHIUSURA`
   (`RuleViolation("R5", "La fase Chiusura si raggiunge solo con la chiusura formale (R5).")`).
2. **Cambio owner via PATCH** (`api/project_views.py:335-342`): se il payload contiene `owner` o
   `co_architects` e il progetto non è BOZZA, delegare a `lifecycle.reassign_project` (`lifecycle.py:704`)
   richiedendo `reason` nel payload; senza `reason` ⇒ 400 con codice R12. Su BOZZA comportamento invariato.
3. **Riapertura** (`domain/closure.py:388-401`):
   - nuovo parametro obbligatorio `next_verification_date` (non passata, R3);
   - ripristinare `lifecycle_phase` al `from_phase` dell'ultima `ProjectPhaseTransition` con
     `to_phase=CHIUSURA` (fallback `GO_LIVE`), registrando una transizione inversa con motivo;
   - pianificare una sessione con `sessions.plan_session(...)`;
   - la riga `ProjectClosure` resta come storico; aggiungere in audit `{"closure_id": ..., "reason": ...}`.
   - Aggiornare view (`project_views.py` reopen) e UI `ClosureTab.tsx` (campo data nel dialog).

**Test**: `test_m12_process_bypass.py` (bulk→CHIUSURA rifiutato; PATCH owner senza reason 400, con reason
crea `ProjectAssignmentHistory`; reopen ripristina fase e crea sessione PIANIFICATA).

---

## Task 5 — Quadratura debiti con Redmine (Redmine master)  · Priorità ALTA

Contesto: `frontend/src/features/governance/RedmineDebtSyncPanel.tsx`, bridge
`frontend/src/lib/redmineBridge.ts`, estensione `browser-extension/background.js` (supporta già
`limit`/`offset`, righe 301-315). Backend `domain/governance.py::create_debt` (R4 alla riga 125) e
update (riga 250).

### 5a. Estrazione logica pura + test (prerequisito)
- Spostare `mapSeverity`, `mapCategory`, `isRedmineClosed`, `parseRedmineDate` e il calcolo della
  `reconciliation` (useMemo righe 153-195) in `frontend/src/lib/redmineDebtSync.ts` come funzioni pure.
- Test Vitest `frontend/src/lib/redmineDebtSync.test.ts` con fixture di issue (aperta/chiusa, data
  ISO e dd/mm/yyyy, custom field mancanti, debito solo-CTRL).

### 5b. Paginazione completa
- In `loadFromRedmine` iterare `offset` a passi di 100 finché `offset < total_count` (tetto di
  sicurezza 2000 issue, con avviso in UI se superato). Stessa cosa in
  `features/intake/RedmineTicketsPanel.tsx:58`.
- Il bucket "Solo in CTRL" va mostrato solo se il caricamento è completo (altrimenti avviso).

### 5c. Scadenza Redmine preservata
- Backend: aggiungere a `create_debt` e all'update il parametro `source: str = "CTRL"`. Se
  `source == "REDMINE"` e `external_id` valorizzato, **la regola "scadenza non passata" non si applica**
  (resta obbligatoria la presenza). Esporre `source` come campo write-only opzionale nel serializer
  `debts`; validare valori `{"CTRL","REDMINE"}`.
- Frontend: eliminare il ripiego `+30gg` (righe 211-213, 221) e inviare `due_date: rmDue`,
  `source: "REDMINE"`. Se Redmine non ha data ⇒ bloccare l'import con messaggio chiaro.

### 5d. Azione "Allinea da Redmine" sul bucket MISMATCH
- Per ogni riga mismatch, pulsante (e azione massiva "Allinea tutti") che aggiorna il debito CTRL
  ai valori Redmine: `due_date` (con `source="REDMINE"`), stato (se Redmine chiuso ⇒ chiamare
  `debts/:id/close` con nota "Chiuso su Redmine #id"; se Redmine riaperto e CTRL chiuso ⇒ **non**
  riaprire, mostrare avviso: **[DA CONFERMARE]**), `severity`, `category`.
- Audit backend `debt.synced_from_redmine` con i campi cambiati (emesso nel dominio quando `source=REDMINE`).

### 5e. Bucket "Solo in CTRL"
- Mostrare per ciascuno l'azione suggerita: "Debito non presente su Redmine — crearlo su Redmine"
  (solo testo/link alla new issue di Redmine; **nessuna scrittura su Redmine**).

**Accettazione**
- Import di un'issue con scadenza passata ⇒ debito CTRL con la stessa data (scaduto).
- Con >100 issue tutte vengono confrontate.
- Dopo "Allinea tutti" il bucket MISMATCH è vuoto (al reload).

**Test**: Vitest (5a, 5b con bridge mockato); pytest `test_m12_redmine_debt_source.py`
(create/update con `source=REDMINE` accetta data passata; con `source=CTRL` la rifiuta; audit).

---

## Task 6 — Sincronizzazione CI da Distinta  · Priorità BASSA

`domain/census.py:170-188` (`sync_distinta_cis`):
- Non usare `name[:40]` come codice: se Distinta fornisce un identificativo CI usarlo; altrimenti
  generare codice univoco (`slug` troncato + suffisso hash 6 char) e cercare prima per nome esatto.
- Nessuna rimozione automatica: restituire nella risposta l'elenco dei CI presenti in CTRL e non in
  Distinta, mostrato in UI (`DistintaSdPicker.tsx` / `OverviewTab.tsx`) come avviso.

**Test**: pytest su collisione di nomi lunghi e su CI "orfani" riportati.

---

## Task 7 — Allineamento versioni e documentazione  · Priorità MEDIA

1. Versione unica **2.2.0**: `backend/core/__init__.py:3`, `backend/pyproject.toml:3`,
   `frontend/src/lib/version.ts:2`, `frontend/package.json`, `SPECTACULAR_SETTINGS["VERSION"]`
   in `backend/config/settings/base.py:152`.
2. Creare `docs/HANDOVER_M10_M11.md` (Redmine bridge, Distinta, Excel v2, purge) e
   `docs/HANDOVER_M12.md` (questo piano: cosa è stato fatto, decisioni [DA CONFERMARE] applicate).
3. Aggiornare `docs/STATO_SVILUPPO.md` (righe M10, M11, M12), `README.md` (stato milestone),
   `docs/ISSUE_LOG.md` (nuove voci IL-065+ per ogni decisione di default presa).

---

## Task 8 — Regressione completa  · Priorità ALTA (ultimo)

1. `ci/run-all.sh --with-e2e`.
2. Documentare esito, numero test e tempi in `docs/HANDOVER_M12.md`.
3. Nessun deploy: M10/M11/M12 non sono in produzione; il deploy è fuori dal perimetro dell'agente.

---

## Decisioni aperte (default applicati se non diversamente indicato)

| ID | Tema | Default |
|---|---|---|
| D1 | Intake IN_ATTESA nei KPI | restano conteggiati |
| D2 | Requisiti G4 (integrazioni) e G5 (evidenze di test) | G4 informativo non bloccante; G5 bloccante su evidenze |
| D3 | Chiusura ammessa da qualsiasi fase | invariato (nessun vincolo di fase) — non implementare finché non confermato |
| D4 | Debito riaperto su Redmine ma chiuso in CTRL | nessuna riapertura automatica, solo avviso |
| D5 | Perimetro master Redmine (solo debiti vs anche intake/progetti) | solo debiti tecnici |
| D6 | Scrittura verso Redmine | esclusa (sola lettura) |

## Ordine di esecuzione consigliato

0 → 1 → 2 → 5a → 5b → 5c → 5d → 5e → 3 → 4 → 6 → 7 → 8
