# 01 · Dominio, Modello Dati e Regole

## 1. App Django e responsabilità

| App | Responsabilità | Modelli principali |
|---|---|---|
| `core` | Infrastruttura trasversale: base tracciata, RBAC, audit, parametri KPI | `TrackedModel` (abstract), `RoleCapabilityOverride`, `AdminAuditEvent`, `KpiSettings` (singleton) |
| `registry` | Anagrafiche condivise (fornitori, uffici change, persone, applicazioni/CI) | `Supplier`, `ChangeOffice`, `Person`, `ApplicationCI` |
| `catalog` | Catalogo controlli versionato e immutabile se pubblicato (R6) | `CatalogVersion`, `ControlKey`, `ControlDefinition` |
| `projects` | Progetti sotto controllo, intake, fase ortogonale, link esterni, stakeholder, applicabilità controlli | `Project`, `ProjectLink`, `ProjectControl`, `ProjectStakeholder` |
| `assessments` | Sessioni di verifica (con `lifecycle_phase`), esiti, evidenze, debiti tecnici, Board, chiusura | `VerificationSession`, `ControlAssessment`, `Evidence`, `TechnicalDebt`, `BoardDecision`, `ProjectClosure` |
| `lifecycle` | (M6+/M8) Ciclo di vita E2E: fasi, gate, assegnazioni, deliverable, RAID/verbali, effort | `ProjectPhaseTransition`, `StageGateEvaluation`, `ProjectAssignmentHistory`, `SolutionDesign`, `ArchitecturalDecision`, `ProjectIntegration`, `StandardDerogation`, `RaidItem`, `MeetingMinute`, `EffortEstimate`, `EffortEntry` |
| `imports` | Tracciamento batch import Excel, rollback snapshot e anomalie `IMP-xx` | `ImportBatch`, `ImportAnomaly` |
| `reports` | Snapshot JSON immutabili (trigger PG + SHA-256) e artefatti PDF | `ReportSnapshot`, `ReportFile` |

> Tutte le entità mutabili ereditano da `TrackedModel`: PK UUID, `created_at/updated_at`, `created_by/updated_by` (popolati da `core.current_user` middleware), `version` (lock ottimistico), più `HistoricalRecords()` (`django-simple-history`).
> `ReportSnapshot` e `ReportFile` ereditano invece da `ImmutableModel` (append-only, **nessuna FK verso User** per preservare l'immutabilità).

## 2. Diagramma Entità-Relazione (semplificato)

```mermaid
erDiagram
    Supplier ||--o{ ChangeOffice : "fornisce"
    ChangeOffice ||--o{ Project : "ufficio"
    Person ||--o{ Project : "pm"
    CatalogVersion ||--|{ ControlDefinition : "contiene"
    ControlKey ||--|{ ControlDefinition : "identita"
    CatalogVersion ||--o{ Project : "versione"
    Project ||--|{ ProjectControl : "applicabilita"
    ControlDefinition ||--o{ ProjectControl : "definisce"
    Project ||--o{ ProjectLink : "link"
    Project ||--o{ VerificationSession : "sessioni"
    VerificationSession ||--|{ ControlAssessment : "esiti"
    ProjectControl ||--o{ ControlAssessment : "valutato_in"
    ControlAssessment ||--o{ Evidence : "evidenze"
    Project ||--o{ TechnicalDebt : "debiti"
    Project ||--o{ BoardDecision : "board"
    Project ||--o| ProjectClosure : "chiusura"
    Project ||--o{ ReportSnapshot : "scheda (PROTECT)"
    ReportSnapshot ||--o{ ReportFile : "artefatti PDF (PROTECT)"
    ImportBatch ||--o{ ImportAnomaly : "anomalie"
```

## 3. Regole di dominio e invarianti (non violare)

### Regole operative R1–R7
- **R1 (Sessioni future)**: una `VerificationSession` con data futura non può essere marcata `ESEGUITA` (vincolo in `clean()`/`save()` + dominio). Tutti i KPI e i report considerano solo sessioni `ESEGUITA` con `executed_date <= as_of`. Le sessioni `PIANIFICATA` sono bozze e hanno KPI `null`.
- **R2 (Copia-avanti)**: una nuova sessione può copiare gli esiti dall'ultima sessione eseguita; `changed_vs_previous` traccia le variazioni.
- **R3 (Debiti e rientro)**: `TechnicalDebt` ha `status` (`APERTO` / `CHIUSO`), `external_id` univoco per progetto (se valorizzato), `due_date`, `closed_at`.
- **R4 (Governance su Non conforme)**: scatta **solo su `NON_CONFORME`** (non su `DA_REVISIONARE`, IL-028/IL-036). I controlli `BLOCCANTE` non conformi richiedono escalation Board; i `NON_BLOCCANTE` non conformi richiedono debito tecnico / data rientro.
- **R5 (Chiusura progetto)**: `ProjectClosure` (`RICHIESTA` → `APPROVATA`/`RESPINTA`, esito `CERTIFICATO` / `CHIUSO_CON_DEBITI` / `CHIUSO_CON_DEROGA`). R5 è più severa di R4: anche `DA_REVISIONARE` blocca la chiusura.
- **R6 (Catalogo immutabile)**: una `CatalogVersion` `PUBLISHED` o `RETIRED` non permette modifiche/cancellazioni alle sue `ControlDefinition` (`ValidationError` in `save()`/`delete()`). Le evoluzioni creano una nuova bozza.
- **R7 (Non applicabile motivato)**: `ProjectControl(applicable=False)` ha CheckConstraint DB `projects_na_requires_reason`; `ControlAssessment(outcome=NON_APPLICABILE)` richiede `note` non vuota.
- **R14 / R14.b (Debito tecnico multi-origine, M7.B2)**: `TechnicalDebt` supporta `origin_kind` (`CONTROL|ADR|DEROGATION|MANUAL`), `control_key` nullable con CheckConstraint DB per origine, `category`, `severity`, `remediation_plan`. R4, KPI M3 (`debts_board`, A13) e snapshot v1 considerano **solo** `origin_kind=CONTROL`; in chiusura R5 (**R14.b**), un debito aperto `ADR`/`DEROGATION`/`MANUAL` blocca `CERTIFICATO` portando a `CHIUSO_CON_DEBITI`, lasciando invariati i progetti con soli debiti da controllo.

### Semantica KPI consolidata (M3 A1–A17, `docs/M3_KPI.md`)
- **Perimetro default**: `ATTIVO`, `IN_CHIUSURA`, `SOSPESO` (esclusi `BOZZA`, `CHIUSO` e `archived=True` dal portafoglio corrente).
- **IAA**: `Conformi / (esiti - N.A.)`. `IAA ponderato` usa i pesi di `KpiSettings` (default: BLOCCANTE=2, NON_BLOCCANTE=1). `IAA banca` = media semplice degli IAA di progetto (pooled mostrato a parte).
- **BLOCCANTI aperti (A2)**: `BLOCCANTE` con esito `NON_CONFORME` o `DA_REVISIONARE` (split NC/DR sempre separato).
- **Readiness go-live (A3)**:
  - `ROSSO`: bloccanti aperti **e** `golive_planned_date <= as_of + readiness_days`.
  - `ARANCIONE`: bloccanti aperti con go-live oltre soglia **o go-live mancante** (go-live mancante non genera mai ROSSO); oppure non bloccanti aperti (NC+DR, IL-036) senza debito/rientro; oppure prossima verifica assente/scaduta; oppure nessuna sessione eseguita.
  - `VERDE`: altrimenti.
- **Aging NC (A4)**: calcolato **solo da `NON_CONFORME`** fino alla prima sessione successiva Conforme/N.A. (i `DA_REVISIONARE` non aprono né chiudono episodi).
- **Controlli critici (A5)**: `(NC + DR) / progetti con controllo applicabile`.
- **Periodo (A8)**: `to = as_of` per tutti gli indicatori di stato; `from` vale solo per trend, effort e flussi debiti.

### Immutabilità e protezioni DB critiche
- **Trigger PostgreSQL** `reports_reportsnapshot_immutable` (`reports.0002`): blocca `UPDATE` e `DELETE` su `reports_reportsnapshot` (SQLSTATE `23000`).
- **`ReportSnapshot.project` è `PROTECT`**: un progetto con almeno un report generato non può essere eliminato fisicamente (`hard_delete_project`), ma solo archiviato (`Project.archived = True`, reversibile).
- **Import bootstrap (`IL-012`)**: dal primo salvataggio da UI `Project.managed_in_app = True`; i re-import Excel successivi non sovrascrivono più quel progetto.
- **Concorrenza ottimistica**: le API `PATCH`/`DELETE` sui `TrackedModel` usano `OptimisticLockMixin` (`expected_version` nel body o header `If-Match`; 428 se mancante, 409 se conflitto).

## 4. Ruoli e Capability (RBAC)

Fonte unica: `backend/core/capabilities.py` (default + override persistenti in `RoleCapabilityOverride`, mai in cache).

| Ruolo | Capability di default | Note |
|---|---|---|
| `solution_architect` | `portfolio.read`, `projects.create`, `projects.edit_own`, `sessions.execute_own`, `debts.manage`, `board.record`, `closure.request`, `reports.generate`, `exports.run`, `intake.submit`, `lifecycle.advance`, `effort.log_own`, `effort.view_aggregate`, `deliverables.manage`, `raid.manage` | Può richiedere escalation Board (`board.record`), non deciderla |
| `lead_solution` | Tutte quelle dell'Architect + `projects.edit_any`, `board.decide`, `closure.approve`, `catalog.manage`, `registry.manage`, `intake.triage`, `gates.override`, `effort.view_team`, `deliverables.approve` | Decide sul Board (`IL-030`), approva chiusure/deliverable, esegue triage e vede carico team |
| `monitoraggio` | `portfolio.read`, `reports.generate`, `exports.run`, `effort.view_aggregate` | Sola lettura operativa + report/export + aggregati effort (mai dettaglio per persona, IL-043) |
| `admin` | Tutte le 30 capability | Include le 6 capability **riservate** non assegnabili via override: `imports.run`, `users.manage`, `privileges.manage`, `projects.delete`, `backups.manage`, `projects.reopen` |

> **Regola di sicurezza**: nessun ruolo applicativo implica `is_staff` o `is_superuser` Django. Un utente con `is_active=False` viene bloccato immediatamente anche con sessione browser già aperta (`IsAuthenticatedRole`).
