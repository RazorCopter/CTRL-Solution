"""Censimento di un progetto (wizard, Discovery §5.5-C): creazione atomica e regole R3/R7.

Il wizard raccoglie anagrafica, organizzazione, pianificazione e applicabilità dei controlli e
poi crea in un'unica transazione: progetto ATTIVO (gestito in app, IL-012), un `ProjectControl`
per ogni controllo della versione di catalogo scelta, i link e la **prima sessione
pianificata** (che soddisfa R3 fin dal primo giorno).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Iterable, Mapping
from typing import Any

from django.db import IntegrityError, transaction
from django.utils.text import slugify

from assessments.models import Outcome, VerificationSession
from catalog.models import CatalogVersion, ControlDefinition
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import sessions as session_domain
from projects.models import LifecyclePhase, Project, ProjectControl, ProjectLink
from registry.models import ApplicationCI


def next_project_code(year: int) -> str:
    """`SOL-AAAA-NNN` (Q5): progressivo per anno."""
    prefix = f"SOL-{year}-"
    last = (
        Project.objects.filter(code__startswith=prefix)
        .order_by("-code")
        .values_list("code", flat=True)
        .first()
    )
    number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{number:03d}"


def next_intake_code(year: int) -> str:
    """`TKT-AAAA-NNN`: progressivo per anno riservato alle richieste/ticket in Intake & Triage."""
    prefix = f"TKT-{year}-"
    last = (
        Project.objects.filter(code__startswith=prefix)
        .order_by("-code")
        .values_list("code", flat=True)
        .first()
    )
    number = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{number:03d}"


def validate_dates(
    start: dt.date | None, golive: dt.date | None, end: dt.date | None
) -> None:
    if start and golive and golive < start:
        raise RuleViolation(
            "DATE", "Il go-live non può precedere l'avvio del progetto.", field="golive_planned_date"
        )
    if golive and end and end < golive:
        raise RuleViolation(
            "DATE", "La fine progetto non può precedere il go-live.", field="end_planned_date"
        )
    if start and end and end < start:
        raise RuleViolation(
            "DATE", "La fine progetto non può precedere l'avvio.", field="end_planned_date"
        )


def resolve_controls(
    catalog_version: CatalogVersion, requested: Iterable[Mapping[str, Any]]
) -> list[tuple[ControlDefinition, bool, str]]:
    """Applicabilità per ogni controllo della versione: default applicabile, NA solo motivato (R7)."""
    definitions = {
        d.pk: d
        for d in catalog_version.definitions.select_related("key").order_by("sort_order")
    }
    chosen: dict[Any, tuple[bool, str]] = {}
    for entry in requested:
        definition = entry["definition"]
        if definition.pk not in definitions:
            raise RuleViolation(
                "R6",
                f"Il controllo {definition.key.code} non appartiene al catalogo {catalog_version.code}.",
                field="controls",
            )
        applicable = bool(entry.get("applicable", True))
        reason = (entry.get("na_reason") or "").strip()
        if not applicable and not reason:
            raise RuleViolation(  # R7
                "R7",
                f"{definition.key.code}: il motivo è obbligatorio per «Non applicabile» (R7).",
                field="controls",
            )
        chosen[definition.pk] = (applicable, reason if not applicable else "")
    return [(d, *chosen.get(pk, (True, ""))) for pk, d in definitions.items()]


@transaction.atomic
def create_project(data: Mapping[str, Any], *, on: dt.date | None = None) -> Project:
    """Crea il progetto censito e la sua prima sessione pianificata."""
    on = on or session_domain.today()
    catalog_version: CatalogVersion = data["catalog_version"]
    if catalog_version.status != CatalogVersion.Status.PUBLISHED:
        raise RuleViolation(
            "R6", "Si può censire solo su una versione di catalogo pubblicata.", field="catalog_version"
        )
    validate_dates(data.get("start_date"), data.get("golive_planned_date"), data.get("end_planned_date"))
    first_check = data.get("first_verification_date")
    if first_check is None or first_check < on:
        raise RuleViolation(  # R3
            "R3",
            "La data della prima verifica è obbligatoria e non può essere passata (R3).",
            field="first_verification_date",
        )
    controls = resolve_controls(catalog_version, data.get("controls", []))

    project: Project | None = None
    for _attempt in range(5):  # due censimenti simultanei potrebbero pescare lo stesso codice
        try:
            with transaction.atomic():
                project = Project.objects.create(
                    code=next_project_code(on.year),
                    demand_id=data.get("demand_id", ""),
                    name=data["name"],
                    description=data.get("description", ""),
                    change_office=data.get("change_office"),
                    pm=data.get("pm"),
                    owner=data["owner"],
                    type=data.get("type", ""),
                    start_date=data.get("start_date"),
                    golive_planned_date=data.get("golive_planned_date"),
                    end_planned_date=data.get("end_planned_date"),
                    distinta_sd_id=data.get("distinta_sd_id"),
                    distinta_sd_url=data.get("distinta_sd_url", ""),
                    subproject_name=data.get("subproject_name", ""),
                    redmine_project_id=data.get("redmine_project_id", ""),
                    status=Project.Status.ATTIVO,
                    lifecycle_phase=LifecyclePhase.ANALISI,
                    catalog_version=catalog_version,
                    managed_in_app=True,
                )
            break
        except IntegrityError:
            continue
    if project is None:  # pragma: no cover - difesa
        raise RuleViolation("R3", "Impossibile assegnare un codice progetto: riprova.")

    project.co_architects.set(data.get("co_architects", []))
    project.suppliers.set(data.get("suppliers", []))
    sync_distinta_cis(project, data.get("distinta_cis"))
    ProjectControl.objects.bulk_create(
        [
            ProjectControl(project=project, definition=d, applicable=applicable, na_reason=reason)
            for d, applicable, reason in controls
        ]
    )
    for link in data.get("links", []):
        ProjectLink.objects.create(project=project, **link)

    session_domain.plan_session(project, first_check, architect=data["owner"], on=on)
    AdminAuditEvent.record(
        "project.created",
        "Project",
        project.pk,
        str(project),
        {"catalog": catalog_version.code, "controls_na": sum(not a for _, a, _ in controls)},
    )
    return project

DISTINTA_DOMAIN_AREA = "Distinta"
_CI_CODE_MAX = 40  # lunghezza di `ApplicationCI.code`
_CI_NAME_MAX = 200  # lunghezza di `ApplicationCI.name`
_HASH_LEN = 6


def distinta_ci_code(distinta_id: int) -> str:
    """Codice anagrafico del CI quando Distinta ne fornisce l'identificativo: `DIST-<id>`."""
    return f"DIST-{distinta_id}"


def generated_ci_code(name: str) -> str:
    """Codice univoco e deterministico per un CI senza id Distinta: `<SLUG>-<hash6>`.

    Lo slug è troncato in modo che il codice stia in 40 caratteri; il suffisso è l'hash del nome
    **intero** normalizzato, così due nomi lunghi con lo stesso prefisso non collidono (il vecchio
    schema usava `name[:40]`, che li faceva coincidere).
    """
    normalized = " ".join(name.split()).casefold()
    digest = hashlib.sha1(normalized.encode("utf-8"), usedforsecurity=False).hexdigest()[:_HASH_LEN]
    slug = slugify(name).upper()[: _CI_CODE_MAX - _HASH_LEN - 1].strip("-") or "CI"
    return f"{slug}-{digest}"


def _parse_distinta_ci(raw: Any) -> tuple[int | None, str]:
    """Normalizza una voce Distinta: stringa (solo nome, formato storico) o `{id, name}`."""
    if isinstance(raw, Mapping):
        name = str(raw.get("name") or "").strip()
        raw_id = raw.get("id")
        try:
            distinta_id = int(raw_id) if raw_id not in (None, "") else None
        except (TypeError, ValueError):
            distinta_id = None
        return (distinta_id if distinta_id and distinta_id > 0 else None), name
    return None, str(raw or "").strip()


def _find_or_create_distinta_ci(distinta_id: int | None, name: str) -> tuple[ApplicationCI, bool]:
    """Risolve un CI Distinta senza mai riusare un CI solo perché ha lo stesso prefisso di nome.

    Ordine: codice `DIST-<id>` → nome esatto (copre i CI creati con il vecchio schema, il cui
    codice era `name[:40]`, e quelli censiti a mano) → codice generato dal nome → creazione.
    """
    name = name[:_CI_NAME_MAX]
    if distinta_id is not None:
        ci = ApplicationCI.objects.filter(code__iexact=distinta_ci_code(distinta_id)).first()
        if ci is not None:
            return ci, False
    ci = (
        ApplicationCI.objects.filter(name__iexact=name).order_by("-active", "code").first()
    )
    if ci is not None:
        return ci, False
    code = distinta_ci_code(distinta_id) if distinta_id is not None else generated_ci_code(name)
    ci = ApplicationCI.objects.filter(code__iexact=code).first()
    if ci is not None:  # codice derivato dal nome/id: stesso CI anche se rinominato a mano
        return ci, False
    return (
        ApplicationCI.objects.create(code=code, name=name, domain_area=DISTINTA_DOMAIN_AREA),
        True,
    )


def sync_distinta_cis(
    project: Project, distinta_cis: Iterable[str | Mapping[str, Any]] | None
) -> dict[str, Any]:
    """Associa al progetto i CI provenienti da Distinta:Next, creandoli in anagrafica se assenti.

    Ogni voce è un nome (formato storico) o `{"id": <id Distinta>, "name": <nome>}`. **Non rimuove
    mai** CI già associati al progetto: quelli presenti in CTRL ma non nell'elenco Distinta sono
    restituiti in `orphans` perché l'utente decida (avviso in UI).

    Restituisce `{"synced": n, "created": n, "orphans": [{id, code, name, from_distinta}]}`.
    Con `distinta_cis=None` (sincronizzazione non richiesta) non fa nulla e non calcola orfani.
    """
    if distinta_cis is None:
        return {"synced": 0, "created": 0, "orphans": []}
    resolved: dict[Any, ApplicationCI] = {}
    created: list[ApplicationCI] = []
    for raw in distinta_cis:
        distinta_id, name = _parse_distinta_ci(raw)
        if not name:
            continue
        ci, is_new = _find_or_create_distinta_ci(distinta_id, name)
        resolved[ci.pk] = ci
        if is_new:
            created.append(ci)
    if resolved:
        project.applications.add(*resolved.values())
    orphans = [
        {
            "id": str(ci.pk),
            "code": ci.code,
            "name": ci.name,
            "from_distinta": ci.domain_area == DISTINTA_DOMAIN_AREA,
        }
        for ci in project.applications.exclude(pk__in=resolved.keys()).order_by("code")
    ]
    result = {"synced": len(resolved), "created": len(created), "orphans": orphans}
    if created or orphans:
        AdminAuditEvent.record(
            "project.distinta_cis_synced",
            "Project",
            project.pk,
            str(project),
            {
                "synced": len(resolved),
                "created": [ci.code for ci in created],
                "orphans": [o["code"] for o in orphans],
            },
        )
    return result


@transaction.atomic
def set_applicability(project: Project, items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """IL-023: modifica l'applicabilità dei controlli dal progetto (NA solo con motivo, R7).

    Vale dalla sessione successiva: le sessioni eseguite (lo storico) non vengono toccate; la
    sessione pianificata, che è la prossima, viene riallineata. Ogni modifica finisce in audit.
    """
    if project.status in (Project.Status.CHIUSO, Project.Status.IN_CHIUSURA):
        raise RuleViolation("R5", "Il progetto è in chiusura o chiuso: l'applicabilità non si modifica.")
    by_definition = {
        pc.definition_id: pc for pc in project.controls.select_related("definition__key")
    }
    changes: list[dict[str, Any]] = []
    touched: list[ProjectControl] = []
    for entry in items:
        definition = entry["definition"]
        control = by_definition.get(definition.pk)
        if control is None:
            raise RuleViolation(
                "R6",
                f"Il controllo {definition.key.code} non appartiene al catalogo del progetto.",
                field="controls",
            )
        applicable = bool(entry.get("applicable", True))
        reason = (entry.get("na_reason") or "").strip() if not applicable else ""
        if not applicable and not reason:
            raise RuleViolation(  # R7
                "R7",
                f"{definition.key.code}: il motivo è obbligatorio per «Non applicabile» (R7).",
                field="controls",
            )
        if control.applicable == applicable and control.na_reason == reason:
            continue
        changes.append(
            {
                "code": definition.key.code,
                "from": control.applicable,
                "to": applicable,
                "reason": reason,
            }
        )
        control.applicable, control.na_reason = applicable, reason
        control.save()
        touched.append(control)
    if not changes:
        return []

    planned = project.sessions.filter(status=VerificationSession.Status.PIANIFICATA).first()
    if planned is not None:  # la sessione aperta è la «prossima»: si riallinea, lo storico no
        baseline = (
            {a.project_control_id: a for a in planned.copied_from.assessments.all()}
            if planned.copied_from_id
            else {}
        )
        for control in touched:
            assessment = planned.assessments.filter(project_control=control).first()
            if assessment is None:
                continue
            if not control.applicable:
                assessment.outcome, assessment.note = Outcome.NON_APPLICABILE, control.na_reason
            else:
                previous = baseline.get(control.pk)
                if previous is not None and previous.outcome != Outcome.NON_APPLICABILE:
                    assessment.outcome, assessment.note = previous.outcome, previous.note
                else:
                    assessment.outcome, assessment.note = Outcome.DA_REVISIONARE, ""
            prev_outcome = baseline[control.pk].outcome if control.pk in baseline else None
            assessment.changed_vs_previous = session_domain.is_changed(prev_outcome, assessment.outcome)
            assessment.save()
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "project.controls_changed",
        "Project",
        project.pk,
        str(project),
        {"changes": changes, "planned_session": planned.seq if planned else None},
    )
    return changes
