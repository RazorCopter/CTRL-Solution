"""Applicazione transazionale e idempotente dell'import Excel Controlli Solution.

Idempotenza (Discovery §5.7): lo sheet si aggancia al progetto per chiave Distinta (ID SD +
sotto-progetto, layout v2) o, in mancanza, per `Project.legacy_sheet_name`; poi si confronta
l'hash del contenuto. Un re-import dello stesso file non modifica nulla (sheet *unchanged*); se lo sheet
è cambiato aggiorna progetto, sessioni (per `legacy_column`) ed esiti senza duplicare. Le
sessioni importate che non esistono più nello sheet passano ad ANNULLATA.

IL-012: l'Excel è solo bootstrap. Se il progetto ha modifiche da interfaccia
(`Project.managed_in_app`) lo sheet cambiato viene **ignorato** e segnalato con l'anomalia
IMP-18 («sheet ignorato, progetto gestito in app»): nessuna sovrascrittura di dati dell'app.

Gli esiti vengono scritti esattamente come nell'Excel: le correzioni proposte (IMP-09) restano
anomalie da decidere.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import serializers
from django.db import transaction
from django.utils import timezone

from assessments.models import ControlAssessment, TechnicalDebt, VerificationSession
from catalog.models import CatalogVersion, ControlDefinition
from catalog.seed import CATALOG_CODE, ensure_catalog_2026_1
from core import roles
from core.current_user import acting_as
from core.models import AdminAuditEvent
from domain.census import next_project_code
from importers.controlli_parser import (
    ParsedAnomaly,
    ParsedSession,
    ParsedSheet,
    ParsedWorkbook,
    parse_workbook,
)
from importers.template_catalog import resolve_catalog
from imports.models import ImportAnomaly, ImportBatch
from projects.models import LifecyclePhase, Project, ProjectControl
from registry.models import ChangeOffice, Person, Supplier

User = get_user_model()

TEMPLATE_NA_REASON = "Non previsto dal template controlli importato."


class _DryRunRollback(Exception):
    """Sentinella: annulla tutte le scritture della simulazione."""


class ImportFutureAsOf(ValueError):
    """`as_of` nel futuro: una sessione futura non può risultare eseguita (R1)."""


@dataclass
class ImportResult:
    dry_run: bool
    as_of: dt.date
    content_hash: str
    report: dict[str, Any]
    anomalies: list[ParsedAnomaly]
    batch: ImportBatch | None = None
    sheets: list[ParsedSheet] = field(default_factory=list)


# ── Helper anagrafiche ─────────────────────────────────────────────────────


def _slug_username(full_name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", ".", full_name.casefold()).strip(".")
    return base[:150] or "utente"


def _split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    if full_name.casefold().endswith("di salvo"):  # cognome composto noto
        return " ".join(parts[:-2]), " ".join(parts[-2:])
    return " ".join(parts[:-1]), parts[-1] if parts else ""


def get_or_create_architect(full_name: str) -> Any:
    """Utente locale (account senza password: la imposta l'Admin) + Person ARCHITETTO."""
    first, last = _split_name(full_name)
    user = (
        User.objects.filter(first_name__iexact=first, last_name__iexact=last).first()
        or User.objects.filter(username=_slug_username(full_name)).first()
    )
    if user is None:
        user = User(
            username=_slug_username(full_name), first_name=first, last_name=last, is_active=True
        )
        user.set_unusable_password()
        user.save()
    group, _ = Group.objects.get_or_create(name=roles.SOLUTION_ARCHITECT)
    if not user.groups.exists():
        user.groups.add(group)
    person = Person.objects.filter(user=user).first()
    if person is None:
        person, _ = Person.objects.get_or_create(
            full_name=full_name, kind=Person.Kind.ARCHITETTO, defaults={"user": user}
        )
        if person.user_id is None:
            person.user = user
            person.save()
    return user


def get_or_create_pm(full_name: str) -> Person:
    person, _ = Person.objects.get_or_create(full_name=full_name, kind=Person.Kind.PM)
    return person


def _import_registry(wb: ParsedWorkbook, counters: Counter) -> None:
    for entry in wb.registry:
        supplier = None
        if entry.supplier:
            supplier, created = Supplier.objects.get_or_create(name=entry.supplier)
            counters["suppliers_created"] += created
        kind = ChangeOffice.Kind(entry.kind)
        _office, created = ChangeOffice.objects.get_or_create(
            name=entry.name,
            kind=kind,
            defaults={"supplier": supplier, "legacy_label": entry.label},
        )
        counters["offices_created"] += created


def _resolve_office(name: str | None, extra: list[ParsedAnomaly], sheet: str) -> ChangeOffice | None:
    if not name:
        return None
    internal = ChangeOffice.objects.filter(kind=ChangeOffice.Kind.INTERNO)
    office = internal.filter(name__iexact=name).first()
    if office is not None:
        return office
    key = name.casefold()
    for office in internal.exclude(aliases=[]):
        if key in [a.casefold() for a in office.aliases]:
            return office
    office = ChangeOffice.objects.create(name=name, kind=ChangeOffice.Kind.INTERNO, legacy_label=name)
    extra.append(
        ParsedAnomaly(
            sheet, "IMP-15", "WARNING",
            f"Ufficio «{name}» assente dall'anagrafica (foglio Dati): creato.",
            proposed_fix="Verificare l'ufficio con IT EA.",
        )
    )
    return office


# ── Applicazione di uno sheet ──────────────────────────────────────────────


def _distinta_label(sheet: ParsedSheet) -> str:
    if sheet.distinta_sd_id is None:
        return "—"
    return f"{sheet.distinta_sd_id}" + (f" / {sheet.subproject_name}" if sheet.subproject_name else "")


def find_project(
    sheet: ParsedSheet, claimed: set[Any], extra: list[ParsedAnomaly]
) -> tuple[Project | None, str]:
    """Progetto corrispondente allo sheet (IMP-19).

    Chiave primaria: ID Distinta + sotto-progetto (v2), così la rinomina di un sheet non crea un
    duplicato e un progetto già agganciato a Distinta dall'app viene riconosciuto. In mancanza
    (v1, ID assente, chiave ripetuta nel file) si usa il nome dello sheet. Restituisce
    `(progetto, modalità)` con modalità `distinta` | `sheet` | `new` | `ambiguous` | `conflict`.
    """
    by_sheet = Project.objects.filter(legacy_sheet_name=sheet.name).first()
    if sheet.distinta_sd_id is not None and not sheet.distinta_key_conflict:
        candidates = list(
            Project.objects.filter(
                distinta_sd_id=sheet.distinta_sd_id, subproject_name__iexact=sheet.subproject_name
            ).order_by("archived", "code")
        )
        if len(candidates) > 1:
            same = [p for p in candidates if p.legacy_sheet_name == sheet.name]
            candidates = same or candidates
        if len(candidates) > 1:
            extra.append(
                ParsedAnomaly(
                    sheet.name, "IMP-19", "ERROR",
                    f"Distinta {_distinta_label(sheet)} corrisponde a più progetti "
                    f"({', '.join(p.code for p in candidates)}): sheet non importato.",
                    cell="B1:B2",
                    proposed_fix="Distinguere i progetti con il sotto-progetto o archiviare il duplicato.",
                    context={"projects": [p.code for p in candidates]},
                )
            )
            return None, "ambiguous"
        if candidates:
            project = candidates[0]
            if project.pk in claimed:
                extra.append(
                    ParsedAnomaly(
                        sheet.name, "IMP-19", "ERROR",
                        f"Il progetto {project.code} (Distinta {_distinta_label(sheet)}) è già alimentato da "
                        "un altro sheet di questo file: sheet non importato.",
                        cell="B1:B2",
                    )
                )
                return None, "conflict"
            if by_sheet is not None and by_sheet.pk != project.pk:
                extra.append(
                    ParsedAnomaly(
                        sheet.name, "IMP-19", "ERROR",
                        f"Lo sheet è legato al progetto {by_sheet.code} ma la Distinta "
                        f"{_distinta_label(sheet)} è del progetto {project.code}: sheet non importato.",
                        cell="B1:B2",
                        proposed_fix="Verificare ID Distinta e sotto-progetto dello sheet.",
                        context={"by_sheet": by_sheet.code, "by_distinta": project.code},
                    )
                )
                return None, "conflict"
            return project, "distinta"
    if by_sheet is not None:
        if by_sheet.pk in claimed:
            return None, "conflict"
        if (
            sheet.distinta_sd_id is not None
            and by_sheet.distinta_sd_id is not None
            and by_sheet.distinta_sd_id != sheet.distinta_sd_id
        ):
            extra.append(
                ParsedAnomaly(
                    sheet.name, "IMP-19", "WARNING",
                    f"ID Distinta cambiato per {by_sheet.code}: {by_sheet.distinta_sd_id} → {sheet.distinta_sd_id}.",
                    cell="B1",
                    proposed_fix="Verificare che lo sheet si riferisca allo stesso progetto.",
                )
            )
        return by_sheet, "sheet"
    return None, "new"


def _migrate_catalog(project: Project, catalog: CatalogVersion, extra: list[ParsedAnomaly], sheet: str) -> None:
    """Porta un progetto importato (non gestito in app) sulla versione di catalogo del template.

    Gli esiti restano: ogni ProjectControl passa alla definizione con lo stesso codice nella nuova
    versione; i controlli non più previsti restano storici e diventano «non applicabili».
    """
    old = project.catalog_version
    new_defs = {d.key.code: d for d in catalog.definitions.select_related("key")}
    taken = set(ProjectControl.objects.filter(project=project, definition__catalog_version=catalog).values_list(
        "definition_id", flat=True
    ))
    for control in ProjectControl.objects.filter(project=project).select_related("definition__key"):
        if control.definition.catalog_version_id == catalog.pk:
            continue
        target = new_defs.get(control.definition.key.code)
        if target is not None and target.pk not in taken:
            control.definition = target
            control.save()
            taken.add(target.pk)
        elif control.applicable:
            control.applicable = False
            control.na_reason = f"Non previsto dal catalogo {catalog.code}."
            control.save()
    project.catalog_version = catalog
    extra.append(
        ParsedAnomaly(
            sheet, "IMP-17", "INFO",
            f"Progetto {project.code} portato dal catalogo {old.code} al {catalog.code} (template controlli).",
            context={"project": project.code, "from": old.code, "to": catalog.code},
        )
    )


def _apply_sheet(
    sheet: ParsedSheet,
    catalog: CatalogVersion,
    as_of: dt.date,
    extra: list[ParsedAnomaly],
    counters: Counter,
    touched: dict[str, Any] | None = None,
    claimed: set[Any] | None = None,
) -> dict[str, Any]:
    touched = touched if touched is not None else {"created": [], "updated": {}}
    claimed = claimed if claimed is not None else set()
    project, match = find_project(sheet, claimed, extra)
    info: dict[str, Any] = {
        "sheet": sheet.name,
        "distinta_sd_id": sheet.distinta_sd_id,
        "subproject": sheet.subproject_name,
        "match": match,
        "sessions_imported": len(sheet.sessions),
        "sessions_executed": sum(s.status == "ESEGUITA" for s in sheet.sessions),
        "sessions_planned": sum(s.status == "PIANIFICATA" for s in sheet.sessions),
        "sessions_discarded": sheet.discarded,
    }
    if match in ("ambiguous", "conflict"):
        info.update(action="skipped_conflict")
        counters["projects_skipped_conflict"] += 1
        return info
    if project is not None:
        claimed.add(project.pk)
    if (
        project is not None
        and project.legacy_content_hash == sheet.content_hash
        and project.legacy_sheet_name == sheet.name
        and project.catalog_version_id == catalog.pk
    ):
        info.update(action="unchanged", project=project.code)
        counters["projects_unchanged"] += 1
        return info
    if project is not None and project.managed_in_app:
        # IL-012: l'Excel è solo bootstrap. Un progetto modificato da interfaccia non viene più
        # aggiornato dal re-import: lo sheet cambiato è ignorato e segnalato come anomalia.
        info.update(action="ignored_managed_in_app", project=project.code)
        counters["projects_managed_in_app_skipped"] += 1
        extra.append(
            ParsedAnomaly(
                sheet.name,
                "IMP-18",
                "WARNING",
                f"Sheet ignorato: il progetto {project.code} è gestito in app (ha modifiche da "
                "interfaccia) e il re-import non lo aggiorna.",
                proposed_fix=(
                    "Nessuna azione: i dati vivono nell'applicazione. Se le modifiche dello sheet "
                    "servono, riportarle a mano dal dettaglio progetto."
                ),
                context={"project": project.code},
            )
        )
        return info

    executed = [s for s in sheet.sessions if s.status == "ESEGUITA"] or sheet.sessions
    last = max(executed, key=lambda s: (s.date, s.legacy_column)) if executed else None
    office_name = (last.office if last else None) or sheet.header_office
    pm_name = (last.pm if last else None) or sheet.header_pm
    architect_name = last.architect if last else None

    if project is not None:
        touched["updated"][str(project.pk)] = snapshot_project(project)  # per il rollback del batch
    office = _resolve_office(office_name, extra, sheet.name)
    pm = get_or_create_pm(pm_name) if pm_name else None
    owner = get_or_create_architect(architect_name) if architect_name else None

    if project is None:
        first_date = min((s.date for s in sheet.sessions), default=as_of)
        project = Project(
            code=next_project_code(first_date.year),
            name=sheet.project_name,
            status=Project.Status.ATTIVO,
            lifecycle_phase=LifecyclePhase.ANALISI,
            catalog_version=catalog,
            legacy_sheet_name=sheet.name,
        )
        info["action"] = "created"
        counters["projects_created"] += 1
    else:
        info["action"] = "updated"
        counters["projects_updated"] += 1
        if project.legacy_sheet_name != sheet.name:
            # Agganciato per Distinta: lo sheet è stato rinominato (o il progetto non era importato).
            extra.append(
                ParsedAnomaly(
                    sheet.name, "IMP-19", "INFO",
                    f"Progetto {project.code} agganciato per Distinta {_distinta_label(sheet)}"
                    + (f": sheet rinominato da «{project.legacy_sheet_name}»." if project.legacy_sheet_name else "."),
                    cell="B1:B2",
                    context={"project": project.code, "previous_sheet": project.legacy_sheet_name},
                )
            )
            project.legacy_sheet_name = sheet.name
        if project.catalog_version_id != catalog.pk:
            _migrate_catalog(project, catalog, extra, sheet.name)
            counters["projects_catalog_migrated"] += 1
    project.name = sheet.project_name
    project.change_office = office
    project.pm = pm
    project.owner = owner
    if sheet.distinta_sd_id is not None:
        project.distinta_sd_id = sheet.distinta_sd_id
        project.distinta_sd_url = (
            f"https://deploy.gbm.lan/admin/solution_designs/{sheet.distinta_sd_id}?locale=it"
        )
    if sheet.is_v2_layout or sheet.subproject_name:
        project.subproject_name = sheet.subproject_name
    project.legacy_content_hash = sheet.content_hash
    project.save()
    if info["action"] == "created":
        touched["created"].append(str(project.pk))
    info["project"] = project.code

    co_architects = {
        s.architect for s in sheet.sessions if s.architect and s.architect != architect_name
    }
    project.co_architects.set([get_or_create_architect(n) for n in sorted(co_architects)])

    controls = {}
    sheet_code_set = set(sheet.control_codes) if sheet.is_v2_layout and sheet.control_codes else None
    for definition in catalog.definitions.select_related("key"):
        code = definition.key.code
        control, _ = ProjectControl.objects.get_or_create(project=project, definition=definition)
        if sheet_code_set is not None and code not in sheet_code_set and control.applicable:
            control.applicable = False
            control.na_reason = TEMPLATE_NA_REASON
            control.save(update_fields=["applicable", "na_reason"])
        elif (
            sheet_code_set is not None and code in sheet_code_set
            and not control.applicable and control.na_reason == TEMPLATE_NA_REASON
        ):  # fmt: skip
            # il controllo è tornato nel template: si riattiva (solo se escluso dall'import stesso)
            control.applicable = True
            control.na_reason = ""
            control.save(update_fields=["applicable", "na_reason"])
        controls[code] = control

    existing = {
        s.legacy_column: s
        for s in VerificationSession.objects.filter(project=project, legacy_column__isnull=False)
    }
    seen_columns = {s.legacy_column for s in sheet.sessions}
    for column, stale in existing.items():
        if column not in seen_columns and stale.status != VerificationSession.Status.ANNULLATA:
            stale.status = VerificationSession.Status.ANNULLATA
            stale.save()
            counters["sessions_cancelled"] += 1

    next_seq = (
        VerificationSession.objects.filter(project=project).order_by("-seq").values_list("seq", flat=True).first()
        or 0
    )
    previous_outcomes: dict[str, str] = {}
    for parsed in sheet.sessions:
        session = existing.get(parsed.legacy_column)
        if session is None:
            next_seq += 1
            session = VerificationSession(
                project=project, seq=next_seq, legacy_column=parsed.legacy_column
            )
            counters["sessions_created"] += 1
        else:
            counters["sessions_updated"] += 1
        _fill_session(session, parsed, extra, sheet.name)
        session.save()
        previous_outcomes = _fill_assessments(
            session, parsed, controls, previous_outcomes, project, counters, as_of
        )
    return info


def _fill_session(
    session: VerificationSession, parsed: ParsedSession, extra: list[ParsedAnomaly], sheet: str
) -> None:
    executed = parsed.status == "ESEGUITA"
    session.status = (
        VerificationSession.Status.ESEGUITA if executed else VerificationSession.Status.PIANIFICATA
    )
    session.executed_date = parsed.date if executed else None
    session.planned_date = None if executed else parsed.date
    session.architect = get_or_create_architect(parsed.architect) if parsed.architect else None
    session.pm_snapshot = get_or_create_pm(parsed.pm) if parsed.pm else None
    session.change_office_snapshot = _resolve_office(parsed.office, extra, sheet)


def _fill_assessments(
    session: VerificationSession,
    parsed: ParsedSession,
    controls: dict[str, ProjectControl],
    previous: dict[str, str],
    project: Project,
    counters: Counter,
    as_of: dt.date,
) -> dict[str, str]:
    current: dict[str, str] = {}
    for item in parsed.assessments:
        control = controls.get(item.control_code)
        if control is None:
            continue
        assessment = ControlAssessment.objects.filter(session=session, project_control=control).first()
        if assessment is None:
            assessment = ControlAssessment(session=session, project_control=control)
        assessment.outcome = item.outcome
        assessment.note = item.note
        assessment.due_date = item.due_date
        # R2: "cambiato" rispetto alla sessione importata precedente (mai per la prima).
        assessment.changed_vs_previous = bool(previous) and previous.get(item.control_code) != item.outcome
        assessment.save()
        if item.debt_external_id:
            debt, debt_created = TechnicalDebt.objects.get_or_create(
                project=project,
                external_id=item.debt_external_id,
                defaults={
                    "control_key": control.definition.key,
                    "description": item.note,
                    "due_date": item.due_date,
                    "origin_assessment": assessment,
                },
            )
            counters["debts_created"] += debt_created
            if debt_created:
                # IL-042: l'Excel non ha la data di apertura del debito; si assume la data di riferimento dell'import
                # (non l'ora di esecuzione), cosi' i KPI «debiti aperti a una data» non dipendono dall'orologio.
                stamp = dt.datetime.combine(as_of, dt.time(8, 0), tzinfo=dt.UTC)
                TechnicalDebt.objects.filter(pk=debt.pk).update(created_at=stamp)
            if assessment.technical_debt_id != debt.pk:
                assessment.technical_debt = debt
                assessment.save()
        current[item.control_code] = item.outcome
        counters["assessments"] += 1
    return current


# ── Orchestrazione ─────────────────────────────────────────────────────────


def _carry_decisions(batch: ImportBatch, anomalies: list[ParsedAnomaly]) -> None:
    """Persistenza delle anomalie, riportando le decisioni già prese su anomalie identiche."""
    fingerprints = {a.fingerprint for a in anomalies}
    previous = {}
    for old in (
        ImportAnomaly.objects.filter(fingerprint__in=fingerprints).exclude(decision="").order_by("created_at")
    ):
        previous[old.fingerprint] = old
    rows = []
    for a in anomalies:
        old = previous.get(a.fingerprint)
        rows.append(
            ImportAnomaly(
                batch=batch,
                sheet=a.sheet,
                cell=a.cell,
                rule=a.rule,
                severity=a.severity,
                message=a.message,
                proposed_fix=a.proposed_fix,
                context=a.context,
                fingerprint=a.fingerprint,
                decision=old.decision if old else "",
                decision_note=old.decision_note if old else "",
                decided_by=old.decided_by if old else None,
                decided_at=old.decided_at if old else None,
            )
        )
    ImportAnomaly.objects.bulk_create(rows)


def build_report(
    parsed: ParsedWorkbook, sheet_info: list[dict[str, Any]], anomalies: list[ParsedAnomaly], counters: Counter
) -> dict[str, Any]:
    return {
        "projects": len(parsed.sheets),
        "sheets": sheet_info,
        "counters": {k: int(v) for k, v in counters.items() if v},
        "anomalies_total": len(anomalies),
        "anomalies_by_rule": dict(sorted(Counter(a.rule for a in anomalies).items())),
        "anomalies_by_severity": dict(Counter(a.severity for a in anomalies)),
    }


def run_import(
    path: str | Path,
    *,
    as_of: dt.date | None = None,
    dry_run: bool = False,
    user: Any | None = None,
    source_name: str | None = None,
) -> ImportResult:
    """Importa il file Excel. Con `dry_run=True` esegue tutto e annulla le scritture."""
    today = timezone.localdate()
    as_of = as_of or today
    if as_of > today:
        raise ImportFutureAsOf("as_of nel futuro: una sessione futura non può essere eseguita (R1).")
    path = Path(path)
    label = (source_name or path.name)[:255]  # nome originale del file caricato, se noto
    parsed = parse_workbook(path, as_of)
    result: ImportResult | None = None

    def work() -> ImportResult:
        counters: Counter = Counter()
        extra: list[ParsedAnomaly] = []
        if ensure_catalog_2026_1().code != CATALOG_CODE:  # pragma: no cover - difesa
            raise RuntimeError("Catalogo seed non disponibile.")
        # v2: il foglio «Controlli Template» guida il catalogo (eventuale nuova versione pubblicata).
        resolution = resolve_catalog(parsed, year=as_of.year, source_name=label, user=user, extra=extra)
        catalog = resolution.version
        _import_registry(parsed, counters)
        touched: dict[str, Any] = {"created": [], "updated": {}}
        if resolution.created:
            touched["catalog_created"] = str(catalog.pk)
        claimed: set[Any] = set()
        sheet_info = [
            _apply_sheet(s, catalog, as_of, extra, counters, touched, claimed) for s in parsed.sheets
        ]
        anomalies = [*parsed.anomalies, *extra]
        report = build_report(parsed, sheet_info, anomalies, counters)
        report["catalog"] = resolution.as_report()
        batch = None
        if not dry_run:
            batch = ImportBatch.objects.create(
                source_filename=label,
                content_hash=parsed.content_hash,
                status=ImportBatch.Status.APPLIED,
                as_of=as_of,
                applied_at=timezone.now(),
                report=report,
                snapshot=touched,
            )
            _carry_decisions(batch, anomalies)
            AdminAuditEvent.record(
                "import.apply",
                "ImportBatch",
                batch.pk,
                label,
                details={
                    "as_of": as_of.isoformat(),
                    "sha256": parsed.content_hash,
                    "counters": {k: int(v) for k, v in counters.items() if v},
                    "anomalies": report["anomalies_by_rule"],
                },
                actor=user,
            )
        return ImportResult(
            dry_run=dry_run,
            as_of=as_of,
            content_hash=parsed.content_hash,
            report=report,
            anomalies=anomalies,
            batch=batch,
            sheets=parsed.sheets,
        )

    with acting_as(user):
        try:
            with transaction.atomic():
                result = work()
                if dry_run:
                    raise _DryRunRollback
        except _DryRunRollback:
            pass
        except Exception as exc:
            # batch FAILED conservato fuori dalla transazione annullata
            ImportBatch.objects.create(
                source_filename=label,
                content_hash=parsed.content_hash,
                status=ImportBatch.Status.FAILED,
                as_of=as_of,
                error=str(exc),
            )
            raise
    assert result is not None
    return result

# ── Snapshot e rollback di un batch (IL-008) ───────────────────────────────


def _project_objects(project: Project) -> list[Any]:
    """Tutto ciò che l'import scrive per un progetto, in ordine di ripristino."""
    return [
        project,
        *ProjectControl.objects.filter(project=project),
        *VerificationSession.objects.filter(project=project),
        *ControlAssessment.objects.filter(session__project=project),
        *TechnicalDebt.objects.filter(project=project),
    ]


def _purge_project_data(project: Project) -> None:
    """Elimina i dati dell'import di un progetto (ordine imposto dai vincoli PROTECT)."""
    ControlAssessment.objects.filter(session__project=project).delete()
    VerificationSession.objects.filter(project=project).delete()
    TechnicalDebt.objects.filter(project=project).delete()
    ProjectControl.objects.filter(project=project).delete()


def snapshot_project(project: Project) -> str:
    """Stato corrente del progetto (e dei suoi dati d'import) serializzato in JSON."""
    return serializers.serialize("json", _project_objects(project))


def rollback_blockers(batch: ImportBatch) -> list[str]:
    """Motivi per cui il rollback non è consentito (lista vuota = consentito)."""
    if batch.status != ImportBatch.Status.APPLIED:
        return ["Il batch non è applicato (già annullato o fallito)."]
    blockers = []
    later = ImportBatch.objects.filter(status=ImportBatch.Status.APPLIED, created_at__gt=batch.created_at).exists()
    if later:
        blockers.append("Esiste un import successivo: si annulla prima quello (dal più recente).")
    ids = [*batch.snapshot.get("created", []), *batch.snapshot.get("updated", {}).keys()]
    managed = Project.objects.filter(pk__in=ids, managed_in_app=True).values_list("code", flat=True)
    if managed:
        blockers.append(
            "Progetti modificati da interfaccia dopo l'import (il rollback ne perderebbe il lavoro): "
            + ", ".join(sorted(managed))
        )
    return blockers


@transaction.atomic
def rollback_batch(batch: ImportBatch, *, user: Any | None, reason: str) -> ImportBatch:
    """Annulla un import applicato: elimina i progetti creati e ripristina quelli aggiornati."""
    from core.exceptions import RuleViolation

    if len(reason.strip()) < 5:
        raise RuleViolation("IMP", "Indica il motivo dell'annullamento (almeno 5 caratteri).", field="reason")
    blockers = rollback_blockers(batch)
    if blockers:
        raise RuleViolation("IMP", " ".join(blockers))
    created = batch.snapshot.get("created", [])
    updated = batch.snapshot.get("updated", {})
    with acting_as(user):
        for project in Project.objects.filter(pk__in=created):
            _purge_project_data(project)
            project.delete()
        for project_id, payload in updated.items():
            project = Project.objects.filter(pk=project_id).first()
            if project is not None:
                _purge_project_data(project)
            for deserialized in serializers.deserialize("json", payload):
                deserialized.save()
        catalog_removed = _drop_unused_catalog(batch.snapshot.get("catalog_created"))
        batch.status = ImportBatch.Status.ROLLED_BACK
        batch.rolled_back_at = timezone.now()
        batch.rolled_back_by = user if getattr(user, "pk", None) else None
        batch.rolled_back_reason = reason.strip()
        batch.save()
        AdminAuditEvent.record(
            "import.rollback",
            "ImportBatch",
            batch.pk,
            batch.source_filename,
            {
                "reason": reason.strip(), "deleted": len(created), "restored": len(updated),
                "catalog_removed": catalog_removed,
            },
            actor=user,
        )  # fmt: skip
    return batch


def _drop_unused_catalog(version_id: str | None) -> str | None:
    """Elimina la versione di catalogo creata dal batch, se nessun progetto la usa più."""
    if not version_id:
        return None
    version = CatalogVersion.objects.filter(pk=version_id).first()
    if version is None:
        return None
    in_use = Project.objects.filter(catalog_version=version).exists() or ProjectControl.objects.filter(
        definition__catalog_version=version
    ).exists()
    if in_use:
        return None
    code = version.code
    # versione pubblicata: si elimina via queryset (il modello la protegge, R6), solo perché nata da
    # questo import e mai usata.
    ControlDefinition.objects.filter(catalog_version=version).delete()
    CatalogVersion.objects.filter(pk=version.pk).delete()
    return code
