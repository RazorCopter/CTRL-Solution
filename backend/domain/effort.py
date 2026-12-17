"""Dominio Effort del Solution (M8.B1, R13, IL-043).

Regole implementate:
* **R13**: `0 < hours <= 24` per singolo consuntivo; progetto `CHIUSO` non modificabile.
* **IL-043**: i dati sulle persone servono a misurare **carico e presidio, non a valutare**.
  Nessun ranking, punteggio o confronto qualitativo tra persone.
* **Correzione #4**:
  - `effort.view_aggregate` espone solo aggregati per progetto e attività;
  - `effort.view_team` espone il dettaglio ore/carico per persona (solo Lead e Admin).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum

from core import roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import sessions as session_domain
from lifecycle.models import EffortActivity, EffortEntry, EffortEstimate
from projects.models import Project

User = get_user_model()
TEAM_NOTE = "Carico e presidio: dati fattuali di effort, non una valutazione delle persone (IL-043)."


def _ensure_not_closed(project: Project) -> None:
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation(
            "R13", "Il progetto è chiuso: stime e consuntivi non sono modificabili.", field="project"
        )


def _validate_hours(hours: Decimal) -> Decimal:
    if hours <= Decimal("0.00") or hours > Decimal("24.00"):
        raise RuleViolation(
            "R13", "Le ore devono essere comprese tra 0,01 e 24,00 (R13).", field="hours"
        )
    return hours


@transaction.atomic
def log_effort(
    project: Project,
    user: Any,
    *,
    work_date: dt.date,
    activity: str,
    hours: Decimal,
    notes: str = "",
) -> EffortEntry:
    _ensure_not_closed(project)
    _validate_hours(hours)
    if activity not in EffortActivity.values:
        raise RuleViolation("R13", f"Attività non valida: {activity}.", field="activity")
    entry = EffortEntry.objects.create(
        project=project,
        user=user,
        work_date=work_date,
        activity=activity,
        hours=hours,
        notes=(notes or "").strip(),
    )
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "effort.logged",
        "EffortEntry",
        entry.pk,
        str(entry),
        {
            "project": project.code,
            "activity": activity,
            "hours": str(hours),
            "work_date": work_date.isoformat(),
        },
        actor=user,
    )
    return entry


@transaction.atomic
def update_effort_entry(
    entry: EffortEntry, user: Any, changes: dict[str, Any]
) -> EffortEntry:
    _ensure_not_closed(entry.project)
    if "hours" in changes:
        _validate_hours(changes["hours"])
    if "activity" in changes and changes["activity"] not in EffortActivity.values:
        raise RuleViolation(
            "R13", f"Attività non valida: {changes['activity']}.", field="activity"
        )
    for field in ("work_date", "activity", "hours", "notes"):
        if field in changes:
            val = changes[field].strip() if field == "notes" and changes[field] else changes[field]
            setattr(entry, field, val)
    entry.save()
    session_domain.mark_managed(entry.project)
    AdminAuditEvent.record(
        "effort.updated",
        "EffortEntry",
        entry.pk,
        str(entry),
        {"project": entry.project.code},
        actor=user,
    )
    return entry


@transaction.atomic
def delete_effort_entry(entry: EffortEntry, user: Any) -> None:
    _ensure_not_closed(entry.project)
    project = entry.project
    entry_id = entry.pk
    label = str(entry)
    entry.delete()
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "effort.deleted",
        "EffortEntry",
        entry_id,
        label,
        {"project": project.code},
        actor=user,
    )


@transaction.atomic
def upsert_effort_estimate(
    project: Project,
    user: Any,
    *,
    activity: str,
    planned_hours: Decimal,
    notes: str = "",
) -> EffortEstimate:
    _ensure_not_closed(project)
    if activity not in EffortActivity.values:
        raise RuleViolation("R13", f"Attività non valida: {activity}.", field="activity")
    if planned_hours < Decimal("0.00"):
        raise RuleViolation(
            "R13", "La stima pianificata non può essere negativa.", field="planned_hours"
        )
    estimate, _ = EffortEstimate.objects.update_or_create(
        project=project,
        activity=activity,
        defaults={"planned_hours": planned_hours, "notes": (notes or "").strip()},
    )
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "effort.estimate_updated",
        "EffortEstimate",
        estimate.pk,
        str(estimate),
        {"project": project.code, "activity": activity, "planned_hours": str(planned_hours)},
        actor=user,
    )
    return estimate


def project_effort_summary(
    project: Project,
    *,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
) -> dict[str, Any]:
    """Aggregato effort per progetto e attività (safe per `effort.view_aggregate`, nessun dettaglio persona)."""
    estimates = {e.activity: e for e in project.effort_estimates.all()}
    entries_qs = project.effort_entries.all()
    if date_from is not None:
        entries_qs = entries_qs.filter(work_date__gte=date_from)
    if date_to is not None:
        entries_qs = entries_qs.filter(work_date__lte=date_to)

    actuals_by_act: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for row in entries_qs.values("activity").annotate(total=Sum("hours")):
        actuals_by_act[row["activity"]] = row["total"] or Decimal("0.00")

    by_activity: list[dict[str, Any]] = []
    total_planned = Decimal("0.00")
    total_actual = Decimal("0.00")
    for code, label in EffortActivity.choices:
        est = estimates.get(code)
        planned = est.planned_hours if est else Decimal("0.00")
        actual = actuals_by_act.get(code, Decimal("0.00"))
        delta = actual - planned
        total_planned += planned
        total_actual += actual
        by_activity.append(
            {
                "activity": code,
                "label": label,
                "planned_hours": str(planned),
                "actual_hours": str(actual),
                "delta_hours": str(delta),
                "notes": est.notes if est else "",
                "estimate_version": est.version if est else None,
            }
        )

    return {
        "project_id": str(project.pk),
        "project_code": project.code,
        "planned_hours_total": str(total_planned),
        "actual_hours_total": str(total_actual),
        "delta_hours_total": str(total_actual - total_planned),
        "by_activity": by_activity,
    }


def team_workload_summary(
    *,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
) -> dict[str, Any]:
    """Carico fattuale per persona in ordine alfabetico (SOLO `effort.view_team`, IL-043)."""
    architect_users = (
        User.objects.filter(
            is_active=True,
            groups__name__in=[roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION],
        )
        .distinct()
        .order_by("first_name", "last_name", "username")
    )

    entries_qs = EffortEntry.objects.select_related("project")
    if date_from is not None:
        entries_qs = entries_qs.filter(work_date__gte=date_from)
    if date_to is not None:
        entries_qs = entries_qs.filter(work_date__lte=date_to)

    hours_by_user: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    projects_logged_by_user: dict[int, set[Any]] = defaultdict(set)
    for row in entries_qs.values("user_id", "project_id").annotate(total=Sum("hours")):
        hours_by_user[row["user_id"]] += row["total"] or Decimal("0.00")
        projects_logged_by_user[row["user_id"]].add(row["project_id"])

    active_projects = list(
        Project.objects.filter(
            archived=False,
            status__in=[Project.Status.ATTIVO, Project.Status.IN_CHIUSURA, Project.Status.SOSPESO],
        )
        .prefetch_related("co_architects")
        .only("id", "owner_id", "lifecycle_phase")
    )

    owned_by_user: dict[int, int] = defaultdict(int)
    presidio_by_user: dict[int, set[Any]] = defaultdict(set)
    for p in active_projects:
        if p.owner_id:
            owned_by_user[p.owner_id] += 1
            presidio_by_user[p.owner_id].add(p.pk)
        for co in p.co_architects.all():
            presidio_by_user[co.pk].add(p.pk)

    members = [
        {
            "user_id": u.pk,
            "username": u.username,
            "name": u.get_full_name() or u.username,
            "hours_period": str(hours_by_user.get(u.pk, Decimal("0.00"))),
            "projects_logged": len(projects_logged_by_user.get(u.pk, set())),
            "projects_owned": owned_by_user.get(u.pk, 0),
            "projects_assigned": len(presidio_by_user.get(u.pk, set())),
        }
        for u in architect_users
    ]
    members.sort(key=lambda m: (m["name"].lower(), m["username"]))

    return {
        "note": TEAM_NOTE,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
        "members": members,
    }
