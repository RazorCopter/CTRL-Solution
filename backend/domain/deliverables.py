"""Dominio Deliverable Architetturali (M7.B1): Solution Design, ADR, Integrazioni e Deroghe."""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import sessions as session_domain
from lifecycle.models import SolutionDesign, StandardDerogation
from projects.models import Project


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
