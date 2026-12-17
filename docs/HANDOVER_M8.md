# HANDOVER M8 · Effort del Solution (R13, IL-043) & Cruscotti Lifecycle

> **Stato milestone**: **CHIUSA** (17/12/2026) · Branch `main`
> **Blocchi completati**: `M8.B1` (`af422d9`) · `M8.B2` (`953a706`) · `M8.B3` (`cbc4a39`) · `M8.B4` (chiusura)

---

## 1. Cosa è stato consegnato

### M8.B1 — Modelli, Dominio & API Effort (`af422d9`)
- **Modelli** (`lifecycle/models.py`, migrazione `0005`): `EffortEstimate` (stima per progetto/attività) ed `EffortEntry` (consuntivo giornaliero con `CheckConstraint` DB `0 < hours <= 24`, **R13**).
- **Dominio & API**: `domain/effort.py`, `api/effort_views.py` (`CRUD /effort/entries`, `GET/PUT /projects/:id/effort`, `GET /effort/team`) con separazione stretta `effort.view_aggregate` vs `effort.view_team` (IL-043, solo Lead/Admin vedono il dettaglio per persona).

### M8.B2 — Motore KPI Lifecycle (`953a706`)
- **`domain/lifecycle_kpi.py`** + **`GET /api/v1/kpi/lifecycle`**: pipeline progetti sulle 7 fasi, scadenze debiti multi-origine + RAID + deroghe, effort aggregato per periodo/attività/progetto e `team_workload` fattuale solo per `effort.view_team`. Query fisse senza N+1 e zero `float`.

### M8.B3 — UI Effort & Cruscotto Pipeline/Carico (`cbc4a39`)
- **`/effort`** (`EffortPage.tsx`): consuntivo personale (`effort.log_own`) e tab `Carico Team` fattuale (IL-043, solo Lead/Admin).
- **`ProjectDetailPage.tsx`** (`EffortTab.tsx`): stime vs consuntivi per attività e registrazione ore.
- **`HomePage.tsx`** (`LifecyclePipelinePanel.tsx`): secondo tab `Pipeline & Carico` accanto a `Controlli KPI` (M3 invariato).

---

## 2. Verifiche eseguite

- **Backend**: `ruff check .` pulito; `pytest` verde **53/53** (`test_m8_b1_effort.py`, `test_m8_b2_lifecycle_kpi.py`, `test_m3_kpi.py`, `test_m3_kpi_real.py`) + `test_m5_security_baseline.py`.
- **Frontend**: `npm run lint` (`eslint` + `prettier`), `npx tsc -b --noEmit`, `vitest` (**65/65**), `vite build` tutti verdi; scenario E2E `effort-lifecycle-kpi.spec.ts` scritto e formattato.

---

## 3. Prossimo passo

- **M9.B1 — Report PDF v2 (`schema_version="2"`)** (*Neon · Medium*): estensione `domain/report_payload.py` (solo dati canonici senza `float`: ciclo di vita/fasi, stakeholder/CI, deliverable/ADR/deroghe, RAID aperti, effort aggregato) e `reports/render/project.py` (0 query, retrocompatibile con snapshot `"1"`).
