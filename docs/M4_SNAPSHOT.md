# M4 - Snapshot dei report (specifica del payload)

Pipeline: `domain.kpi (compute_dashboard) -> domain.kpi_present.present -> domain.report_payload (assemblatori) -> ReportSnapshot (immutabile) -> renderer PDF (B2)`.
Il renderer legge **solo** `ReportSnapshot.payload`: non accede al database, non ricalcola KPI. Codice: `backend/domain/report_payload.py` (assemblatori), `backend/domain/reports.py` (servizi), `backend/reports/` (modelli, JSON canonico, trigger).

## Modelli

`ReportSnapshot` (append-only): `id`, `kind` (PORTFOLIO|PROJECT), `project` (PROTECT, solo PROJECT) + `project_code`, `as_of`, `date_from`, `filters` (= blocco `applied` dell'API), `options` (`include_project_appendix`), `generated_at`, `generated_by_user_id/_username/_name` (nessuna FK), `schema_version` ("2", retrocompatibile con "1"), `generator_version` ("reports-2.0"), `catalog_versions`, `kpi_params`, `payload`, `payload_sha256`.

`ReportFile` (append-only): `snapshot` (PROTECT), `status` READY|FAILED, `file`, `sha256`, `bytes`, `pages`, `renderer`, `renderer_version`, `error`, `created_at`, `created_by_username`. READY richiede file+sha256; FAILED richiede `error`. Un nuovo rendering = nuova riga (mai sovrascrittura).

## JSON canonico e hash

`reports/canonical.py`: chiavi ordinate, nessuno spazio, UTF-8, date ISO, `Decimal` come stringa, UUID come stringa, **nessun float** (TypeError). `payload_sha256 = SHA-256(canonical_dumps(payload))`; `ReportSnapshot.save()` rifiuta un hash che non coincide; `snapshot_integrity()` rilegge da DB e ricalcola.

## Immutabilita'

1. Applicativa: `save()` su riga esistente, `delete()`, `QuerySet.update/delete/bulk_update` -> `ImmutableRecordError`.
2. Database: trigger `reports_reportsnapshot_immutable` (`BEFORE UPDATE OR DELETE ... FOR EACH ROW`, migrazione `reports.0002`), errore SQLSTATE 23000 anche da SQL grezzo.
3. Integrita': `payload_sha256`. Limiti noti: IL-044.

## Payload portafoglio (`kind=PORTFOLIO`)

| Chiave | Contenuto |
|---|---|
| `meta` | `kind`, `schema_version`, `generator_version`, `canonical_version`, `as_of`, `date_from`, `preset`, `generated_at`, `generated_by{id,username,name}`, `filters` (= `applied`), `options`, `kpi_params`, `catalog_versions[{code,status,published_at}]`, `historical` (as_of < data di generazione), `state_at_generation` (`["next_verification","board"]` se storico, IL-038) |
| `dashboard` | **identico** al corpo di `GET /kpi/dashboard` senza `applied`/`options` (`cards`, `trend`, `by_office`, `by_architect`*, `by_scope`, `ranking`, `critical_controls`, `blocking_detail`, `heatmap`, `aging`, `effort`, `debts_board`). *Non usare `by_architect` nel report (IL-043). |
| `offices` | per ufficio: `id`, `name`, `projects`, `iaa`, `blocking{total,non_conformi,da_revisionare}` |
| `debts_open` | debiti aperti a `as_of`: `project`, `name`, `control`, `external_id`, `owner`, `description`, `due_date` (null = n.d.), `overdue` |
| `board_pending` | escalation IN_ATTESA (stato corrente): `project`, `name`, `control`, `since` |
| `without_golive` | progetti del perimetro senza go-live |
| `attention` | punti d'attenzione **strutturati** `{key,count,projects[]}` (chiavi: `red_projects`, `blocking_open`, `debts_overdue`, `board_pending`, `without_next_verification`, `without_golive`, `without_sessions`); il testo e' del renderer |
| `team` | `note` ("Carico e presidio: dati fattuali, non una valutazione delle persone."), `from`, `to`, `members[{id,name,sessions,projects,owned}]` in ordine alfabetico |
| `catalogue` | Appendice B: per versione di catalogo in uso, i 15 controlli (`code,title,full_text,scope,priority,procedure_ref,evidence_required`) |
| `projects` | Appendice A (vuoto se `include_project_appendix=false`): per progetto `id,code,name,status,office,architect,pm,golive,readiness,ricicli,last_date,next_date,next_state,iaa,iaa_weighted,completeness,counts,blocking,open_controls[],debts_open,board_pending,series[{date,iaa}]` |

## Payload scheda progetto (`kind=PROJECT`)

| Chiave | Contenuto |
|---|---|
| `meta` | come sopra (`preset="custom"`, `filters` con tutti gli stati) |
| `dashboard` | `present(compute_dashboard)` ristretto al singolo progetto (`ranking[0]` = KPI del progetto, `trend`, `aging`, ...) |
| `project` | anagrafica (codice, nome, stato, ufficio, PM, owner, co-architetti, fornitori, date, versione catalogo, link) |
| `controls` | 15 controlli del progetto con `applicable`, `na_reason`, `priority`, `scope`, `evidence_required` |
| `sessions` | per sessione eseguita (<= as_of) e pianificata: `seq,status,draft,date,architect,office,pm,next_verification_date,summary,copied_from_seq,counts,iaa,iaa_weighted,completeness,blocking` + `assessments[{code,outcome,changed,note,due_date,action_owner,debt,board}]`. **Le bozze (PIANIFICATA) hanno `iaa/iaa_weighted/completeness/blocking = null` (R1)**. La matrice controlli x sessioni si ottiene pivotando `assessments` |
| `open_points` | NC+DR dell'ultima sessione eseguita: `code,title,priority,scope,outcome,note,due_date,action_owner,aging_days` (solo da episodi NC), `debt`, `board` |
| `debts_open`, `board`, `aging` | debiti aperti a `as_of` (**solo `origin_kind=CONTROL`**, invarianza M3/v1), decisioni Board (stato corrente), episodi di aging |
| `lifecycle` *(v2)* | `phase`, `triage_status`, `transitions[{from_phase,to_phase,gate_outcome,date,by,notes}]` (<= as_of), `gates[{gate_code,status,date,by,notes}]` |
| `stakeholders` *(v2)* | `[{person,role,notes}]` |
| `applications` *(v2)* | `[{code,name,domain_area,criticality}]` |
| `deliverables` *(v2)* | `designs[]`, `adrs[]`, `integrations[]`, `derogations[]` |
| `raid_open` *(v2)* | elementi RAID in stato `APERTO`/`IN_CORSO` con `overdue` rispetto a `as_of` |
| `debts_extended` *(v2)* | debiti tecnici aperti con `origin_kind != CONTROL` (`ADR`, `DEROGATION`, `MANUAL`) |
| `effort_summary` *(v2)* | aggregato effort per attività (`planned_hours_total`, `actual_hours_total`, `delta_hours_total`, `by_activity[]`) senza dettaglio per persona (IL-043, nessun float) |
| `evidences` | solo metadati (sessione, controllo, tipo, titolo, url, nome file, autore, data) |
| `closure` | `checklist` R5 (stato corrente) e `record` (richiesta/approvazione) |
| `sessions_after_as_of` | numero di sessioni eseguite dopo `as_of` (escluse) |

## Riconciliazione

Test `tests/test_m4_snapshot.py` (sintetici: 5 varianti di filtri/pesi == API, immutabilita', manomissione, invarianza dopo modifiche a KpiSettings/sessioni/debiti/Board/anagrafiche, query fisse) e `tests/test_m4_snapshot_real.py` (marker `xlsx`: valori di riferimento M3, IAA per progetto == funzioni M1, schede Profittability / Target Market / Bonifici / Segnaletico).
