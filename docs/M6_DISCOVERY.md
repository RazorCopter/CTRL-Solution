# M6+ — DISCOVERY · Da "Controlli" a Gestione E2E del Progetto per il Solution Architect

> **Fase 1 — Analisi (APPROVATA con integrazioni del 17/12/2026)**
> Data analisi: 17/12/2026 · Branch verificato: `main` (`e7a1501`, release `v1.3.0`) · Stato: **APPROVATA — avvio M6.B1**
> Fonti verificate: `docs/assessment/*`, `docs/00_DISCOVERY.md`, `docs/STATO_SVILUPPO.md`, `docs/ISSUE_LOG.md`, `docs/M3_KPI.md`, `docs/M4_REPORT.md`, `docs/M4_SNAPSHOT.md`, `doc/BASELINE_TECNICO_FUNZIONALE.md` + codice sorgente reale su `main`.
> Legenda affidabilità: **[V]** = verificato sul codice reale · **[P]** = proposta progettuale da approvare.

---

## Indice

1. [Verifica dello stato reale del codice (`main`)](#1-verifica-dello-stato-reale-del-codice-main)
2. [Gap Analysis voce per voce (Perimetro 1–11)](#2-gap-analysis-voce-per-voce-perimetro-111)
3. [Proposta di Modello Dati e Diagramma ER](#3-proposta-di-modello-dati-e-diagramma-er)
4. [Macchina a Stati delle Fasi e Regole dei Gate (R8–R14)](#4-macchina-a-stati-delle-fasi-e-regole-dei-gate-r8r14)
5. [Nuove Capability e Matrice Ruoli (RBAC)](#5-nuove-capability-e-matrice-ruoli-rbac)
6. [Nuove Schermate (Wireframe Testuali) e Impatto sulla Navigazione](#6-nuove-schermate-wireframe-testuali-e-impatto-sulla-navigazione)
7. [Impatto su KPI, Report PDF e Import Excel](#7-impatto-su-kpi-report-pdf-e-import-excel)
8. [Rischi e Alternative Scartate](#8-rischi-e-alternative-scartate)
9. [Piano di Sviluppo a Milestone/Blocchi con Modelli AI ed Effort](#9-piano-di-sviluppo-a-milestoneblocchi-con-modelli-ai-ed-effort)
10. [Domande Aperte Bloccanti (con Default Proposto)](#10-domande-aperte-bloccanti-con-default-proposto)

---

## 1. Verifica dello stato reale del codice (`main`)

La verifica diretta su branch `main` (`e7a1501`, v1.3.0) conferma l'architettura descritta nei documenti `docs/assessment/*`, con **4 disallineamenti reali** da considerare prima di progettare M6+ **[V]**:

1. **Capability riservate = 6 (non 5)**: in `backend/core/capabilities.py` esistono oggi **20 capability** totali e **6** in `RESERVED_CAPABILITIES`, perché v1.2/v1.3 ha aggiunto `REOPEN_PROJECT = "projects.reopen"`.
2. **Disallineamento frontend RBAC**: `frontend/src/lib/permissions.ts` elenca ancora 19 capability (`projects.reopen` non è presente in `CAPABILITIES`). Andrà allineato nel primo blocco utile.
3. **`Project.demand_id` già presente**: `backend/projects/models.py` espone già `demand_id` (`CharField(60)`), `type` (`BUSINESS|ITxIT`), `description`, `suppliers` (M2M), `co_architects` (M2M), `ProjectLink` (`RFC|REPO|SHAREPOINT|ALTRO`) e `archived*`. Non vanno duplicati.
4. **`TechnicalDebt.control_key` è oggi `NOT NULL` (`on_delete=PROTECT`)**: in `backend/assessments/models.py`, un debito tecnico non può oggi esistere senza un `ControlKey` del catalogo. Estendere il debito tecnico a origini ADR / Deroga / Manuale richiederà una migrazione additiva che renda `control_key` nullable con un vincolo `CheckConstraint` coerente per origine, preservando al 100% R4/R5 e i KPI M3.
5. **Audit applicativo già pronto per la Timeline**: `AdminAuditEvent` (`core/models.py`) + `HistoricalRecords` (`django-simple-history`) su tutti i `TrackedModel` + `GET /api/v1/admin/audit` (v1.2) forniscono già la base per costruire una timeline cronologica di progetto senza reinventare il meccanismo di tracciatura.

---

## 2. Gap Analysis voce per voce (Perimetro 1–11)

| # | Area funzionale | Stato attuale su `main` **[V]** | Gap da colmare **[P]** | Impatto su invarianti |
|---|---|---|---|---|
| **1** | **Intake e anagrafica estesa** | `Project` ha `code`, `demand_id`, `name`, `description`, `change_office`, `pm`, `owner`, `co_architects`, `suppliers`, `type`, date, `ProjectLink`. Manca qualsiasi concetto di richiesta di ingaggio, sponsor, applicazioni/CI impattati e stakeholder multi-ruolo. | Aggiungere campi intake su `Project` (richiedente, data richiesta, motivazione, sponsor, priorità intake, esito triage), catalogo anagrafico `ApplicationCI` (M2M con `Project`) e modello `ProjectStakeholder` (ruoli: Sponsor, PM, EA, TA, Security, Business, Altro). | Nessuno su KPI/R1–R7. Tutte le scritture UI impostano `managed_in_app=True` (IL-012). |
| **2** | **Ciclo di vita e fasi** | Esiste solo `Project.status` (`BOZZA\|ATTIVO\|SOSPESO\|IN_CHIUSURA\|CHIUSO`), usato direttamente da M3 KPI (A1) e R5. Non esistono fasi di progetto né stage gate. | Introdurre una dimensione **ortogonale** `Project.lifecycle_phase` (7 fasi da `INTAKE` a `CHIUSURA`), storico `ProjectPhaseTransition` e `StageGateEvaluation` collegati alle sessioni di controllo e alla checklist R5. | **Critico**: mantenere `Project.status` invariato garantisce 0 impatti su A1–A17 e sul dataset reale (IAA 65,91%). |
| **3** | **Assegnazione e presidio** | `Project.owner` e `co_architects` sono modificabili senza motivo né storico dedicato (solo diff tecnico `django-simple-history`). Manca la coda di triage per il Lead e la vista di carico per fase/stato. | Introdurre `ProjectAssignmentHistory` (owner/co-architetti, motivo obbligatorio in riassegnazione, audit `project.assigned`), azione di triage/assegnazione Lead e vista carico team (solo fattuale, IL-043). | Nessuno sui KPI esistenti. `by_architect` resta escluso dai report (IL-043). |
| **4** | **Effort del Solution** | In M3 `effort` conta solo n° sessioni eseguite e n° progetti attivi (A12). Non esiste registrazione di ore/giorni-uomo né stima pianificata vs consuntivo per attività. | Introdurre `EffortEstimate` (stima pianificata per progetto/attività) ed `EffortEntry` (consuntivo: progetto, utente, data, ore/gg, categoria attività, nota) + aggregazioni per progetto, periodo e attività. | **Vincolo IL-043**: nessuna metrica qualitativa, ranking o confronto tra persone; solo carico e presidio fattuale. |
| **5** | **Deliverable architetturali** | Solo `ProjectLink` generici (`RFC\|REPO\|SHAREPOINT\|ALTRO`) ed `Evidence` legate al singolo controllo. Nessun censimento strutturato di Solution Design, ADR, integrazioni/API o deroghe agli standard. | Nuove entità: `SolutionDesign` (versione, stato, approvazione, link/allegato), `ArchitecturalDecision` (ADR), `ProjectIntegration` (sistemi, protocollo, direzione, stato), `StandardDerogation` (standard, motivazione, scadenza, collegamento opzionale a Board/Debito). | Nessuno su R1–R7. `Evidence` e `ProjectLink` restano intatti. |
| **6** | **Controlli (esistente)** | `VerificationSession`, `ControlAssessment`, `Evidence`, IAA, R1–R7 completi e testati. | Aggiungere `VerificationSession.lifecycle_phase` valorizzata **automaticamente** con la fase corrente del progetto alla creazione della sessione (modificabile) per collegare una sessione allo stage gate di riferimento senza alterare calcoli o flussi esistenti. | **Zero regressioni**: IAA, ricicli, aging, R1–R7 invariati. |
| **7** | **Debito tecnico esteso** | `TechnicalDebt` ha `control_key` (NOT NULL), `external_id`, `description`, `owner`, `due_date`, `status`, `closed_at`, `origin_assessment`. Nasce solo da un esito controllo. | Estendere `TechnicalDebt` con `origin_kind` (`CONTROL\|ADR\|DEROGATION\|MANUAL`), `control_key` nullable, `origin_adr` FK, `origin_derogation` FK, `category`, `severity`, `remediation_plan`. | **Invarianza M3/v1**: `debts_board`, conteggi A13 e payload snapshot v1 considerano **SOLO** `origin_kind=CONTROL` (test di invarianza dedicato). I debiti `ADR`/`DEROGATION`/`MANUAL` compaiono solo in `/kpi/lifecycle`, nello scadenzario e in `/debiti` (con badge origine). In chiusura R5 vale **R14.b**. |
| **8** | **RAID log & Verbali** | Non presenti (`Evidence.Kind` ha `VERBALE`/`MINUTA` ma solo come allegato a un singolo `ControlAssessment`). | Nuove entità `RaidItem` (`RISK\|ACTION\|ISSUE\|DEPENDENCY`, owner, severità, scadenza, stato, mitigazione) e `MeetingMinute` (data, titolo, partecipanti, sintesi, link/allegato) con relazione `MeetingMinute 1──N RaidItem` (azioni generate dal verbale). | Nessuno su R1–R7. |
| **9** | **Timeline del progetto** | Esiste `/audit` solo per Admin (globale, `AdminAuditEvent`). Non esiste una vista cronologica per singolo progetto accessibile a tutti i ruoli con `portfolio.read`. | Servizio di dominio `domain/timeline.py` che aggrega in un feed cronologico unificato **solo tramite whitelist esplicita di azioni legate al progetto** (`AdminAuditEvent` filtrati su whitelist + eventi di dominio: fasi, assegnazioni, sessioni, ADR, deliverable, debiti, Board, RAID, chiusura). Eventi admin/utenti/backup/import **non compaiono mai** (test dedicato per utente con solo `portfolio.read`). | Sola lettura (`portfolio.read`), nessun leak di eventi amministrativi. |
| **10** | **Cruscotti** | Home `/` ha cruscotto KPI M3 (A1–A17) con filtri URL. Non ha viste per pipeline fasi, scadenze gate/RAID o consuntivo effort. | Aggiungere una seconda vista/tab o pagina dedicata (es. `/pipeline` o tab su Home «Controlli» / «Ciclo di vita & Carico») alimentata da nuovo endpoint `GET /api/v1/kpi/lifecycle` lasciando `GET /api/v1/kpi/dashboard` e i KPI A1–A17 **immutati**. | **Zero impatti** sui 445 test backend e valori di riferimento M3. |
| **11** | **Report PDF** | `ReportSnapshot` (`schema_version="1"`), `domain/report_payload.py`, renderer ReportLab `reports/render/` (0 query). | Estendere il payload `PROJECT` in `domain/report_payload.py` (sezioni additive: ciclo di vita/fasi, stakeholder/CI, deliverable/ADR/deroghe, RAID aperti, effort aggregato per attività/progetto), incrementare `SCHEMA_VERSION = "2"`, mantenere retrocompatibilità di rendering per snapshot `"1"` già esistenti. | Trigger immutabilità intatto, niente float nel JSON canonico, 0 query nel renderer, vincolo IL-043 rispettato. |

---

## 3. Proposta di Modello Dati e Diagramma ER

### 3.1 Scelta strutturale: nuova app `lifecycle` + estensioni mirate **[P]**

Per evitare di gonfiare `projects` o creare dipendenze circolari con `assessments` (cfr. `IL-009`), si propone di:
- **Estendere** `registry` (nuova anagrafica `ApplicationCI`), `projects` (campi intake, `lifecycle_phase`, stakeholder), `assessments` (`VerificationSession.lifecycle_phase`, estensione `TechnicalDebt`).
- **Creare una nuova app Django `backend/lifecycle/`** per le entità del ciclo di vita E2E: fasi/gate, assegnazioni, effort, deliverable/ADR/integrazioni/deroghe, RAID e verbali.

Tutti i nuovi modelli estendono `TrackedModel` (UUID, `created_at/updated_at`, `created_by/updated_by`, `version` per optimistic locking) e includono `HistoricalRecords()`.

### 3.2 Estensioni a entità esistenti

| Entità esistente | Campi aggiunti (tutti additivi / nullable o con default) | Note di compatibilità |
|---|---|---|
| `projects.Project` | `lifecycle_phase` (`CharField`, default `"INTAKE"`, migrazione dati per progetti esistenti), `intake_requester` (`CharField(200)`), `intake_requested_at` (`DateField`, null), `intake_reason` (`TextField`), `intake_priority` (`ALTA\|MEDIA\|BASSA`, blank), `sponsor` (`FK→Person`, null), `triage_status` (`DA_VALUTARE\|ACCETTATA\|RIFIUTATA\|IN_ATTESA`, default `"ACCETTATA"` per progetti esistenti, `"DA_VALUTARE"` per nuovi intake), `triage_notes` (`TextField`), `applications` (`M2M→registry.ApplicationCI`, blank) | `Project.status` resta intatto. Nessuna rottura su M1–M5. |
| `assessments.VerificationSession` | `lifecycle_phase` (`CharField(20)`, blank, default `""`) | Valorizzata automaticamente con `project.lifecycle_phase` alla creazione della sessione (modificabile). |
| `assessments.TechnicalDebt` | `origin_kind` (`CONTROL\|ADR\|DEROGATION\|MANUAL`, default `"CONTROL"`), `control_key` reso **nullable** (`null=True, blank=True`), `origin_adr` (`FK→lifecycle.ArchitecturalDecision`, null), `origin_derogation` (`FK→lifecycle.StandardDerogation`, null), `category` (`ARCHITETTURALE\|SICUREZZA\|DATI\|INTEGRAZIONE\|DOCUMENTALE\|OPERATIVO`, blank), `severity` (`CRITICA\|ALTA\|MEDIA\|BASSA`, default `"MEDIA"`), `remediation_plan` (`TextField`, blank) | `CheckConstraint`: se `origin_kind="CONTROL"` allora `control_key IS NOT NULL`. Tutti i record esistenti ricevono `origin_kind="CONTROL"`. |
| `registry.Person` | *(nessuna modifica a `Person.Kind`)* | I ruoli progettuali stanno esclusivamente in `ProjectStakeholder.role`. |

### 3.3 Nuove entità

- **`registry.ApplicationCI`**: `code` (unique, es. codice CMDB/APM), `name`, `domain_area`, `criticality` (`ALTA|MEDIA|BASSA`), `active`.
- **`projects.ProjectStakeholder`**: `project`, `person` (`FK→Person`), `role` (`SPONSOR|PM|EA|TA|SECURITY|BUSINESS|FORNITORE|ALTRO`), `notes`. Unique `(project, person, role)`.
- **`lifecycle.ProjectPhaseTransition`**: `project`, `from_phase`, `to_phase`, `transitioned_at`, `transitioned_by` (`FK→User`), `gate_outcome` (`PASSATO|PASSATO_CON_RISERVA|FORZATO_LEAD|NA`), `notes`.
- **`lifecycle.StageGateEvaluation`**: `project`, `gate_code` (`G1_INTAKE|G2_ANALISI|G3_DESIGN|G4_BUILD|G5_TEST|G6_CHIUSURA`), `status` (`NON_AVVIATO|IN_VALUTAZIONE|APPROVATO|APPROVATO_CON_RISERVA|RESPINTO`), `evaluated_at`, `evaluated_by` (`FK→User`), `linked_session` (`FK→VerificationSession`, null), `checklist_snapshot` (`JSONField`), `notes`.
- **`lifecycle.ProjectAssignmentHistory`**: `project`, `previous_owner` (`FK→User`, null), `new_owner` (`FK→User`, null), `co_architects_snapshot` (`JSONField`), `reason` (`TextField`), `changed_by` (`FK→User`), `changed_at`.
- **`lifecycle.EffortEstimate`**: `project`, `activity` (`ANALISI|DESIGN|REVIEW|RIUNIONI|CONTROLLI|SUPPORTO`), `planned_hours` (`DecimalField(7,2)`), `notes`. Unique `(project, activity)`.
- **`lifecycle.EffortEntry`**: `project`, `user` (`FK→User`), `work_date` (`DateField`), `activity` (stesse choices), `hours` (`DecimalField(5,2)`, > 0 e <= 24), `notes`.
- **`lifecycle.SolutionDesign`**: `project`, `version_label` (es. `v1.0`), `title`, `status` (`BOZZA|IN_REVIEW|APPROVATO|SUPERATO`), `document_url`, `file` (upload con stessa whitelist/limite 10 MB delle evidenze), `approved_by` (`FK→User`, null), `approved_at`, `notes`.
- **`lifecycle.ArchitecturalDecision`** (ADR): `project`, `code` (es. `ADR-001`, unique per progetto), `title`, `status` (`PROPOSTA|ACCETTATA|SUPERATA|RESPINTA`), `context`, `options_considered`, `decision`, `consequences`, `decided_at`, `decided_by` (`FK→User`, null).
- **`lifecycle.ProjectIntegration`**: `project`, `source_system` (`CharField` o `FK→ApplicationCI`), `target_system`, `protocol` (`REST|SOAP|EVENT|BATCH|DB|FILE|ALTRO`), `direction` (`INBOUND|OUTBOUND|BIDIREZIONALE`), `status` (`IDENTIFICATA|IN_DESIGN|CONFERMATA|DEPRECATA`), `description`.
- **`lifecycle.StandardDerogation`**: `project`, `standard_ref`, `title`, `rationale`, `risk_mitigation`, `status` (`RICHIESTA|APPROVATA|RESPINTA|SCADUTA|RIENTRATA`), `expiry_date`, `board_decision` (`FK→BoardDecision`, null).
- **`lifecycle.MeetingMinute`**: `project`, `meeting_date`, `title`, `attendees` (`TextField`), `summary` (`TextField`), `external_url`, `file` (opzionale).
- **`lifecycle.RaidItem`**: `project`, `kind` (`RISK|ACTION|ISSUE|DEPENDENCY`), `code` (es. `R-001`/`A-001`), `title`, `description`, `severity` (`CRITICA|ALTA|MEDIA|BASSA`), `status` (`APERTO|IN_CORSO|MITIGATO|CHIUSO`), `owner` (`FK→Person`, null), `due_date`, `mitigation_plan`, `source_minute` (`FK→MeetingMinute`, null).

### 3.4 Diagramma ER (estensioni e nuove entità)

```mermaid
erDiagram
    ApplicationCI }o--o{ Project : "impattate"
    Person ||--o{ ProjectStakeholder : "partecipa"
    Project ||--o{ ProjectStakeholder : "stakeholder"
    Project ||--o{ ProjectPhaseTransition : "storico_fasi"
    Project ||--o{ StageGateEvaluation : "gate"
    VerificationSession ||--o{ StageGateEvaluation : "evidenza_gate"
    Project ||--o{ ProjectAssignmentHistory : "storico_assegnazioni"
    Project ||--o{ EffortEstimate : "stime"
    Project ||--o{ EffortEntry : "consuntivo"
    Project ||--o{ SolutionDesign : "deliverable"
    Project ||--o{ ArchitecturalDecision : "adr"
    Project ||--o{ ProjectIntegration : "integrazioni"
    Project ||--o{ StandardDerogation : "deroghe"
    BoardDecision ||--o{ StandardDerogation : "approva_board"
    ArchitecturalDecision ||--o{ TechnicalDebt : "genera_debito"
    StandardDerogation ||--o{ TechnicalDebt : "genera_debito"
    Project ||--o{ MeetingMinute : "verbali"
    Project ||--o{ RaidItem : "raid"
    MeetingMinute ||--o{ RaidItem : "azioni_derivate"
```

---

## 4. Macchina a Stati delle Fasi e Regole dei Gate (R8–R14)

### 4.1 Separazione tra `Project.status` (invariato) e `Project.lifecycle_phase` (nuovo)

- **`Project.status`** (`BOZZA`, `ATTIVO`, `SOSPESO`, `IN_CHIUSURA`, `CHIUSO`) continua a governare il perimetro KPI M3 (A1) e la chiusura R5.
- **`Project.lifecycle_phase`** governa l'avanzamento tecnico-architetturale del Solution Architect:
  1. `INTAKE` — Richiesta di ingaggio ricevuta, in attesa di triage e assegnazione Lead.
  2. `ANALISI` — Analisi requisiti, CI impattati, stakeholder, prime stime effort e applicabilità controlli.
  3. `SOLUTION_DESIGN` — Redazione Solution Design, ADR, integrazioni/API, prime verifiche controlli.
  4. `REALIZZAZIONE` — Presidio sviluppo/build, verifiche intermedie, gestione debiti/RAID/deroghe.
  5. `TEST` — Verifica resilienza/test, controlli pre-rilascio, rientro bloccanti o escalation Board.
  6. `GO_LIVE` — Prontezza al rilascio in produzione e verifiche post-rilascio immediate.
  7. `CHIUSURA` — Checklist R5, consegna documentazione finale (DOC-01/02) e chiusura formale.

```mermaid
stateDiagram-v2
    [*] --> INTAKE
    INTAKE --> ANALISI : G1 Triage & Assegnazione
    ANALISI --> SOLUTION_DESIGN : G2 Scope & Stima
    SOLUTION_DESIGN --> REALIZZAZIONE : G3 Design Approvato
    REALIZZAZIONE --> TEST : G4 Build & Controlli Intermedi
    TEST --> GO_LIVE : G5 Readiness Go-Live
    GO_LIVE --> CHIUSURA : G6 Chiusura R5
    CHIUSURA --> [*]

    SOLUTION_DESIGN --> ANALISI : Ritorno (motivo)
    REALIZZAZIONE --> SOLUTION_DESIGN : Ritorno (motivo)
    TEST --> REALIZZAZIONE : Ritorno (motivo)
    GO_LIVE --> TEST : Ritorno (motivo)
```

### 4.2 Nuove regole di dominio R8–R14 (R1–R7 invariate)

| Regola | Nome | Semantica verificabile |
|---|---|---|
| **R8** | **Triage & Gate G1 (`INTAKE → ANALISI`)** | Il passaggio da `INTAKE` ad `ANALISI` richiede `triage_status=ACCETTATA`, un `owner` assegnato (eseguito dal Lead con `intake.triage`) e la **data della prima verifica** per creare contestualmente la `VerificationSession` `PIANIFICATA` (stesso comportamento del wizard di censimento: nessun progetto passa ad `ATTIVO` senza una prossima verifica). Imposta `Project.status = ATTIVO` se era `BOZZA` e registra `ProjectAssignmentHistory`. |
| **R9** | **Coerenza Fase ↔ Stato operativo** | Un progetto in `CHIUSO` (approvazione R5) viene portato automaticamente a `lifecycle_phase = CHIUSURA`. Un progetto in `SOSPESO` congela le transizioni di fase (salvo riattivazione). Una riapertura Admin (`projects.reopen`) riporta `status=ATTIVO` lasciando tracciata la fase precedente. |
| **R10** | **Gate guidati (warning vs blocco)** | I gate G2–G5 verificano prerequisiti configurati (es. G2: stakeholder + CI + applicabilità controlli; G3: almeno un `SolutionDesign` `APPROVATO` e nessuna ADR bloccante in `PROPOSTA`; G4: almeno una `VerificationSession` `ESEGUITA`; G5: nessun controllo `BLOCCANTE` `NON_CONFORME` senza `BoardDecision=APPROVATA_DEROGA` e `golive_planned_date` valorizzata). L'Architect può avanzare se il gate è **verde**; il Lead (`gates.override`) può approvare **con riserva** con motivazione obbligatoria ($\ge 5$ caratteri, coerente con Board) e audit `gate.overridden`. **G6 coincide con R5** (non aggirabile: R5 resta inviolabile). |
| **R11** | **Ritorno a fase precedente** | È ammesso retrocedere di fase (es. `TEST → REALIZZAZIONE`) solo con motivazione obbligatoria ($\ge 5$ caratteri), registrata in `ProjectPhaseTransition` e in `AdminAuditEvent`. |
| **R12** | **Riassegnazione tracciata** | Ogni cambio di `Project.owner` o `co_architects` su progetto non in `BOZZA` richiede un motivo obbligatorio ($\ge 5$ caratteri) e crea un record `ProjectAssignmentHistory` + evento audit `project.reassigned`. |
| **R13** | **Effort: limiti e non-valutazione (IL-043)** | `EffortEntry.hours` deve essere $> 0$ e $\le 24$ per singolo record; un Architect inserisce/modifica solo le proprie righe (`effort.log_own`, eventuale modifica/eliminazione motivata con $\ge 5$ caratteri se auditata). Il **dettaglio delle ore per persona** è visibile **solo a Lead e Admin** (`effort.view_team`). **Monitoraggio** vede **solo aggregati per progetto e attività** (`effort.view_aggregate`). **Vietato** esporre ranking, confronti di produttività o IAA per persona nelle viste effort/team e nei PDF. |
| **R14** | **Debito tecnico multi-origine** | Un `TechnicalDebt` con `origin_kind=CONTROL` richiede `control_key` (e governa R4/KPI M3/snapshot v1); con `origin_kind=ADR` richiede `origin_adr`; con `origin_kind=DEROGATION` richiede `origin_derogation`; con `origin_kind=MANUAL` richiede `description` non vuota e `category`. R4, `debts_board`, conteggi A13 e payload v1 considerano **SOLO** `origin_kind=CONTROL`. |
| **R14.b** | **Impatto debiti estesi su chiusura R5** | Estensione esplicita a R5 (approvata su Q7): un debito aperto di origine `ADR`/`DEROGATION`/`MANUAL` impedisce l'esito `CERTIFICATO` (portando a `CHIUSO_CON_DEBITI`, come i debiti da controllo). Un progetto con soli debiti `origin_kind=CONTROL` produce **esattamente lo stesso esito di chiusura di oggi** (verificato con test di invarianza dedicato). |

---

## 5. Nuove Capability e Matrice Ruoli (RBAC)

Fonte unica: `backend/core/capabilities.py` + specchio 1:1 in `frontend/src/lib/permissions.ts` + test di matrice in `test_m5_security_baseline.py`.
Le **6 capability riservate** (`imports.run`, `users.manage`, `privileges.manage`, `projects.delete`, `backups.manage`, `projects.reopen`) restano **non delegabili**.

| Nuova Capability | Descrizione | Architect | Lead | Monitoraggio | Admin |
|---|---|:---:|:---:|:---:|:---:|
| `intake.submit` | Inserire una richiesta di ingaggio (Intake) | ✔ | ✔ | | ✔ |
| `intake.triage` | Valutare richieste in coda, accettare/rifiutare e assegnare owner/co-architetti | | ✔ | | ✔ |
| `lifecycle.advance` | Avanzare/retrocedere fase progetto quando i gate sono soddisfatti | ✔ (propri) | ✔ | | ✔ |
| `gates.override` | Approvare un gate G2–G5 con riserva (motivo obbligatorio, mai G6/R5) | | ✔ | | ✔ |
| `effort.log_own` | Registrare e modificare il proprio consuntivo effort e le stime dei propri progetti | ✔ | ✔ | | ✔ |
| `effort.view_aggregate` | Visualizzare gli aggregati effort per progetto e attività (senza dettaglio per persona) | ✔ | ✔ | ✔ | ✔ |
| `effort.view_team` | Visualizzare il dettaglio ore e carico per persona (solo fattuale, IL-043) | | ✔ | | ✔ |
| `deliverables.manage` | Gestire Solution Design, ADR, Integrazioni e Deroghe (propri / tutti per Lead) | ✔ (propri) | ✔ | | ✔ |
| `deliverables.approve` | Approvare Solution Design e Deroghe (oltre al Board) | | ✔ | | ✔ |
| `raid.manage` | Gestire RAID log e Verbali di riunione (propri / tutti per Lead) | ✔ (propri) | ✔ | | ✔ |

> **Nota allineamento**: aggiungere `REOPEN_PROJECT = "projects.reopen"` in `frontend/src/lib/permissions.ts` nel primo blocco M6.

---

## 6. Nuove Schermate (Wireframe Testuali) e Impatto sulla Navigazione

### 6.1 Impatto sulla Sidebar (`AppShell.tsx`) e Command Palette (`Ctrl+K`)

Per evitare affollamento della sidebar, le funzionalità di progetto restano dentro la scheda progetto (`/progetti/:id`), mentre a livello globale si aggiungono **solo 2 nuove voci** (e si rinomina il gruppo "Controlli" in "Progetti & Governance"):

```text
PANORAMICA
  [LayoutDashboard] Panoramica          (/)            — Tab: "Controlli KPI" (invariata) | "Pipeline & Carico"
PROGETTI & GOVERNANCE
  [Inbox]           Intake & Triage     (/intake)      — Coda richieste + form nuovo intake (NUOVA)
  [Columns3]        Progetti            (/progetti)    — Elenco + vista Kanban/Pipeline per fase
  [Gavel]           Debiti & Board      (/debiti)      — Estesa con filtro origine debito + Deroghe
  [Clock]           Effort & Carico     (/effort)      — Mio consuntivo + vista carico team (NUOVA)
  [FileText]        Report PDF          (/report)
CONFIGURAZIONE
  [BookMarked]      Catalogo
  [Contact]         Anagrafiche                        — + Tab "Applicazioni / CI"
  [Upload]          Import Excel
```

### 6.2 Wireframe Testuali delle Schermate Chiave

#### A) Scheda Progetto Estesa (`/progetti/:id`) — Header Fase + Tab
```text
+----------------------------------------------------------------------------------+
| SOL-2026-014 · Migrazione Core Pagamenti   [ATTIVO]  [Fase: SOLUTION DESIGN]     |
| Demand: DEM-9921 · Ufficio: Gestione Canali · Owner: N. Barulli · Go-live: 06/27 |
|                                            [Avanza a Realizzazione (G3) v] [PDF] |
+----------------------------------------------------------------------------------+
| Stepper fasi: (✓)Intake -> (✓)Analisi -> (●)Design -> ( )Build -> ( )Test -> ... |
+----------------------------------------------------------------------------------+
| [Panoramica] [Controlli & Sessioni] [Deliverable & ADR] [Debiti & RAID]          |
| [Effort] [Timeline] [Chiusura R5]                                                |
+----------------------------------------------------------------------------------+
| (Contenuto tab attiva: es. Panoramica mostra Stakeholder, CI impattati, Link,    |
|  Stato Gate corrente G3 con checklist verde/ambra e riepilogo IAA/Readiness)     |
+----------------------------------------------------------------------------------+
```

#### B) Coda Intake & Triage (`/intake`)
```text
+----------------------------------------------------------------------------------+
| Intake & Triage                                      [+ Nuova richiesta intake]  |
| Filtri: [Stato: Da valutare v] [Ufficio v] [Priorita v] [Cerca...]               |
+----------------------------------------------------------------------------------+
| Codice | Progetto / Demand  | Richiedente | Data     | Priorita | Stato | Azioni |
|--------+--------------------+-------------+----------+----------+-------+--------|
| INT-01 | Nuovo CRM Rete     | M. Rossi    | 12/12/26 | ALTA     | DA VAL| [Triage]|
| INT-02 | API OpenBanking v3 | L. Bianchi  | 15/12/26 | MEDIA    | IN ATT| [Triage]|
+----------------------------------------------------------------------------------+
| Dialog Triage (Lead): Esito [Accetta / In attesa / Rifiuta] · Owner [Select] ·   |
| Co-architetti [MultiSelect] · Catalogo [2026.1] · Motivo [Textarea] -> [Salva]   |
+----------------------------------------------------------------------------------+
```

#### C) Deliverable & ADR (Tab dentro `/progetti/:id`)
```text
+----------------------------------------------------------------------------------+
| Sub-tab: [Solution Design (2)] [ADR (4)] [Integrazioni / API (6)] [Deroghe (1)]  |
+----------------------------------------------------------------------------------+
| ADR-001 · Adozione Kafka per eventi pagamenti    [ACCETTATA]   10/11/2026        |
|   Contesto: disaccoppiamento core... | Decisione: topic partizionati...          |
|   [Modifica] [Apri Debito Tecnico da ADR]                                        |
| ADR-002 · Cache distribuita Redis                [PROPOSTA]    02/12/2026        |
|   [Modifica] [Segna Accettata/Respinta]                                          |
+----------------------------------------------------------------------------------+
```

#### D) Effort & Carico Team (`/effort`) — Con vincolo IL-043
```text
+----------------------------------------------------------------------------------+
| Effort & Carico                           [Tab: Il mio effort | Carico Team]     |
| Periodo: [Mese corrente v] [Progetto v]                     [+ Registra effort]  |
+----------------------------------------------------------------------------------+
| Banner Carico Team: "Dati fattuali di carico e presidio, non valutazione."       |
| Riepilogo per Progetto:  Progetto | Stima (h) | Consuntivo (h) | Delta %         |
| Riepilogo per Attivita:  Analisi | Design | Review | Riunioni | Controlli | Supp |
| Carico Team (ordine alfabetico): Persona | Progetti attivi | Ore periodo | Fasi  |
+----------------------------------------------------------------------------------+
```

#### E) RAID & Verbali (Tab dentro `/progetti/:id`)
```text
+----------------------------------------------------------------------------------+
| Sub-tab: [Debiti Tecnici] [Board] [RAID Log] [Verbali Riunioni]                  |
+----------------------------------------------------------------------------------+
| RAID Log · Filtri: [Tutti|Risk|Action|Issue|Dep] [Aperti v]       [+ Nuovo RAID] |
| R-001 [RISK] [ALTA]  Ritardo fornitore API     Owner: PM   Scad: 20/01  APERTO   |
| A-003 [ACT]  [MEDIA] Condividere schema XSD    Owner: Arch Scad: 10/01  IN_CORSO |
|   ↳ da Verbale: "SAL Architetturale 05/12/2026"                                  |
+----------------------------------------------------------------------------------+
```

---

## 7. Impatto su KPI, Report PDF e Import Excel

### 7.1 KPI (M3 A1–A17)
- **Nessuna modifica** a `domain/kpi.py` (`compute_dashboard`) né a `GET /api/v1/kpi/dashboard` per i KPI A1–A17: tutti i valori di riferimento sul dataset reale (IAA banca **65,91%**, uffici, bloccanti 33, aging, copertura 93,3%, trend) devono rimanere **identici** (verificato dalla suite esistente).
- **Nuovo modulo puro** `backend/domain/lifecycle_kpi.py` + endpoint dedicato `GET /api/v1/kpi/lifecycle` (protetto da `portfolio.read`):
  - Pipeline progetti per `lifecycle_phase` (conteggi e lista drill-down).
  - Scadenze imminenti/scadute: gate in attesa, debiti (tutti + split per origine), azioni RAID aperte, deroghe in scadenza.
  - Effort aggregato per periodo, progetto e attività (stima vs consuntivo).
  - Carico team fattuale (ordine alfabetico, progetti attivi per fase + ore nel periodo, **senza IAA né ranking** — IL-043).

### 7.2 Report PDF (M4)
- **Payload (`domain/report_payload.py`)**:
  - `SCHEMA_VERSION` passa da `"1"` a **`"2"`** (`GENERATOR_VERSION = "reports-2.0"`).
  - Il payload `PROJECT` aggiunge chiavi top-level opzionali (senza modificare quelle v1): `lifecycle` (fase corrente, storico transizioni, stato gate), `stakeholders`, `applications`, `deliverables` (Solution Design, ADR, integrazioni, deroghe), `raid_open`, `effort_summary` (solo aggregati progetto/attività, nessun ranking persone).
  - Tutti i valori numerici (ore, percentuali) serializzati come `Decimal`/stringhe — **nessun `float`** (`reports/canonical.py`).
- **Renderer (`reports/render/project.py`)**:
  - Legge solo da `snapshot.payload` (**0 query DB**).
  - **Retrocompatibilità obbligatoria**: se `snapshot.schema_version == "1"`, il renderer omette le nuove sezioni e renderizza identicamente a M4, garantendo che il retry/rerender su snapshot storici già presenti in produzione funzioni sempre.

### 7.3 Import Excel
- `backend/importers/controlli_parser.py` e `controlli_apply.py` restano compatibili senza modifiche al formato Excel.
- I progetti creati via import ricevono default sicuri: `triage_status="ACCETTATA"`, `lifecycle_phase="REALIZZAZIONE"` (se hanno almeno 1 sessione eseguita) o `"ANALISI"` (altrimenti), `managed_in_app=False`.
- Alla prima modifica da UI di qualsiasi nuova entità collegata al progetto (fasi, deliverable, RAID, effort, stakeholder), il dominio imposta `project.managed_in_app = True` (IL-012).

---

## 8. Rischi e Alternative Scartate

### Rischi principali e mitigazioni

| Rischio | Probabilità / Impatto | Mitigazione |
|---|---|---|
| **Regressione su KPI M3 / test reali (IAA 65,91%)** dovuta a `TechnicalDebt` multi-origine o nuove fasi | Media / Alta | Mantenere `Project.status` separato da `lifecycle_phase`; filtrare R4/R5 e KPI M3 esistenti sui debiti da controllo (`origin_kind="CONTROL"`) o verificare esplicitamente l'invarianza con i test `test_m3_kpi_real.py` e `test_m4_snapshot_real.py` a ogni blocco. |
| **Over-engineering / esplosione UX** (troppe form e campi obbligatori che rallentano gli architetti) | Alta / Media | Campi estesi quasi tutti opzionali in inserimento rapido; gate G2–G5 con modalità *warning + override motivato Lead* anziché blocchi rigidi ovunque; rollout incrementale per milestone. |
| **Violazione vincolo IL-043** (uso dei dati effort per valutazione persone) | Media / Alta | Nessuna colonna di media/punteggio/ranking nei serializer e nei componenti UI; test automatici di regressione su API e PDF (come già fatto in M4 per `by_architect`). |
| **Migrazioni non reversibili su DB di produzione (VM Azure)** | Bassa / Alta | Solo migrazioni additive (`null=True` o `default`), data migration esplicita e testata con `migrate <app> <prev>` in CI/dev. |

### Alternative scartate (con motivazione)

1. **Sostituire `Project.status` con le 7 fasi del ciclo di vita** → *Scartata*: romperebbe A1–A17, filtri URL salvati, report storici v1 e chiusura R5. La dimensione ortogonale `lifecycle_phase` è additiva e a rischio zero.
2. **Creare una tabella `IntakeRequest` separata da `Project` da "convertire" poi in `Project`** → *Scartata*: duplicherebbe anagrafica, allegati, storico e codice progetto. Meglio estendere `Project` (`lifecycle_phase=INTAKE`, `status=BOZZA`) come richiesto dal perimetro #1.
3. **Costruire una nuova tabella eventi separata per la Timeline** → *Scartata*: duplicherebbe `AdminAuditEvent` e `HistoricalRecords` creando disallineamenti. Meglio un aggregatore puro `domain/timeline.py` che legge `AdminAuditEvent` + tabelle di transizione/sessione/decisione.

---

## 9. Piano di Sviluppo a Milestone/Blocchi con Modelli AI ed Effort

### Criterio di assegnazione Modelli AI (`Neon` vs `Hydrogen`) ed Effort (`Light` / `Medium` / `High`)

- **`Neon` · `High` (solo in extremis)**: riservato esclusivamente a blocchi con refactoring di vincoli DB critici + invarianti incrociati multi-modulo (es. estensione `TechnicalDebt` multi-origine con impatto R4/R5/KPI/Import).
- **`Neon` · `Medium`**: blocchi core di architettura/dominio (macchina a stati fasi/gate R8–R11, motore KPI lifecycle + Report PDF `schema_version="2"` + retrocompatibilità snapshot v1).
- **`Hydrogen` · `Medium`**: blocchi applicativi completi ma su pattern già consolidati in CTRL Solution (CRUD `TrackedModel`, DRF ViewSet + `OptimisticLockMixin`, UI React/TanStack Query/Tailwind v1.1, test Vitest + Playwright/axe).
- **`Hydrogen` · `Light`**: task meccanici, allineamenti minori, rifiniture i18n/UI, documentazione e handover di fine milestone.

### Roadmap Evolutiva (M6 → M9)

| Milestone / Blocco | Perimetro coperto | Modello AI | Effort | Motivazione scelta Modello / Effort | Gate di verifica (obbligatorio a fine blocco) |
|---|---|---|---|---|---|
| **M6 — Intake, Ciclo di Vita, Gate & Assegnazione** | | | | | |
| **M6.B1** · Modello dati base, Intake, CI, Stakeholder & RBAC | Estensioni `Project`, `registry.ApplicationCI`, `ProjectStakeholder`, nuova app `lifecycle` (`ProjectPhaseTransition`, `StageGateEvaluation`, `ProjectAssignmentHistory`), nuove capability + fix `projects.reopen` in `permissions.ts`, migrazioni additive + data migration | **Neon** | **Medium** | Disegno schema DB, vincoli, migrazioni reversibili su DB reale e coerenza RBAC/IL-012 | `ruff`, `pytest` (inclusi test migrazione e matrice permessi `test_m5_security_baseline.py`), 0 regressioni M1–M5 |
| **M6.B2** · Dominio Fasi/Gate (R8–R12) & API | `domain/lifecycle.py` (triage R8, coerenza R9, valutazione gate G1–G6 R10, ritorno fase R11, riassegnazione R12), `VerificationSession.lifecycle_phase`, endpoint REST `/intake`, `/projects/:id/phase`, `/gates`, `/assignments`, `/stakeholders`, `/registry/applications` | **Neon** | **Medium** | Logica di dominio pura con macchina a stati, interazione con R5 e lock ottimistico | `pytest` unit/API nuovi flussi + regressione completa M3/M4 (`test_m3_kpi_real`, `test_m4_snapshot_real`) |
| **M6.B3** · UI Intake, Triage, Stepper Fasi & Anagrafica CI | Pagina `/intake` (coda + dialog triage Lead), header fasi & dialog avanzamento gate su `ProjectDetailPage`, tab CI in `/anagrafiche`, gestione stakeholder, aggiornamento `AppShell` e `CommandPalette` | **Hydrogen** | **Medium** | Pattern UI già consolidati (v1.1 design system, Radix, TanStack Query, `it.json`) | `eslint`, `tsc`, `vitest`, `vite build`, E2E Playwright (`intake-to-gate.spec.ts` + `axe-core` WCAG 2 A/AA) |
| **M6.B4** · Chiusura & Handover M6 | Aggiornamento `STATO_SVILUPPO.md`, `docs/assessment/01..03`, `HANDOVER_M6.md`, pulizia issue non bloccanti | **Hydrogen** | **Light** | Documentazione e verifica finale su codice già verde | Suite completa verde + `git status` pulito |
| **M7 — Deliverable Architetturali, Debito Esteso & RAID/Verbali** | | | | | |
| **M7.B1** · Deliverable (Solution Design, ADR, Integrazioni, Deroghe) | Modelli in `lifecycle/`, `domain/deliverables.py`, upload sicuro per Solution Design (stessa policy 10 MB/whitelist), API REST CRUD + approvazione Lead (`deliverables.approve`) | **Hydrogen** | **Medium** | Modelli `TrackedModel` standard, pattern upload/download già esistente in `Evidence` | `ruff`, `pytest` (permessi, upload/download, lock ottimistico, audit) |
| **M7.B2** · Debito Tecnico Esteso (R14) & collegamento ADR/Deroghe | Migrazione `TechnicalDebt` (`control_key` nullable, `origin_kind`, `origin_adr`, `origin_derogation`, `category`, `severity`, `remediation_plan`), adeguamento `domain/governance.py`, verifica stretta invarianza R4/R5 e KPI M3 | **Neon** | **High** *(in extremis)* | **Punto più delicato dell'intera evolutiva**: tocca un modello core (`TechnicalDebt`) referenziato da R4, R5, M3 KPI, M4 Snapshot e Importer Excel; serve massima precisione per zero regressioni | `pytest` completo (445+ test), verifica valori dataset reale invariati, test dedicati R14 + R4/R5 |
| **M7.B3** · RAID Log, Verbali Riunioni & Timeline Progetto | Modelli `RaidItem` e `MeetingMinute`, API CRUD + generazione azione RAID da verbale, `domain/timeline.py` (feed cronologico unificato da `AdminAuditEvent` + eventi dominio) + endpoint `/projects/:id/timeline` | **Hydrogen** | **Medium** | CRUD lineare + aggregatore di sola lettura con paginazione a cursore | `pytest` unit/API + test performance (query fisse / no N+1 sulla timeline) |
| **M7.B4** · UI Deliverable, Debiti Estesi, RAID/Verbali & Timeline | Nuovi tab su `ProjectDetailPage` (`Deliverable & ADR`, `RAID & Verbali`, `Timeline`), aggiornamento `/debiti` con filtri origine/severità e tab Deroghe | **Hydrogen** | **Medium** | UI multi-tab su componenti `DataTable`/`Modal`/`StatusBadge` esistenti | `eslint`, `tsc`, `vitest`, `build`, E2E Playwright (`deliverables-raid-timeline.spec.ts` + `axe-core`) |
| **M7.B5** · Chiusura & Handover M7 | Aggiornamento documentazione e `HANDOVER_M7.md` | **Hydrogen** | **Light** | Consolidamento documentale | Suite completa verde |
| **M8 — Effort del Solution & Cruscotti Lifecycle** | | | | | |
| **M8.B1** · Effort (Stime & Consuntivo) — Modelli, Dominio & API | `EffortEstimate`, `EffortEntry`, `domain/effort.py` (regola R13 + IL-043), API `/effort/entries`, `/projects/:id/effort`, `/effort/team` | **Hydrogen** | **Medium** | Dominio numerico pulito (`Decimal`), vincoli RBAC chiari (`effort.log_own` / `effort.view_team`) | `pytest` (inclusi test anti-valutazione IL-043 e confini ore/date) |
| **M8.B2** · Motore KPI Lifecycle & API `/kpi/lifecycle` | `domain/lifecycle_kpi.py` (pipeline fasi, scadenze gate/RAID/deroghe, effort per periodo/attività, carico team fattuale), endpoint `GET /api/v1/kpi/lifecycle` | **Neon** | **Medium** | Query efficienti (query fisse, no N+1), coerenza filtri/date con M3 senza toccare `domain/kpi.py` | `pytest` sintetici + regressione completa M3 (`test_m3_kpi*`) |
| **M8.B3** · UI Effort & Cruscotto Pipeline/Carico | Pagina `/effort` (consuntivo personale + tab carico team con disclaimer IL-043), tab «Pipeline & Carico» su Home `/` e vista Kanban/Pipeline in `/progetti` | **Hydrogen** | **Medium** | Grafici Recharts/tabelle accessibili e filtri sincronizzati in URL | `eslint`, `tsc`, `vitest`, `build`, E2E Playwright (`effort-lifecycle-kpi.spec.ts` + `axe-core`) |
| **M8.B4** · Chiusura & Handover M8 | Aggiornamento documentazione e `HANDOVER_M8.md` | **Hydrogen** | **Light** | Consolidamento documentale | Suite completa verde |
| **M9 — Report PDF v2 & Hardening Finale E2E** | | | | | |
| **M9.B1** · Payload Snapshot `schema_version="2"` & Renderer PDF | Estensione `domain/report_payload.py` (solo dati canonici senza float), estensione `reports/render/project.py` (0 query, nuove sezioni ciclo di vita/deliverable/RAID/effort aggregato), retrocompatibilità garantita per snapshot `"1"` | **Neon** | **Medium** | Vincoli stretti su JSON canonico, SHA-256, trigger immutabilità, layout ReportLab A4 landscape e IL-043 | `pytest` (`test_m4_*` + nuovi test v2 + test 0 query + verifica visiva PDF su dataset reale/sintetico) |
| **M9.B2** · Regressione Finale, Security Audit & Handover M9 | Verifica completa `ci/run-all.sh` (backend, frontend, E2E, `pip-audit`, `npm audit`), verifica migrazioni reversibili, `HANDOVER_M9.md` | **Hydrogen** | **Light** | Esecuzione checklist di rilascio e verifica finale | Gate finale 100% verde, 0 blocker |

---

## 10. Domande Aperte Bloccanti (con Default Proposto)

Prima di avviare **M6.B1**, confermare o modificare le seguenti scelte progettuali:

| ID | Domanda | Default proposto |
|---|---|---|
| **Q1** | **Fasi del ciclo di vita**: le 7 fasi proposte (`INTAKE → ANALISI → SOLUTION_DESIGN → REALIZZAZIONE → TEST → GO_LIVE → CHIUSURA`) rispecchiano il processo del team Solution Architecture, o volete accorpare/rinominare qualche fase (es. `REALIZZAZIONE + TEST` in `BUILD & TEST`)? | **7 fasi** come in §4.1 (allineate al prompt). |
| **Q2** | **Rigidità dei gate G2–G5**: i gate intermedi devono essere *guidati con override motivato del Lead* (R10) oppure *bloccanti rigidi* senza eccezione? (G6/R5 resta comunque sempre rigido). | **Guidati con override motivato del Lead** (R10), per evitare stalli operativi sui progetti reali. |
| **Q3** | **Unità di misura dell'Effort**: il team registra l'effort in **ore** (es. `4.0 h`) o in **giorni-uomo** (es. `0.5 gg`, con fattore 1 gg = 8h)? | **Ore (`Decimal` con step 0,25h)** a DB, con opzione di visualizzazione in giorni-uomo (`h / 8`) in UI/report. |
| **Q4** | **Chi può inserire una richiesta di Intake (`intake.submit`)**: solo Architect, Lead e Admin (ruoli già autenticati), oppure serve anche un profilo/ruolo esterno (es. PM/Demand)? | **Architect, Lead, Admin** (nessun nuovo ruolo Django in M6; eventuale portale PM valutabile dopo SSO). |
| **Q5** | **Applicazioni / CI impattati**: preferite una **anagrafica strutturata** `ApplicationCI` (gestita in `/anagrafiche`, riusabile tra progetti) o un semplice campo lista/tag libero per progetto? | **Anagrafica strutturata `ApplicationCI`** in `/anagrafiche` (permette filtri e analisi d'impatto per applicazione). |
| **Q6** | **Progetti già presenti in DB alla migrazione M6** | **APPROVATO con precisazione**: `CHIUSO → CHIUSURA`; `IN_CHIUSURA → GO_LIVE`; `ATTIVO/SOSPESO` con $\ge 1$ sessione eseguita `→ REALIZZAZIONE`; `ATTIVO` senza sessioni `→ ANALISI`; `BOZZA → INTAKE`. Ogni progetto migrato riceve una `ProjectPhaseTransition` con nota `"Migrazione iniziale"` e `gate_outcome=NA`; il Lead può correggere la fase in blocco dopo la migrazione (M6.B2/B3). |
| **Q7** | **Debiti tecnici da ADR/Deroga/Manuali in R5 (Chiusura)** | **APPROVATO con precisazione (R14.b)**: un debito aperto `ADR`/`DEROGATION`/`MANUAL` blocca `CERTIFICATO` (porta a `CHIUSO_CON_DEBITI`), documentato come modifica esplicita **R14.b** con test dedicato di invarianza sui progetti con soli debiti `origin_kind=CONTROL`. |
| **Q8** | **Posizione della Dashboard Lifecycle**: preferite un **secondo tab nella Home `/`** («Controlli KPI» | «Pipeline & Carico») oppure una **pagina separata** in sidebar? | **Secondo tab nella Home `/`** + vista Kanban/Pipeline opzionale in `/progetti`, mantenendo la sidebar snella. |

---

> **Stato Fase 1**: **APPROVATA** il 17/12/2026 con integrazioni 1–6 e precisazioni Q6–Q7. Avvio implementazione **M6.B1**.
