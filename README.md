# CTRL Solution

Portale dei **Controlli di Aderenza Architetturale** (Controlli Solution, PIA 02.08) — Banca
Mediolanum, team Solution Architecture (IT Architecture).

Sostituisce il foglio Excel `ControlliSolution_2026.xlsx` e il report Power BI con un portale
che governa progetti sotto controllo, catalogo dei controlli versionato, sessioni di verifica,
debiti tecnici, escalation Board e chiusura progetti.

- **Stack**: Django 5.2 + DRF (backend), React + TypeScript + Vite (frontend). Stesso stack di
  `supplier-ledger` (SupplyHub).
- **Stato** (v2.2.0): **M0-M9 CHIUSE; M10-M11 fatte; M12 sviluppo completato, regressione
  completa su PostgreSQL ancora da eseguire.** Ambiente di laboratorio: M10-M12 non sono in
  produzione. M10 (Redmine Bridge, impostazioni personali, Richieste SA, quadratura debiti), M11
  (Distinta:Next, import Excel v2, purge Admin), M12 (remediation da assessment funzionale: gate
  legati ai deliverable, chiusura bypass di processo, Redmine master per i debiti): vedi
  [`docs/HANDOVER_M10_M11.md`](docs/HANDOVER_M10_M11.md) e [`docs/HANDOVER_M12.md`](docs/HANDOVER_M12.md).
  M6-M9 (intake e ciclo di vita, deliverable/RAID, effort, report PDF v2): `docs/HANDOVER_M6.md`…
  `HANDOVER_M9.md`. Base **M0-M5 CHIUSE — release-ready.** M1 (scaffolding, ruoli/capability,
  anagrafiche, catalogo 2026.1, importer Excel idempotente, audit), M2 (censimento, sessioni,
  matrice, evidenze; debiti e Board R4, chiusura R5, editor catalogo R6, import da UI, export
  Excel), M3 (dashboard KPI: IAA, trend as-of, readiness, copertura, aging, heatmap), M4 (report
  PDF: snapshot immutabili, renderer ReportLab da portafoglio e scheda progetto, API
  `/api/v1/reports`, pagina Report, E2E), M5 (hardening, deploy Docker/Portainer verificato
  realmente su Azure, amministrazione operativa, pagina Database & Backup, CI vendor-neutral,
  observability, performance, gate di rilascio finale). Dettaglio in
  [`docs/HANDOVER_M5.md`](docs/HANDOVER_M5.md).

## Avvio rapido (sviluppo, Windows senza Docker)

```powershell
# 1) PostgreSQL portatile dedicato (porta 5434, dati in C:\dev\pgdata-solution)
C:\dev\pg-download\extract17\pgsql\bin\pg_ctl.exe -D C:\dev\pgdata-solution `
  -l C:\dev\pgdata-solution\server.log -o "-p 5434" start

# 2) Backend
cd backend
..\.venv\Scripts\python manage.py migrate
..\.venv\Scripts\python manage.py seed_demo_users          # utenti demo (solo DEBUG)
..\.venv\Scripts\python manage.py import_controlli_xlsx [--dry-run] [--as-of AAAA-MM-DD]
..\.venv\Scripts\python manage.py runserver                # API su :8000

# 3) Frontend
cd ..\frontend
npm install
npm run dev                                                # interfaccia su :8081
```

Test e controlli di qualità:

```powershell
cd backend;  ..\.venv\Scripts\python -m pytest    # gate completo (445 test, ~8 min)
cd frontend; npm run lint; npm test; npm run build
cd frontend; npm run e2e                          # E2E Playwright (vedi sotto, 20 scenari)
```

L'E2E (`frontend/e2e/`) avvia da solo backend (:8100) e frontend (:8181) su un database dedicato
`archgate_e2e` (creato e azzerato da `manage.py e2e_reset`, mai il DB di sviluppo). Richiede solo
PostgreSQL attivo; su Windows usa Microsoft Edge (`E2E_BROWSER_CHANNEL=""` per il Chromium di
Playwright). `E2E_SCREENSHOTS=1` salva le schermate in `docs/evidence/m2a/` e `m2b/`.

Le variabili d'ambiente sono descritte in `.env.example` (copiare in `.env`, non versionato).

## Deploy di produzione (Docker/Portainer)

Target M5: **Azure Ubuntu VM + Docker + Portainer + Nginx Proxy Manager esterno** (nessun
systemd/nginx a livello host). Stack a 4 container (`ctrl-db`, `ctrl-backend`, `ctrl-frontend`,
`ctrl-nginx`), nessuna porta pubblicata sull'host salvo `ctrl-nginx` sulla rete Docker esterna
`proxy`. Procedura completa, variabili d'ambiente, backup/restore cifrati e collegamento a Nginx
Proxy Manager in [`deploy/README.md`](deploy/README.md).

```sh
docker compose build
docker compose up -d
docker compose ps        # attendere "healthy" sui 4 servizi
```

**Stato (M5 chiusa)**: build/avvio/isolamento di rete/persistenza/disaster restore/upgrade
**verificati realmente** su una VM Azure Ubuntu con Docker/Portainer/Nginx Proxy Manager
(`docs/ISSUE_LOG.md` IL-053, `deploy/README.md` §13); esposizione HTTPS pubblica raggiunta
(IL-056). Pagina Amministrazione → Database & Backup per stato, backup applicativo manuale,
verifica integrità e piano di ripristino (mai un restore da browser): dettaglio operativo in
[`docs/HANDOVER_M5.md`](docs/HANDOVER_M5.md).

## Documentazione

- [`docs/00_DISCOVERY.md`](docs/00_DISCOVERY.md) — analisi, proposta, ruoli, modello dati, KPI,
  import Excel e piano a milestone (M0–M5).
- [`docs/HANDOVER_M12.md`](docs/HANDOVER_M12.md) — M12: remediation, decisioni D1-D6, checklist di
  regressione su PostgreSQL. [`docs/HANDOVER_M10_M11.md`](docs/HANDOVER_M10_M11.md) — Redmine
  Bridge, Distinta:Next, Excel v2, purge. [`docs/PIANO_AZIONE_M12.md`](docs/PIANO_AZIONE_M12.md).
- [`docs/HANDOVER_M5.md`](docs/HANDOVER_M5.md) — M5: riferimento operativo (architettura, deploy
  Portainer/NPM, backup/restore, accessi, test, manutenzione).
- [`docs/M5_ASSESSMENT.md`](docs/M5_ASSESSMENT.md) — M5: assessment hardening/deploy, decisioni e
  risultati dettagliati di ogni blocco. [`deploy/README.md`](deploy/README.md) — procedura
  operativa Docker/Portainer.
- [`docs/HANDOVER_M3.md`](docs/HANDOVER_M3.md) / [`docs/M3_KPI.md`](docs/M3_KPI.md) - dashboard KPI: specifica, API, valori di riferimento.
- [`docs/HANDOVER_M2.md`](docs/HANDOVER_M2.md) - M2b: R4/R5/R6, import da UI, export (e prossimi passi).
- [`docs/HANDOVER_M2a.md`](docs/HANDOVER_M2a.md) - censimento, sessioni, matrice, evidenze (M2a).
- [`docs/HANDOVER_M1.md`](docs/HANDOVER_M1.md) — passaggio di consegne di M1 e prossimi passi.
- [`docs/ISSUE_LOG.md`](docs/ISSUE_LOG.md) — voci non bloccanti da riprendere.

## Brand

Gli asset di brand stanno in `assets/images/` (sorgenti SVG) e sono serviti dal frontend in
`frontend/public/brand/`: `logo-light` (sfondo chiaro e PDF), `logo-dark` (tema scuro),
`icon`/`icon-dark` (tasto CTRL), `favicon.svg`. Colori: navy `#0B1A3F`, cyan `#19E6F0`,
navy chiaro `#1E3A7A`. I PNG del favicon (16/32/180/192/512) e `apple-touch-icon.png` sono
generati dal `favicon.svg`.