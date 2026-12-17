"""Motore KPI Ciclo di Vita E2E (M8.B2): pipeline fasi, scadenze, effort aggregato e carico team.

Separato da `domain/kpi.py` (A1–A17): non altera nessun KPI esistente né il payload snapshot v1.
Tutti gli importi numerici decimali sono restituiti come stringhe (nessun `float`).
Query fisse indipendenti dal numero di progetti (nessun N+1).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import Sum

from assessments.models import TechnicalDebt
from domain import effort as effort_domain
from domain import sessions as session_domain
from lifecycle.models import (
    EffortActivity,
    EffortEntry,
    EffortEstimate,
    RaidItem,
    StandardDerogation,
)
from projects.models import LifecyclePhase, Project

SOON_DAYS = 30


def compute_lifecycle_dashboard(
    *,
    as_of: dt.date | None = None,
    date_from: dt.date | None = None,
    office_id: str | None = None,
    include_team: bool = False,
) -> dict[str, Any]:
    """Calcola la dashboard E2E (pipeline fasi, scadenze multi-origine/RAID/deroghe, effort)."""
    as_of = as_of or session_domain.today()
    date_from = date_from or (as_of - dt.timedelta(days=90))
    soon_limit = as_of + dt.timedelta(days=SOON_DAYS)

    # 1. Progetti non archiviati (perimetro operativo + BOZZA in INTAKE)
    proj_qs = Project.objects.filter(archived=False).select_related("change_office", "owner")
    if office_id:
        proj_qs = proj_qs.filter(change_office_id=office_id)
    projects = list(proj_qs.order_by("code"))
    proj_ids = [p.pk for p in projects]
    proj_by_id = {p.pk: p for p in projects}

    # Pipeline per fase (esclude CHIUSO dalle fasi attive ma mostra anche CHIUSURA come conteggio)
    phase_buckets: dict[str, list[dict[str, Any]]] = {code: [] for code, _ in LifecyclePhase.choices}
    intake_pending = 0
    for p in projects:
        if p.lifecycle_phase == LifecyclePhase.INTAKE and p.triage_status in (
            Project.TriageStatus.DA_VALUTARE,
            Project.TriageStatus.IN_ATTESA,
        ):
            intake_pending += 1
        phase_buckets.setdefault(p.lifecycle_phase, []).append(
            {
                "id": str(p.pk),
                "code": p.code,
                "name": p.name,
                "status": p.status,
                "triage_status": p.triage_status,
                "office": p.change_office.name if p.change_office_id else None,
                "golive_planned_date": p.golive_planned_date.isoformat()
                if p.golive_planned_date
                else None,
            }
        )

    pipeline = [
        {
            "phase": code,
            "label": label,
            "count": len(phase_buckets.get(code, [])),
            "projects": phase_buckets.get(code, []),
        }
        for code, label in LifecyclePhase.choices
    ]

    # 2. Scadenze: Debiti aperti (TUTTE le origini: CONTROL, ADR, DEROGATION, MANUAL)
    open_debts = list(
        TechnicalDebt.objects.filter(
            project_id__in=proj_ids,
            status=TechnicalDebt.Status.APERTO,
        )
        .select_related("project", "control_key", "origin_adr", "origin_derogation", "owner")
        .order_by("due_date", "project__code")
    )
    debts_by_origin: dict[str, int] = dict.fromkeys(TechnicalDebt.OriginKind.values, 0)
    debts_overdue = 0
    debts_soon = 0
    debt_items: list[dict[str, Any]] = []
    for d in open_debts:
        debts_by_origin[d.origin_kind] = debts_by_origin.get(d.origin_kind, 0) + 1
        is_overdue = bool(d.due_date and d.due_date < as_of)
        is_soon = bool(d.due_date and as_of <= d.due_date <= soon_limit)
        if is_overdue:
            debts_overdue += 1
        elif is_soon:
            debts_soon += 1
        if len(debt_items) < 30:
            debt_items.append(
                {
                    "id": str(d.pk),
                    "project_id": str(d.project_id),
                    "project_code": d.project.code,
                    "origin_kind": d.origin_kind,
                    "origin_label": d.origin_label,
                    "severity": d.severity,
                    "description": d.description,
                    "owner": d.owner.full_name if d.owner_id else None,
                    "due_date": d.due_date.isoformat() if d.due_date else None,
                    "overdue": is_overdue,
                }
            )

    # 3. Scadenze: RAID aperti / in corso
    open_raid = list(
        RaidItem.objects.filter(
            project_id__in=proj_ids,
            status__in=[RaidItem.Status.APERTO, RaidItem.Status.IN_CORSO],
        )
        .select_related("project", "owner")
        .order_by("due_date", "project__code")
    )
    raid_by_kind: dict[str, int] = dict.fromkeys(RaidItem.Kind.values, 0)
    raid_overdue = 0
    raid_soon = 0
    raid_items: list[dict[str, Any]] = []
    for r in open_raid:
        raid_by_kind[r.kind] = raid_by_kind.get(r.kind, 0) + 1
        is_overdue = bool(r.due_date and r.due_date < as_of)
        is_soon = bool(r.due_date and as_of <= r.due_date <= soon_limit)
        if is_overdue:
            raid_overdue += 1
        elif is_soon:
            raid_soon += 1
        if len(raid_items) < 30:
            raid_items.append(
                {
                    "id": str(r.pk),
                    "project_id": str(r.project_id),
                    "project_code": r.project.code,
                    "kind": r.kind,
                    "code": r.code,
                    "title": r.title,
                    "severity": r.severity,
                    "status": r.status,
                    "owner": r.owner.full_name if r.owner_id else None,
                    "due_date": r.due_date.isoformat() if r.due_date else None,
                    "overdue": is_overdue,
                }
            )

    # 4. Scadenze: Deroghe attive/richieste con expiry_date
    open_derogations = list(
        StandardDerogation.objects.filter(
            project_id__in=proj_ids,
            status__in=[StandardDerogation.Status.RICHIESTA, StandardDerogation.Status.APPROVATA],
        )
        .select_related("project")
        .order_by("expiry_date", "project__code")
    )
    der_overdue = 0
    der_soon = 0
    der_items: list[dict[str, Any]] = []
    for der in open_derogations:
        is_overdue = bool(der.expiry_date and der.expiry_date < as_of)
        is_soon = bool(der.expiry_date and as_of <= der.expiry_date <= soon_limit)
        if is_overdue:
            der_overdue += 1
        elif is_soon:
            der_soon += 1
        if len(der_items) < 30:
            der_items.append(
                {
                    "id": str(der.pk),
                    "project_id": str(der.project_id),
                    "project_code": der.project.code,
                    "standard_ref": der.standard_ref,
                    "title": der.title,
                    "status": der.status,
                    "expiry_date": der.expiry_date.isoformat() if der.expiry_date else None,
                    "overdue": is_overdue,
                }
            )

    # 5. Effort aggregato per periodo, attività e progetto (safe per effort.view_aggregate)
    est_by_act: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    est_by_proj: dict[Any, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for row in (
        EffortEstimate.objects.filter(project_id__in=proj_ids)
        .values("project_id", "activity")
        .annotate(total=Sum("planned_hours"))
    ):
        val = row["total"] or Decimal("0.00")
        est_by_act[row["activity"]] += val
        est_by_proj[row["project_id"]] += val

    act_by_act: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    act_by_proj: dict[Any, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for row in (
        EffortEntry.objects.filter(
            project_id__in=proj_ids,
            work_date__gte=date_from,
            work_date__lte=as_of,
        )
        .values("project_id", "activity")
        .annotate(total=Sum("hours"))
    ):
        val = row["total"] or Decimal("0.00")
        act_by_act[row["activity"]] += val
        act_by_proj[row["project_id"]] += val

    by_activity = [
        {
            "activity": code,
            "label": label,
            "planned_hours": str(est_by_act.get(code, Decimal("0.00"))),
            "actual_hours": str(act_by_act.get(code, Decimal("0.00"))),
        }
        for code, label in EffortActivity.choices
    ]

    proj_effort_ids = set(est_by_proj) | set(act_by_proj)
    by_project = sorted(
        [
            {
                "project_id": str(pid),
                "project_code": proj_by_id[pid].code,
                "project_name": proj_by_id[pid].name,
                "lifecycle_phase": proj_by_id[pid].lifecycle_phase,
                "planned_hours": str(est_by_proj.get(pid, Decimal("0.00"))),
                "actual_hours": str(act_by_proj.get(pid, Decimal("0.00"))),
            }
            for pid in proj_effort_ids
            if pid in proj_by_id
        ],
        key=lambda r: (Decimal(r["actual_hours"]), Decimal(r["planned_hours"])),
        reverse=True,
    )

    total_planned = sum(est_by_act.values(), Decimal("0.00"))
    total_actual = sum(act_by_act.values(), Decimal("0.00"))

    # 6. Carico team fattuale: SOLO se include_team=True (Lead/Admin, IL-043)
    team_workload = (
        effort_domain.team_workload_summary(date_from=date_from, date_to=as_of)
        if include_team
        else None
    )

    return {
        "applied": {
            "as_of": as_of.isoformat(),
            "from": date_from.isoformat(),
            "office": office_id,
        },
        "summary": {
            "total_projects": len(projects),
            "intake_pending": intake_pending,
            "debts_open_total": len(open_debts),
            "debts_overdue": debts_overdue,
            "raid_open_total": len(open_raid),
            "raid_overdue": raid_overdue,
            "derogations_open_total": len(open_derogations),
            "derogations_overdue": der_overdue,
            "effort_planned_hours": str(total_planned),
            "effort_actual_hours": str(total_actual),
        },
        "pipeline": pipeline,
        "deadlines": {
            "debts": {
                "total": len(open_debts),
                "overdue": debts_overdue,
                "soon_30": debts_soon,
                "by_origin": debts_by_origin,
                "items": debt_items,
            },
            "raid": {
                "total": len(open_raid),
                "overdue": raid_overdue,
                "soon_30": raid_soon,
                "by_kind": raid_by_kind,
                "items": raid_items,
            },
            "derogations": {
                "total": len(open_derogations),
                "overdue": der_overdue,
                "soon_30": der_soon,
                "items": der_items,
            },
        },
        "effort_aggregate": {
            "planned_hours_total": str(total_planned),
            "actual_hours_total": str(total_actual),
            "by_activity": by_activity,
            "by_project": by_project[:30],
        },
        "team_workload": team_workload,
    }
