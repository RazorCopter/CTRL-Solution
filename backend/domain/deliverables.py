"""Dominio Deliverable Architetturali (M7.B1): Solution Design, ADR, Integrazioni e Deroghe."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

from django.db import transaction
from django.utils import timezone

from core import capabilities
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import sessions as session_domain
from lifecycle.models import ArchitecturalDecision, SolutionDesign, StandardDerogation
from projects.models import Project

# Campi del Solution Design la cui modifica invalida un'approvazione già concessa (M12 · Task 3).
DESIGN_APPROVAL_GUARDED_FIELDS: tuple[str, ...] = ("title", "version_label", "document_url", "file")
# Stati ADR che rappresentano una decisione e richiedono la capability di approvazione.
ADR_DECISION_STATUSES: frozenset[str] = frozenset(
    {ArchitecturalDecision.Status.ACCETTATA, ArchitecturalDecision.Status.RESPINTA}
)


def _ensure_not_closed(project: Project) -> None:
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation(
            "R5", "Il progetto è chiuso: i deliverable non sono modificabili.", field="project"
        )


def next_adr_code(project: Project) -> str:
    last = (
        project.adrs.filter(code__startswith="ADR-")
        .order_by("-code")
        .values_list("code", flat=True)
        .first()
    )
    if last:
        try:
            num = int(last.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            num = project.adrs.count() + 1
    else:
        num = 1
    return f"ADR-{num:03d}"


@transaction.atomic
def approve_solution_design(
    design: SolutionDesign, user: Any, *, approve: bool, notes: str = ""
) -> SolutionDesign:
    _ensure_not_closed(design.project)
    cleaned_notes = (notes or "").strip()
    if not approve and len(cleaned_notes) < 5:
        raise RuleViolation(
            "DELIV", "Indica il motivo del rifiuto (almeno 5 caratteri).", field="notes"
        )
    if approve:
        design.status = SolutionDesign.Status.APPROVATO
        design.approved_by = user
        design.approved_at = timezone.now()
    else:
        design.status = SolutionDesign.Status.BOZZA
        design.approved_by = None
        design.approved_at = None
    if cleaned_notes:
        design.notes = cleaned_notes
    design.save()
    session_domain.mark_managed(design.project)
    AdminAuditEvent.record(
        "deliverable.design_approved" if approve else "deliverable.design_rejected",
        "SolutionDesign",
        design.pk,
        str(design),
        {"project": design.project.code, "notes": cleaned_notes},
        actor=user,
    )
    return design


@transaction.atomic
def update_solution_design(design: SolutionDesign, data: Mapping[str, Any], user: Any) -> SolutionDesign:
    """Aggiorna un Solution Design preservando l'integrità dell'approvazione (M12 · Task 3).

    Se il documento è `APPROVATO` e cambia titolo, versione, URL o file, l'approvazione decade:
    `status=IN_REVIEW`, `approved_by/at` azzerati e audit `deliverable.approval_reset`.
    La sola modifica delle `notes` non invalida l'approvazione.
    """
    _ensure_not_closed(design.project)
    was_approved = design.status == SolutionDesign.Status.APPROVATO
    previous_approver = design.approved_by
    changed: list[str] = []
    for field in DESIGN_APPROVAL_GUARDED_FIELDS:
        if field not in data:
            continue
        new_value = data[field]
        if field == "file":
            if new_value:  # un nuovo upload sostituisce sempre il file precedente
                changed.append(field)
        elif new_value != getattr(design, field):
            changed.append(field)
    for field, value in data.items():
        setattr(design, field, value)
    reset = was_approved and bool(changed)
    if reset:
        design.status = SolutionDesign.Status.IN_REVIEW
        design.approved_by = None
        design.approved_at = None
    design.save()
    if reset:
        AdminAuditEvent.record(
            "deliverable.approval_reset",
            "SolutionDesign",
            design.pk,
            str(design),
            {
                "project": design.project.code,
                "changed_fields": changed,
                "previous_approved_by": _user_label(previous_approver),
            },
            actor=user,
        )
    return design


def _user_label(user: Any) -> str | None:
    if user is None:
        return None
    return user.get_full_name() or user.get_username()


def resolve_adr_status(user: Any, *, current: str | None, requested: str | None) -> dict[str, Any]:
    """Valida il cambio di stato di una ADR e restituisce i campi da persistere (M12 · Task 3).

    `ACCETTATA`/`RESPINTA` sono decisioni: richiedono la capability di approvazione dei
    deliverable (`deliverables.approve`, la stessa del Solution Design). Chi gestisce soltanto i
    deliverable (Solution Architect) può impostare `PROPOSTA`/`SUPERATA`.
    """
    if requested is None or requested == current:
        return {}
    Status = ArchitecturalDecision.Status
    if requested in ADR_DECISION_STATUSES:
        if not capabilities.has_capability(user, capabilities.DELIVERABLES_APPROVE):
            raise RuleViolation(
                "DELIV",
                "Solo chi approva i deliverable (Lead Solution/Admin) può accettare o respingere una ADR.",
                field="status",
            )
        return {"status": requested, "decided_by": user, "decided_at": session_domain.today()}
    if requested == Status.PROPOSTA:
        return {"status": requested, "decided_by": None, "decided_at": None}
    if requested == Status.SUPERATA:
        return {"status": requested}
    raise RuleViolation("DELIV", f"Stato ADR non valido: {requested}.", field="status")


def derogation_is_expired(derogation: StandardDerogation, *, on: dt.date | None = None) -> bool:
    """Una deroga APPROVATA con scadenza passata è considerata scaduta (calcolo lazy, nessun job)."""
    on = on or session_domain.today()
    return (
        derogation.status == StandardDerogation.Status.APPROVATA
        and derogation.expiry_date is not None
        and derogation.expiry_date < on
    )


def derogation_effective_status(derogation: StandardDerogation, *, on: dt.date | None = None) -> str:
    if derogation_is_expired(derogation, on=on):
        return StandardDerogation.Status.SCADUTA
    return derogation.status


@transaction.atomic
def decide_derogation(
    derogation: StandardDerogation, user: Any, *, status: str, notes: str = ""
) -> StandardDerogation:
    _ensure_not_closed(derogation.project)
    allowed = {
        StandardDerogation.Status.APPROVATA,
        StandardDerogation.Status.RESPINTA,
        StandardDerogation.Status.RIENTRATA,
        StandardDerogation.Status.SCADUTA,
    }
    if status not in allowed:
        raise RuleViolation("DELIV", f"Stato deroga non valido: {status}.", field="status")
    cleaned_notes = (notes or "").strip()
    if status == StandardDerogation.Status.RESPINTA and len(cleaned_notes) < 5:
        raise RuleViolation(
            "DELIV", "Indica il motivo del rifiuto (almeno 5 caratteri).", field="notes"
        )
    derogation.status = status
    if cleaned_notes:
        derogation.risk_mitigation = (
            f"{derogation.risk_mitigation}\n[Decisione] {cleaned_notes}".strip()
            if derogation.risk_mitigation
            else f"[Decisione] {cleaned_notes}"
        )
    derogation.save()
    session_domain.mark_managed(derogation.project)
    AdminAuditEvent.record(
        "deliverable.derogation_decided",
        "StandardDerogation",
        derogation.pk,
        str(derogation),
        {"project": derogation.project.code, "status": status, "notes": cleaned_notes},
        actor=user,
    )
    return derogation


def mark_deliverable_change(project: Project, action: str, obj: Any, user: Any) -> None:
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        action,
        type(obj).__name__,
        obj.pk,
        str(obj),
        {"project": project.code},
        actor=user,
    )
