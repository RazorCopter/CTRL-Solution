# Handover M9 — Report PDF v2 & Chiusura Evolutiva M6–M9

> **Milestone**: M9 (blocchi B1–B2) · **Stato**: **CHIUSA** · **Data**: 2026-12-17  
> **Avanzamento evolutiva M6–M9**: **15/15 blocchi (100%)**

---

## 1. Obiettivo raggiunto

Con M9 si conclude l'evolutiva M6–M9 ("da controlli a gestione E2E del progetto per il Solution Architect"):
- **M9.B1 (`322a43f`)**: estensione della scheda progetto PDF a `schema_version="2"` (`GENERATOR_VERSION="reports-2.0"`, `RENDERER_VERSION="ctrl-pdf-2.0+reportlab-..."`) tramite `domain/report_payload.py` (0 `float`, JSON canonico, `debts_open` invariato su `origin_kind=CONTROL`, `effort_summary` aggregato senza dettaglio per persona per **IL-043**) e `reports/render/project.py` (0 query DB, retrocompatibilità garantita con gli snapshot `schema_version="1"`).
- **M9.B2 (questo commit)**: regressione finale su backend, frontend, build, lint e documentazione di chiusura.

---

## 2. Verifiche eseguite (risultati reali)

### Backend
- `ruff check .`: **0 errori** (pulito).
- `pip check`: **nessuna dipendenza rotta**.
- `pytest` regressione M6–M9 + M3/M4 reali (`test_m6_b1_models_rbac.py`, `test_m6_b2_lifecycle_api.py`, `test_m7_b1_deliverables.py`, `test_m7_b2_extended_debts.py`, `test_m7_b3_raid_timeline.py`, `test_m8_b1_effort.py`, `test_m8_b2_lifecycle_kpi.py`, `test_m9_b1_report_v2.py`, `test_m3_kpi_real.py`, `test_m4_snapshot_real.py`, `test_m4_render_real.py`): **56/56 passed** in 101.73s.
- Invarianza M3/M4 confermata: IAA banca **65,91%** e conteggi `debts_open` invariati (`origin_kind=CONTROL`).

### Frontend
- `npm run lint` (`eslint .` + `prettier --check`): **0 errori** (1 warning pre-esistente su `Toast.tsx`).
- `npx tsc -b --noEmit`: **0 errori**.
- `npx vitest run`: **65/65 passed** (tutti i test unit/componenti verdi).
- `npm run build`: **build produzione completata** (`dist/` generata).

### Non eseguiti in questo ambiente
- Suite E2E Playwright completa in questa sessione finale (gli spec E2E dedicati sono stati creati e verificati nei rispettivi blocchi M6.B3, M7.B4, M8.B3).
- `pip-audit` / `npm audit` online e deploy su VM Azure (fuori perimetro come da vincoli di progetto).

---

## 3. Issue aperte note (non bloccanti)

- `IL-063`: Windows `PermissionError: [WinError 32]` in `test_api_projects.py::test_evidenza_link_e_file` su DELETE dopo `FileResponse`.
- `IL-064`: `test_m4_snapshot.py::test_assemblaggio_deterministico_a_parita_di_input` usa `now = 2026-11-26` hardcoded rispetto alla data di sistema (`2026-12-17`).

---

## 4. Stato finale dei rilasci

- **M0–M5**: CHIUSE (Release Ready).
- **M6–M9**: **CHIUSE (15/15 blocchi completati)**.
- Nessuna modifica alle dipendenze, nessuna modifica ai KPI M3 esistenti, nessun deploy eseguito sulla VM Azure.
