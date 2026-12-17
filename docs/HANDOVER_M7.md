# HANDOVER M7 · Deliverable Architetturali, Debito Esteso (R14/R14.b), RAID/Verbali & Timeline

> **Stato milestone**: **CHIUSA** (17/12/2026) · Branch `main`
> **Blocchi completati**: `M7.B1` (`98d461d`) · `M7.B2` (`ee8fbf4`) · `M7.B3` (`2a9e125`) · `M7.B4` (`2b021a7`) · `M7.B5` (chiusura)

---

## 1. Cosa è stato consegnato

### M7.B1 — Deliverable Architetturali (`98d461d`)
- **Modelli** (`lifecycle/models.py`, migrazione `0003`): `SolutionDesign` (versionato, upload/download sicuro, approvazione Lead), `ArchitecturalDecision` (ADR con auto-numerazione `ADR-001`), `ProjectIntegration`, `StandardDerogation`.
- **Dominio & API**: `domain/deliverables.py`, `api/deliverable_views.py` (`designs`, `adrs`, `integrations`, `derogations`, `designs/:id/approve`, `designs/:id/download` con `nosniff`/`no-store`, `derogations/:id/decide`).

### M7.B2 — Debito Tecnico Esteso R14/R14.b & Invarianza M3/v1 (`ee8fbf4`)
- **Modello** (`assessments/models.py`, migrazione `0004`): `TechnicalDebt` esteso con `origin_kind` (`CONTROL|ADR|DEROGATION|MANUAL`), `control_key` nullable, `origin_adr`, `origin_derogation`, `category`, `severity`, `remediation_plan` e 3 `CheckConstraint` DB (**R14**).
- **Invarianza M3/v1 (Correzione #1)**: `domain/kpi.py` e i payload snapshot v1 filtrano rigorosamente su `origin_kind=CONTROL`; i valori reali (IAA banca **65,91%**, `debts_board`, A13) restano identici al bit.
- **Chiusura R5 (Q7 / R14.b)**: in `domain/closure.py`, i debiti aperti `ADR`/`DEROGATION`/`MANUAL` bloccano `CERTIFICATO` portando a `CHIUSO_CON_DEBITI`; i progetti con soli debiti `CONTROL` mantengono lo stesso esito di chiusura.

### M7.B3 — RAID Log, Verbali & Timeline Progetto (`2a9e125`)
- **Modelli** (`lifecycle/models.py`, migrazione `0004`): `MeetingMinute` e `RaidItem` (auto-numerazione `R-001`/`A-001`/`I-001`/`D-001`, generazione azione RAID collegata al verbale).
- **Timeline** (`domain/timeline.py`, `api/raid_views.py`): feed cronologico unificato con **whitelist esplicita** `TIMELINE_ACTION_WHITELIST` (Correzione #3: nessun evento admin/auth/backup/import visibile a utenti `portfolio.read`).

### M7.B4 — UI Deliverable, RAID/Verbali, Timeline & `/debiti` (`2b021a7`)
- **`ProjectDetailPage.tsx`**: aggiunti i tab `Deliverable & ADR` (`DeliverablesTab.tsx` con apertura debito da ADR/Deroga), `RAID & Verbali` (`RaidAndMinutesTab.tsx` con creazione azione da verbale) e `Timeline` (`TimelineTab.tsx`).
- **`/debiti`** (`GovernancePanels.tsx`): aggiunti filtro e badge origine (`CONTROL|ADR|DEROGATION|MANUAL`).

---

## 2. Verifiche eseguite

- **Backend**: `ruff check .` pulito; `pytest` verde su `test_m7_b1_deliverables.py`, `test_m7_b2_extended_debts.py`, `test_m7_b3_raid_timeline.py`, `test_m2b_r4.py`, `test_m2b_r5.py`, `test_m2b_export.py`, `test_m3_kpi.py`, `test_m3_kpi_real.py`, `test_m4_snapshot_real.py`.
- **Frontend**: `npm run lint` (`eslint` + `prettier`), `npx tsc -b --noEmit`, `vitest` (**63/63**), `vite build` tutti verdi; scenario E2E `deliverables-raid-timeline.spec.ts` scritto e formattato.

---

## 3. Prossimo passo

- **M8.B1 — Effort (Stime & Consuntivo): Modelli, Dominio & API** (*Hydrogen · Medium*): `EffortEstimate`, `EffortEntry`, `domain/effort.py` (regola R13 + vincolo IL-043) e API `/effort/entries`, `/projects/:id/effort`, `/effort/team` (con separazione `effort.view_aggregate` vs `effort.view_team`).
