# HANDOVER M6 · Intake, Ciclo di Vita, Gate (R8–R12), Assegnazioni & CI

> **Stato milestone**: **CHIUSA** (17/12/2026) · Branch `main`
> **Blocchi completati**: `M6.B1` (`d7773d6`) · `M6.B2` (`3d034d2`) · `M6.B3` (`268f89a`) · `M6.B4` (chiusura)

---

## 1. Cosa è stato consegnato

### M6.B1 — Modelli, Migrazione Q6 & RBAC (`d7773d6`)
- **Modelli**:
  - `registry.ApplicationCI`: anagrafica applicazioni/CI (`code`, `name`, `domain_area`, `criticality`, `active`).
  - `projects.Project`: aggiunta dimensione ortogonale `lifecycle_phase` (`INTAKE` → `CHIUSURA`, `Project.status` invariato), campi intake (`intake_requester`, `intake_requested_at`, `intake_reason`, `intake_priority`, `triage_status`, `triage_notes`, `sponsor`, `applications` M2M).
  - `projects.ProjectStakeholder`: stakeholder di progetto con ruolo dedicato (`SPONSOR|PM|EA|TA|SECURITY|BUSINESS|FORNITORE|ALTRO`).
  - `assessments.VerificationSession.lifecycle_phase`: valorizzata automaticamente alla creazione con la fase corrente del progetto (modificabile).
  - Nuova app `lifecycle`: `ProjectPhaseTransition`, `StageGateEvaluation` (G1–G6), `ProjectAssignmentHistory`.
- **Migrazione dati Q6** (`lifecycle.0002_initial_project_phases`): mapping reversibile dei progetti esistenti + `ProjectPhaseTransition` con `notes="Migrazione iniziale"` e `gate_outcome=NA`.
- **RBAC**: aggiunte le 10 nuove capability M6+ (30 totali, 6 riservate intatte, separazione `effort.view_aggregate` / `effort.view_team` per IL-043) e allineato 1:1 `frontend/src/lib/permissions.ts` (incluso `projects.reopen`).

### M6.B2 — Dominio Fasi/Gate (R8–R12) & API (`3d034d2`)
- **`backend/domain/lifecycle.py`**:
  - **R8**: `submit_intake` & `triage_intake` (G1: accettazione con `owner` + `first_verification_date >= oggi`, creazione `VerificationSession` `PIANIFICATA`, `Project.status = ATTIVO`).
  - **R9**: coerenza stato↔fase (`SOSPESO`/`CHIUSO` congelano le transizioni; chiusura R5 aggiorna `lifecycle_phase = CHIUSURA` e gate G6).
  - **R10**: `evaluate_gate` & `advance_phase` (G2–G5 guidati con override Lead motivato ≥ 5 char; G6 non aggirabile).
  - **R11**: `revert_phase` (motivo ≥ 5 char; progetto attivo non torna in `INTAKE`).
  - **R12**: `reassign_project` (motivo ≥ 5 char su progetti non `BOZZA`, `ProjectAssignmentHistory` + audit).
  - **Q6**: `bulk_correct_phases` (correzione massiva fasi post-migrazione per Lead/Admin).
- **API REST** (`/api/v1/`): `intake`, `intake/:id/triage`, `projects/:id/lifecycle`, `projects/:id/phase/advance|revert`, `projects/:id/gates/:code`, `projects/:id/assignments`, `projects/:id/stakeholders`, `stakeholders/:id`, `lifecycle/phases/bulk-correct`, `registry/applications`.

### M6.B3 — UI & Test (`268f89a`)
- **`/intake`** (`IntakePage.tsx`): coda filtrabile, modale nuova richiesta intake e dialog triage G1.
- **`/progetti/:id`** (`LifecyclePanel.tsx`, `ProjectDetailPage.tsx`, `OverviewTab.tsx`): barra stepper 7 fasi, dialoghi avanzamento/override gate e ritorno fase, gestione stakeholder e CI impattati.
- **`/anagrafiche`** (`RegistryPage.tsx`): tab `Applicazioni / CI` con CRUD completo e protezione delete.
- **Navigazione**: voce `Intake & Triage` in `AppShell.tsx` e `CommandPalette.tsx` (`Ctrl+K`).

---

## 2. Verifiche eseguite

- **Backend**: `ruff check .` pulito; `pytest` **141/141** su `test_m6_b1_models_rbac.py`, `test_m6_b2_lifecycle_api.py`, `test_auth_roles.py`, `test_m2b_r5.py`, `test_m3_kpi.py`, `test_m3_kpi_real.py` (valori reali/IAA 65,91% invariati), `test_m5_security_baseline.py`.
- **Frontend**: `npm run lint` (`eslint` + `prettier`), `npx tsc -b --noEmit`, `vitest` (**62/62**), `vite build` tutti verdi.
- **E2E**: scenario `frontend/e2e/intake-to-gate.spec.ts` scritto e formattato (da eseguire nella suite E2E completa).

---

## 3. Prossimo passo

- **M7.B1 — Deliverable Architetturali (Solution Design, ADR, Integrazioni, Deroghe)** (*Hydrogen · Medium*): modelli in `lifecycle/`, `domain/deliverables.py`, upload sicuro Solution Design e API REST CRUD + approvazione Lead (`deliverables.approve`).
