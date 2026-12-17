"""Timeline cronologica unificata del progetto (M7.B3).

Correzione #3: utilizza esclusivamente una whitelist esplicita di azioni legate al progetto.
Gli eventi amministrativi (`auth.*`, `user.*`, `role.*`, `backup.*`, `import.*`, `kpi.*`,
`system.*`) non vengono MAI esposti nella timeline.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.db.models import Q
from django.utils import timezone

from core.models import AdminAuditEvent
from projects.models import Project

#: Whitelist esplicita delle azioni di `AdminAuditEvent` ammesse nella timeline progetto.
TIMELINE_ACTION_WHITELIST: frozenset[str] = frozenset(
    {
        "intake.submitted",
        "intake.triaged",
        "intake.accepted",
        "lifecycle.phase_changed",
        "lifecycle.phase_reverted",
        "lifecycle.bulk_phase_corrected",
        "gate.overridden",
        "project.created",
        "project.reassigned",
        "project.controls_changed",
        "project.stakeholder_added",
        "project.stakeholder_removed",
        "project.reopened",
        "session.executed",
        "session.cancelled",
        "debt.created",
        "debt.updated",
        "debt.closed",
        "debt.deleted",
        "board.escalated",
        "board.decision_changed",
        "closure.requested",
        "closure.approved",
        "closure.rejected",
        "closure.closed",
        "deliverable.design_created",
        "deliverable.design_approved",
        "deliverable.design_rejected",
        "deliverable.adr_created",
        "deliverable.adr_updated",
        "deliverable.derogation_created",
        "deliverable.derogation_decided",
        "raid.created",
        "raid.updated",
        "minute.created",
    }
)


def _user_label(user: Any) -> str | None:
    if user is None:
        return None
    return user.get_full_name() or user.username


def _to_dt(value: dt.date | dt.datetime | None) -> dt.datetime:
    if value is None:
        return timezone.now()
    if isinstance(value, dt.datetime):
        return value if timezone.is_aware(value) else timezone.make_aware(value)
    return timezone.make_aware(dt.datetime.combine(value, dt.time.min))


def _event(
    *,
    event_id: str,
    category: str,
    title: str,
    detail: str,
    occurred_at: dt.datetime,
    actor: str | None = None,
    badge: str = "",
) -> dict[str, Any]:
    return {
        "id": event_id,
        "category": category,
        "title": title,
        "detail": detail,
        "occurred_at": occurred_at.isoformat(),
        "actor": actor,
        "badge": badge,
    }


def build_project_timeline(project: Project, *, limit: int = 100) -> list[dict[str, Any]]:
    """Costruisce il feed cronologico unificato del progetto (più recente per primo)."""
    events: list[dict[str, Any]] = []

    # 1. Transizioni di fase
    for tr in project.phase_transitions.select_related("transitioned_by"):
        origin = tr.from_phase or "INIT"
        events.append(
            _event(
                event_id=f"phase-{tr.pk}",
                category="FASE",
                title=f"Fase: {origin} → {tr.to_phase}",
                detail=tr.notes or tr.get_gate_outcome_display(),
                occurred_at=tr.transitioned_at,
                actor=_user_label(tr.transitioned_by),
                badge=tr.gate_outcome,
            )
        )

    # 2. Assegnazioni
    for ass in project.assignment_history.select_related(
        "previous_owner", "new_owner", "changed_by"
    ):
        prev_name = _user_label(ass.previous_owner) or "–"
        new_name = _user_label(ass.new_owner) or "–"
        events.append(
            _event(
                event_id=f"assign-{ass.pk}",
                category="ASSEGNAZIONE",
                title=f"Assegnazione: {prev_name} → {new_name}",
                detail=ass.reason,
                occurred_at=ass.changed_at,
                actor=_user_label(ass.changed_by),
            )
        )

    # 3. Sessioni di verifica
    for sess in project.sessions.select_related("architect"):
        events.append(
            _event(
                event_id=f"session-{sess.pk}",
                category="CONTROLLO",
                title=f"Sessione #{sess.seq} ({sess.get_status_display()})",
                detail=sess.summary or f"Fase: {sess.lifecycle_phase or '–'}",
                occurred_at=_to_dt(sess.executed_date or sess.planned_date or sess.created_at),
                actor=_user_label(sess.architect),
                badge=sess.status,
            )
        )

    # 4. Debiti tecnici
    for debt in project.debts.select_related("control_key", "origin_adr", "origin_derogation", "owner"):
        events.append(
            _event(
                event_id=f"debt-{debt.pk}",
                category="DEBITO",
                title=f"Debito {debt.origin_label} ({debt.get_status_display()})",
                detail=debt.description or debt.remediation_plan,
                occurred_at=debt.closed_at or debt.created_at,
                actor=debt.owner.full_name if debt.owner else None,
                badge=debt.origin_kind,
            )
        )

    # 5. Board
    for bd in project.board_decisions.select_related("control_key"):
        events.append(
            _event(
                event_id=f"board-{bd.pk}",
                category="BOARD",
                title=f"Board {bd.control_key.code}: {bd.get_status_display()}",
                detail=bd.notes or bd.reference,
                occurred_at=_to_dt(bd.decision_date or bd.created_at),
                badge=bd.status,
            )
        )

    # 6. Deliverable (Solution Design, ADR, Deroghe)
    for sd_obj in project.solution_designs.select_related("approved_by"):
        events.append(
            _event(
                event_id=f"design-{sd_obj.pk}",
                category="DELIVERABLE",
                title=f"Solution Design {sd_obj.version_label}: {sd_obj.title}",
                detail=sd_obj.notes,
                occurred_at=sd_obj.approved_at or sd_obj.created_at,
                actor=_user_label(sd_obj.approved_by),
                badge=sd_obj.status,
            )
        )
    for adr in project.adrs.select_related("decided_by"):
        events.append(
            _event(
                event_id=f"adr-{adr.pk}",
                category="ADR",
                title=f"{adr.code}: {adr.title}",
                detail=adr.decision or adr.context,
                occurred_at=_to_dt(adr.decided_at or adr.created_at),
                actor=_user_label(adr.decided_by),
                badge=adr.status,
            )
        )
    for der in project.derogations.all():
        events.append(
            _event(
                event_id=f"der-{der.pk}",
                category="DEROGA",
                title=f"Deroga {der.standard_ref}: {der.title}",
                detail=der.rationale,
                occurred_at=der.created_at,
                badge=der.status,
            )
        )

    # 7. RAID & Verbali
    for item in project.raid_items.select_related("owner"):
        events.append(
            _event(
                event_id=f"raid-{item.pk}",
                category="RAID",
                title=f"[{item.get_kind_display()}] {item.code}: {item.title}",
                detail=item.description or item.mitigation_plan,
                occurred_at=item.created_at,
                actor=item.owner.full_name if item.owner else None,
                badge=item.status,
            )
        )
    for minute in project.minutes.all():
        events.append(
            _event(
                event_id=f"minute-{minute.pk}",
                category="VERBALE",
                title=f"Verbale: {minute.title}",
                detail=minute.summary,
                occurred_at=_to_dt(minute.meeting_date),
            )
        )

    # 8. Audit applicativo filtrato RIGOROSAMENTE con whitelist (correzione #3)
    audit_qs = AdminAuditEvent.objects.filter(
        action__in=TIMELINE_ACTION_WHITELIST
    ).filter(
        Q(target_id=str(project.pk)) | Q(details__project=project.code)
    )[:limit]
    for ev in audit_qs:
        events.append(
            _event(
                event_id=f"audit-{ev.pk}",
                category="AUDIT",
                title=ev.action,
                detail=str(ev.details.get("reason") or ev.details.get("notes") or ev.target_label),
                occurred_at=ev.created_at,
                actor=ev.actor_username or None,
                badge=ev.target_type,
            )
        )

    events.sort(key=lambda e: e["occurred_at"], reverse=True)
    return events[:limit]
