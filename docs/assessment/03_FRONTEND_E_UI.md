# 03 · Frontend, Rotte e Architettura UI

## 1. Stack e infrastruttura (`frontend/src/`)

- **Routing**: React Router v6 (`src/App.tsx`), tutte le pagine autenticate vivono dentro `AppShell` (sidebar collassabile, header, switcher tema chiaro/scuro, `CommandPalette` su `Ctrl/Cmd+K`, `SessionExpiredDialog`).
- **API Client** (`src/lib/api.ts`): fetch wrapper su `API_BASE` (`/api/v1`), gestione automatica cookie CSRF (`ag_csrftoken`), parsing errori RFC 7807 in `ApiError`, evento globale su `401` per sessione scaduta.
- **Data Fetching**: TanStack Query (`useQuery`, `useInfiniteQuery`, `useMutation`) con invalidazione per query key per feature.
- **Permessi UI** (`src/lib/permissions.ts`): helper `hasCapability(session, CAPABILITIES.*)` allineati 1:1 con `backend/core/capabilities.py` (`canAdminister`, `canCreateProjects`, `canGenerateReports`, `canRunImports`, `canDecideBoard`, ecc.).
- **i18n**: `src/i18n/it.json` (interfaccia integralmente in italiano).
- **Design System v1.1** (`src/styles/index.css` + `src/components/`): token CSS semantici (palette light/dark, toni `ok`/`warn`/`danger`/`muted`), componenti riutilizzabili (`Controls`, `DataTable`, `Modal`, `ConfirmActionDialog`, `DownloadLink`, `PageHeader`, `KpiCard`, `StatusBadge`, `UiState`, `SearchSelect`, `Stepper`).

## 2. Mappa Rotte → Feature

| Rotta | Guardia UI | Componente principale | Funzionalità coperte |
|---|---|---|---|
| `/login` (stato anonimo) | — | `features/auth/LoginPage.tsx` | Login session-based con logo istituzionale |
| `/` | Auth | `features/dashboard/HomePage.tsx` | Cruscotto KPI M3 (tab `Controlli KPI`: filtri URL, 6 tile, trend, ranking, heatmap, aging/effort/debiti-Board, PDF) + tab `Pipeline & Carico` (`LifecyclePipelinePanel` su `/kpi/lifecycle`) |
| `/intake` | Auth (`intake.submit` / `intake.triage`) | `features/intake/IntakePage.tsx` | (M6) Coda richieste di ingaggio, creazione intake e triage G1 (Lead) con assegnazione owner e prima sessione pianificata |
| `/progetti` | Auth | `features/projects/ProjectsPage.tsx` | Elenco progetti, filtri stato/ufficio/archiviati, export Excel portafoglio, link nuovo progetto |
| `/progetti/nuovo` | `canCreateProjects` | `features/projects/wizard/ProjectWizardPage.tsx` | Wizard censimento multi-step (anagrafica, team, applicabilità controlli R7, prima sessione) |
| `/progetti/:projectId` | Auth | `features/projects/ProjectDetailPage.tsx` | Scheda progetto con stepper fasi (`ProjectLifecycleBar`), dialoghi gate/ritorno, form bonifica (`ProjectRemediationCard`), tab: `OverviewTab` (stakeholder e CI), `SessionsTab`, `MatrixTab`, `DeliverablesTab` (Solution Design, ADR, Integrazioni, Deroghe), `RaidAndMinutesTab` (RAID & Verbali), `ProjectGovernanceTab`, `EffortTab`, `TimelineTab`, `ClosureTab` (R5), export Excel, `ProjectReportButton`, `ProjectAdminActions` |
| `/progetti/:projectId/modifica` | `can_edit` | `features/projects/EditProjectPage.tsx` | Modifica anagrafica/link progetto con lock ottimistico |
| `/progetti/:projectId/sessioni/:sessionId` | Auth | `features/projects/SessionPage.tsx` | Esecuzione/modifica sessione: `AssessmentRow`, `RowGovernance` (debiti/Board inline, regole R4), upload/download evidenze, salva bozza, esegui/annulla |
| `/debiti` | Auth | `features/governance/GovernancePage.tsx` | Scadenzario debiti tecnici (multi-origine), filtro origine (`CONTROL`/`ADR`/`DEROGATION`/`MANUAL`) + badge origine, e pannello decisioni Board |
| `/effort` | Auth | `features/effort/EffortPage.tsx` | (M8) Consuntivo effort personale (`effort.log_own`) e tab `Carico Team` fattuale (`effort.view_team`, solo Lead/Admin, IL-043) |
| `/report` | `canGenerateReports` | `features/reports/ReportsPage.tsx` | Storico report PDF (paginato a cursore), filtri, `DownloadLink`, `ReportDetailsDialog` (hash SHA-256, integrità, storico rendering), `Renderizza di nuovo` / `Riprova rendering` |
| `/catalogo` | Auth | `features/catalog/CatalogPage.tsx` | Visualizzazione versioni catalogo; per Lead/Admin: crea bozza, modifica definizioni, `DiffPanel`, pubblica/ritira (R6) |
| `/anagrafiche` | Auth | `features/registry/RegistryPage.tsx` | CRUD completo (`registry.manage`) per Uffici Change, Fornitori, Persone e Applicazioni / CI; sola lettura per gli altri ruoli |
| `/import` | `canRunImports` | `features/imports/ImportPage.tsx` | Upload Excel (`ImportUpload`), anteprima anomalie `IMP-xx`, apply, storico `ImportBatches` con rollback, decisioni anomalie |
| `/audit` | `session?.is_admin` | `features/admin/AuditPage.tsx` | Registro cronologico delle operazioni utente (voce «Audit» nel menu solo per Admin), filtrabile per utente, periodo (`Dal`/`Al`), area e ricerca libera |
| `/amministrazione` | `canAdminister` | `features/admin/AdminPage.tsx` | Pannelli: `UsersPanel` (crea/ruoli/stato/reset password), `CapabilityMatrixPanel` (matrice ruoli×capability), `KpiSettingsPanel` (pesi e soglie KPI), `DatabaseBackupPanel` (stato DB/storage, backup applicativo, verifica SHA-256, piano ripristino CLI) |

## 3. Strategia di test Frontend

- **Unit & Component (Vitest + Testing Library)**: 56 test in 7 file (`src/lib/__tests__/`, `features/dashboard/__tests__/`, `features/reports/__tests__/`, `features/admin/__tests__/`).
- **E2E (Playwright su Edge/Chromium + axe-core WCAG 2 A/AA)**: 20 scenari in `frontend/e2e/`:
  - `census-to-session.spec.ts`: censimento → sessione → copia-avanti → matrice
  - `closure.spec.ts`: workflow chiusura R5
  - `m2b-features.spec.ts`: catalogo, import, export Excel, debiti/Board
  - `dashboard.spec.ts` + `real-data.spec.ts`: KPI, filtri URL, riconciliazione dati reali
  - `reports.spec.ts`: generazione PDF portafoglio e scheda progetto, pagina `/report`, dettaglio integrità, retry, download
  - `database-backup.spec.ts`: amministrazione Database & Backup e permessi
- **Nota E2E `IL-033`**: su Edge/Playwright 1.48 il click diretto su `<a download>` chiude il worker; i test E2E verificano l'attributo `download` e scaricano l'`href` tramite `page.request.get(href)` controllando status, header e magic bytes (`%PDF` / `.xlsx`).
