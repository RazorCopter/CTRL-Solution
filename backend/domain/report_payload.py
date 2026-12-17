"""Assemblatori dei payload dei report (M4 B1): portafoglio e scheda progetto.

Il payload è un JSON **completo e già pronto per il rendering**: il renderer PDF legge solo da qui e non
conosce né il database né le formule. Nessun KPI è ricalcolato: i numeri vengono da `domain.kpi`
(`compute_dashboard` presentato da `domain.kpi_present.present`, funzioni pure `rows_iaa`, `blocking_open`,
`aging_episodes`, ...). Qui si fa solo estrazione, raggruppamento e formattazione dei dati di dettaglio.

Struttura comune: `meta` (periodo, filtri, parametri, versioni, avvertenze) + sezioni specifiche.
`payload["dashboard"]` coincide con il corpo di `GET /kpi/dashboard` (senza `applied`/`options`).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from django.utils import timezone

from assessments.models import (
    ControlAssessment,
    Evidence,
    ProjectClosure,
    TechnicalDebt,
    VerificationSession,
)
from catalog.models import CatalogVersion, ControlDefinition
from domain import closure as closure_domain
from domain import effort as effort_domain
from domain import kpi
from domain.kpi_present import applied_payload, fmt_pct, present
from lifecycle.models import RaidItem
from projects.models import Project, ProjectControl
from reports.canonical import CANONICAL_VERSION, to_jsonable

SCHEMA_VERSION = "2"
GENERATOR_VERSION = "reports-2.0"

ALL_STATUSES = kpi.Filters(statuses=frozenset(Project.Status.values))
TEAM_NOTE = "Carico e presidio: dati fattuali, non una valutazione delle persone."
HISTORICAL_STATE_KEYS = ["next_verification", "board"]  # IL-038: stato alla generazione, non ricostruibile


def person(user: Any) -> dict[str, Any] | None:
    if user is None or not getattr(user, "pk", None):
        return None
    return {"id": user.pk, "username": user.username, "name": user.get_full_name() or user.username}


def params_payload(params: kpi.KpiParams) -> dict[str, Any]:
    return {
        "weight_blocking": int(params.weight_blocking),
        "weight_non_blocking": int(params.weight_non_blocking),
        "readiness_days": params.readiness_days,
        "coverage_days": params.coverage_days,
    }


def catalog_versions_payload(ids: set[Any]) -> list[dict[str, Any]]:
    versions = CatalogVersion.objects.filter(pk__in=ids).order_by("code")
    return [{"code": v.code, "status": v.status, "published_at": v.published_at} for v in versions]


def build_meta(
    kind: str,
    *,
    as_of: dt.date,
    date_from: dt.date,
    preset: str,
    applied: dict[str, Any],
    params: kpi.KpiParams,
    options: dict[str, Any],
    catalog_ids: set[Any],
    generated_at: dt.datetime,
    generated_by: Any,
) -> dict[str, Any]:
    historical = as_of < timezone.localdate(generated_at)
    return {
        "kind": kind,
        "schema_version": SCHEMA_VERSION,
        "generator_version": GENERATOR_VERSION,
        "canonical_version": CANONICAL_VERSION,
        "as_of": as_of,
        "date_from": date_from,
        "preset": preset,
        "generated_at": generated_at,
        "generated_by": person(generated_by),
        "filters": applied,
        "options": options,
        "kpi_params": params_payload(params),
        "catalog_versions": catalog_versions_payload(catalog_ids),
        # IL-038: con as_of passato prossima verifica e Board riflettono lo stato alla generazione
        "historical": historical,
        "state_at_generation": HISTORICAL_STATE_KEYS if historical else [],
    }


# ── Portafoglio ────────────────────────────────────────────────────────────


def _offices_section(dashboard: dict[str, Any], views: list[kpi.View]) -> list[dict[str, Any]]:
    """IAA per ufficio (dal cruscotto) con i BLOCCANTI aperti dell'ufficio (NC/DR distinti)."""
    blocking = {str(k): v for k, v in kpi.blocking_by_group(views, "office").items()}
    empty = {"total": 0, "non_conformi": 0, "da_revisionare": 0}
    return [
        {"id": g["id"], "name": g["name"], "projects": g["projects"], "iaa": g["iaa"], "blocking": blocking.get(g["id"], empty)}
        for g in dashboard["by_office"]
    ]  # fmt: skip


def _team_section(dashboard: dict[str, Any]) -> dict[str, Any]:
    """Solo dati fattuali di carico/presidio, in ordine alfabetico (nessuna graduatoria delle persone)."""
    members = sorted(
        (
            {"id": e["id"], "name": e["name"], "sessions": e["sessions"], "projects": e["projects"], "owned": e["owned"]}
            for e in dashboard["effort"]
        ),
        key=lambda m: m["name"],
    )
    return {"note": TEAM_NOTE, "from": dashboard["from"], "to": dashboard["as_of"], "members": members}


def attention_points(dashboard: dict[str, Any], sections: dict[str, Any]) -> list[dict[str, Any]]:
    """Punti d'attenzione strutturati (chiave, conteggio, progetti): nessun testo, nessuna formula."""
    ranking = dashboard["ranking"]
    candidates = {
        "red_projects": [r["code"] for r in ranking if r["readiness"]["state"] == kpi.ROSSO],
        "blocking_open": sorted({b["project"] for b in dashboard["blocking_detail"]}),
        "debts_overdue": sorted({d["project"] for d in sections["debts_open"] if d["overdue"]}),
        "board_pending": sorted({b["project"] for b in sections["board_pending"]}),
        "without_next_verification": sorted(dashboard["cards"]["coverage"]["without_next_verification"]),
        "without_golive": [p["project"] for p in sections["without_golive"]],
        "without_sessions": sorted(r["code"] for r in ranking if r["last_date"] is None),
    }
    counts = {
        "blocking_open": dashboard["cards"]["blocking"]["total"],
        "debts_overdue": sum(d["overdue"] for d in sections["debts_open"]),
        "board_pending": len(sections["board_pending"]),
    }
    return [
        {"key": key, "count": counts.get(key, len(projects)), "projects": projects}
        for key, projects in candidates.items()
        if projects
    ]


def _project_compact(
    view: kpi.View, row: dict[str, Any], filters: kpi.Filters, as_of: dt.date, debts: list[dict[str, Any]], board: list[dict[str, Any]]
) -> dict[str, Any]:
    """Scheda compatta per l'Appendice A: valori già calcolati dal cruscotto + dettagli di sessione."""
    p = view.project
    blocking = kpi.blocking_open(view.rows)
    series = [{"date": s.date, "iaa": fmt_pct(kpi.view_at(p, s.date, filters).iaa)} for s in p.sessions if s.date <= as_of]
    return {
        **{k: row[k] for k in (
            "id", "code", "name", "status", "office", "architect", "pm", "golive", "readiness", "ricicli",
            "last_date", "next_date", "next_state", "iaa", "iaa_weighted", "completeness",
        )},
        "counts": kpi.counts(view.rows),
        "blocking": {k: blocking[k] for k in ("total", "non_conformi", "da_revisionare")},
        "open_controls": [
            {"code": r.code, "priority": r.priority, "scope": r.scope, "outcome": r.outcome}
            for r in view.rows
            if r.outcome in (kpi.NC, kpi.DR)
        ],
        "debts_open": sum(d["project_id"] == p.id for d in debts),
        "board_pending": sum(b["project_id"] == p.id for b in board),
        "series": series,
    }  # fmt: skip


def _catalogue_section(version_ids: set[Any]) -> list[dict[str, Any]]:
    """Appendice B: catalogo dei controlli delle versioni in uso, congelato nello snapshot (R6)."""
    out = []
    for version in CatalogVersion.objects.filter(pk__in=version_ids).order_by("code"):
        definitions = ControlDefinition.objects.filter(catalog_version=version).select_related("key")
        out.append(
            {
                "version": version.code,
                "status": version.status,
                "controls": [
                    {
                        "code": d.key.code, "title": d.title, "full_text": d.full_text, "scope": d.scope,
                        "priority": d.priority, "procedure_ref": d.procedure_ref, "evidence_required": d.evidence_required,
                    }
                    for d in definitions.order_by("sort_order", "key__code")
                ],
            }
        )  # fmt: skip
    return out


def build_portfolio_payload(
    *,
    as_of: dt.date,
    date_from: dt.date,
    preset: str,
    filters: kpi.Filters,
    params: kpi.KpiParams,
    include_project_appendix: bool,
    generated_at: dt.datetime,
    generated_by: Any,
) -> dict[str, Any]:
    portfolio = kpi.load_portfolio()
    board = kpi.load_board()
    out = kpi.compute_dashboard(portfolio, as_of=as_of, date_from=date_from, filters=filters, params=params, board=board)
    dashboard = present(out)
    views = kpi.perimeter(portfolio, as_of, filters)
    in_perimeter = [v.project for v in views]
    sections: dict[str, Any] = {
        "offices": _offices_section(dashboard, views),
        "debts_open": kpi.debts_open_detail(in_perimeter, as_of),
        "board_pending": kpi.board_pending_detail(in_perimeter, board),
        "without_golive": kpi.without_golive(views),
    }
    version_ids = {p.orm.catalog_version_id for p in in_perimeter}
    ranking = {r["id"]: r for r in dashboard["ranking"]}
    payload = {
        "meta": build_meta(
            "PORTFOLIO", as_of=as_of, date_from=date_from, preset=preset,
            applied=applied_payload(preset, filters, params), params=params,
            options={"include_project_appendix": include_project_appendix}, catalog_ids=version_ids,
            generated_at=generated_at, generated_by=generated_by,
        ),
        "dashboard": dashboard,
        **sections,
        "attention": attention_points(dashboard, sections),
        "team": _team_section(dashboard),
        "catalogue": _catalogue_section(version_ids),
        "projects": (
            sorted(
                (_project_compact(v, ranking[str(v.project.id)], filters, as_of, sections["debts_open"], sections["board_pending"]) for v in views),
                key=lambda p: p["code"],
            )
            if include_project_appendix
            else []
        ),
    }
    return to_jsonable(payload)


# ── Scheda progetto ────────────────────────────────────────────────────────


def _row(a: ControlAssessment) -> kpi.Row:
    d = a.project_control.definition
    return kpi.Row(d.key.code, d.scope, d.priority, a.outcome, a.due_date, d.title)


def _name(user: Any) -> str:
    return (user.get_full_name() or user.username) if user else ""


def _session_payload(s: VerificationSession, assessments: list[ControlAssessment], params: kpi.KpiParams) -> dict[str, Any]:
    rows = [_row(a) for a in assessments]
    draft = s.status != VerificationSession.Status.ESEGUITA
    blocking = kpi.blocking_open(rows)
    # R1: una sessione pianificata (bozza) non produce KPI; restano solo i conteggi degli esiti copiati
    official = lambda value: None if draft else value  # noqa: E731
    return {
        "id": s.pk, "seq": s.seq, "status": s.status, "draft": draft,
        "date": s.reference_date, "planned_date": s.planned_date, "executed_date": s.executed_date,
        "architect": _name(s.architect), "office": s.change_office_snapshot.name if s.change_office_snapshot else "",
        "pm": s.pm_snapshot.full_name if s.pm_snapshot else "", "next_verification_date": s.next_verification_date,
        "summary": s.summary, "copied_from_seq": s.copied_from.seq if s.copied_from else None,
        "counts": kpi.counts(rows), "iaa": official(fmt_pct(kpi.rows_iaa(rows))),
        "iaa_weighted": official(fmt_pct(kpi.rows_iaa_weighted(rows, params))),
        "completeness": official(fmt_pct(kpi.rows_completeness(rows))),
        "blocking": official({k: blocking[k] for k in ("total", "non_conformi", "da_revisionare")}),
        "assessments": [
            {
                "code": a.project_control.definition.key.code, "outcome": a.outcome, "changed": a.changed_vs_previous,
                "note": a.note, "due_date": a.due_date,
                "action_owner": a.action_owner.full_name if a.action_owner else "",
                "debt": (a.technical_debt.external_id or str(a.technical_debt.pk)[:8]) if a.technical_debt else None,
                "board": a.board_escalation.status if a.board_escalation else None,
            }
            for a in assessments
        ],
    }  # fmt: skip


def _closure_section(project: Project) -> dict[str, Any]:
    record = ProjectClosure.objects.filter(project=project).select_related("requested_by", "approved_by").first()
    return {
        "checklist": closure_domain.build_checklist(project),  # stato corrente (IL-038)
        "record": None
        if record is None
        else {
            "status": record.status, "outcome": record.outcome, "requested_by": _name(record.requested_by),
            "requested_at": record.requested_at, "approved_by": _name(record.approved_by),
            "approved_at": record.approved_at, "notes": record.notes, "decision_notes": record.decision_notes,
        },
    }  # fmt: skip


def _lifecycle_section(project: Project, as_of: dt.date) -> dict[str, Any]:
    return {
        "phase": project.lifecycle_phase,
        "triage_status": project.triage_status,
        "transitions": [
            {
                "from_phase": t.from_phase,
                "to_phase": t.to_phase,
                "gate_outcome": t.gate_outcome,
                "date": timezone.localdate(t.transitioned_at),
                "by": _name(t.transitioned_by),
                "notes": t.notes,
            }
            for t in project.phase_transitions.select_related("transitioned_by").order_by(
                "transitioned_at", "created_at"
            )
            if timezone.localdate(t.transitioned_at) <= as_of
        ],
        "gates": [
            {
                "gate_code": g.gate_code,
                "status": g.status,
                "date": timezone.localdate(g.evaluated_at) if g.evaluated_at else None,
                "by": _name(g.evaluated_by),
                "notes": g.notes,
            }
            for g in project.gate_evaluations.select_related("evaluated_by").order_by("gate_code")
        ],
    }


def _deliverables_section(project: Project) -> dict[str, Any]:
    return {
        "designs": [
            {
                "version_label": d.version_label,
                "title": d.title,
                "status": d.status,
                "approved_by": _name(d.approved_by),
                "approved_at": d.approved_at,
            }
            for d in project.solution_designs.select_related("approved_by").order_by("-created_at")
        ],
        "adrs": [
            {
                "code": a.code,
                "title": a.title,
                "status": a.status,
                "decision": a.decision,
                "decided_at": a.decided_at,
            }
            for a in project.adrs.order_by("code")
        ],
        "integrations": [
            {
                "source_system": i.source_system,
                "target_system": i.target_system,
                "protocol": i.protocol,
                "direction": i.direction,
                "status": i.status,
            }
            for i in project.integrations.order_by("source_system", "target_system")
        ],
        "derogations": [
            {
                "standard_ref": r.standard_ref,
                "title": r.title,
                "status": r.status,
                "expiry_date": r.expiry_date,
            }
            for r in project.derogations.order_by("-created_at")
        ],
    }


def _effort_section(project: Project, as_of: dt.date) -> dict[str, Any]:
    """Riepilogo effort aggregato per attività (IL-043: nessun dettaglio per persona)."""
    eff = effort_domain.project_effort_summary(project, date_to=as_of)
    return {
        "note": effort_domain.TEAM_NOTE,
        "planned_hours_total": eff["planned_hours_total"],
        "actual_hours_total": eff["actual_hours_total"],
        "delta_hours_total": eff["delta_hours_total"],
        "by_activity": [
            {
                "activity": row["activity"],
                "label": row["label"],
                "planned_hours": row["planned_hours"],
                "actual_hours": row["actual_hours"],
                "delta_hours": row["delta_hours"],
            }
            for row in eff["by_activity"]
        ],
    }


def build_project_payload(
    project: Project,
    *,
    as_of: dt.date,
    date_from: dt.date,
    params: kpi.KpiParams,
    generated_at: dt.datetime,
    generated_by: Any,
) -> dict[str, Any]:
    project = Project.objects.select_related(
        "change_office", "pm", "owner", "sponsor", "catalog_version"
    ).get(pk=project.pk)
    portfolio = kpi.load_portfolio([project.pk])
    board = kpi.load_board([project.pk])
    pd = portfolio[0]
    out = kpi.compute_dashboard(portfolio, as_of=as_of, date_from=date_from, filters=ALL_STATUSES, params=params, board=board)
    dashboard = present(out)

    # sessioni: eseguite fino a as_of + pianificate (bozze); le annullate e le eseguite dopo as_of restano fuori
    all_sessions = list(
        project.sessions.select_related("architect", "change_office_snapshot", "pm_snapshot", "copied_from").order_by("seq")
    )
    included = [
        s for s in all_sessions
        if s.status == VerificationSession.Status.PIANIFICATA
        or (s.status == VerificationSession.Status.ESEGUITA and s.executed_date <= as_of)
    ]  # fmt: skip
    by_session: dict[Any, list[ControlAssessment]] = {s.pk: [] for s in included}
    for a in ControlAssessment.objects.filter(session__in=included).select_related(
        "project_control__definition__key", "action_owner", "technical_debt", "board_escalation"
    ).order_by("project_control__definition__sort_order", "project_control__definition__key__code"):
        by_session[a.session_id].append(a)
    sessions = [_session_payload(s, by_session[s.pk], params) for s in included]

    controls = [
        {
            "code": c.definition.key.code, "title": c.definition.title, "scope": c.definition.scope,
            "priority": c.definition.priority, "evidence_required": c.definition.evidence_required,
            "applicable": c.applicable, "na_reason": c.na_reason,
        }
        for c in ProjectControl.objects.filter(project=project).select_related("definition__key").order_by(
            "definition__sort_order", "definition__key__code"
        )
    ]  # fmt: skip

    executed = [s for s in sessions if not s["draft"]]
    last = executed[-1] if executed else None
    episodes = kpi.aging_episodes(pd, as_of)
    open_age = {e["control"]: e["days"] for e in episodes if e["open"]}
    debts = kpi.debts_open_detail(portfolio, as_of)
    debt_by_control = {d["control"]: d for d in debts}
    board_by_control = {b.control_key.code: b for b in project.board_decisions.select_related("control_key")}
    priority = {c["code"]: c for c in controls}
    open_points = [
        {
            "code": a["code"], "title": priority[a["code"]]["title"], "priority": priority[a["code"]]["priority"],
            "scope": priority[a["code"]]["scope"], "outcome": a["outcome"], "note": a["note"], "due_date": a["due_date"],
            "action_owner": a["action_owner"], "aging_days": open_age.get(a["code"]),
            "debt": debt_by_control.get(a["code"]),
            "board": board_by_control[a["code"]].status if a["code"] in board_by_control else None,
        }
        for a in (last["assessments"] if last else [])
        if a["outcome"] in (kpi.NC, kpi.DR) and a["code"] in priority
    ]  # fmt: skip

    cutoff = as_of
    evidences = [
        {
            "session_seq": e.assessment.session.seq, "code": e.assessment.project_control.definition.key.code,
            "kind": e.kind, "title": e.title, "url": e.url, "file_name": Path(e.file.name).name if e.file else "",
            "uploaded_by": _name(e.uploaded_by), "created": timezone.localdate(e.created_at),
        }
        for e in Evidence.objects.filter(assessment__session__in=included)
        .select_related("assessment__session", "assessment__project_control__definition__key", "uploaded_by")
        .order_by("assessment__session__seq", "assessment__project_control__definition__sort_order", "created_at")
        if timezone.localdate(e.created_at) <= cutoff
    ]  # fmt: skip

    info = {
        "id": project.pk, "code": project.code, "name": project.name, "description": project.description,
        "status": project.status, "lifecycle_phase": project.lifecycle_phase,
        "triage_status": project.triage_status, "type": project.type, "demand_id": project.demand_id,
        "office": project.change_office.name if project.change_office else "",
        "pm": project.pm.full_name if project.pm else "", "owner": _name(project.owner),
        "sponsor": project.sponsor.full_name if project.sponsor else "",
        "co_architects": sorted(_name(u) for u in project.co_architects.all()),
        "suppliers": sorted(s.name for s in project.suppliers.all()),
        "start_date": project.start_date, "golive_planned_date": project.golive_planned_date,
        "end_planned_date": project.end_planned_date, "catalog_version": project.catalog_version.code,
        "links": [{"kind": link.kind, "label": link.label, "url": link.url} for link in project.links.all()],
    }  # fmt: skip
    stakeholders = [
        {"person": s.person.full_name, "role": s.role, "notes": s.notes}
        for s in project.stakeholders.select_related("person").order_by("role", "person__full_name")
    ]
    applications = [
        {"code": a.code, "name": a.name, "domain_area": a.domain_area, "criticality": a.criticality}
        for a in project.applications.order_by("code")
    ]
    raid_open = [
        {
            "kind": r.kind,
            "code": r.code,
            "title": r.title,
            "severity": r.severity,
            "status": r.status,
            "owner": r.owner.full_name if r.owner else "",
            "due_date": r.due_date,
            "overdue": bool(r.due_date and r.due_date < as_of),
        }
        for r in project.raid_items.filter(
            status__in=[RaidItem.Status.APERTO, RaidItem.Status.IN_CORSO]
        )
        .select_related("owner")
        .order_by("kind", "code")
    ]
    debts_extended = [
        {
            "origin_kind": d.origin_kind,
            "origin_label": d.origin_label,
            "external_id": d.external_id,
            "category": d.category,
            "severity": d.severity,
            "owner": d.owner.full_name if d.owner else "",
            "due_date": d.due_date,
            "overdue": bool(d.due_date and d.due_date < as_of),
            "description": d.description,
        }
        for d in TechnicalDebt.objects.filter(
            project=project, status=TechnicalDebt.Status.APERTO
        )
        .exclude(origin_kind=TechnicalDebt.OriginKind.CONTROL)
        .select_related("owner", "origin_adr", "origin_derogation")
        .order_by("origin_kind", "created_at")
    ]
    payload = {
        "meta": build_meta(
            "PROJECT", as_of=as_of, date_from=date_from, preset="custom",
            applied=applied_payload("custom", ALL_STATUSES, params), params=params, options={},
            catalog_ids={project.catalog_version_id}, generated_at=generated_at, generated_by=generated_by,
        ),
        "dashboard": dashboard,
        "project": info,
        "lifecycle": _lifecycle_section(project, as_of),
        "stakeholders": stakeholders,
        "applications": applications,
        "controls": controls,
        "sessions": sessions,
        "open_points": open_points,
        "debts_open": debts,
        "debts_extended": debts_extended,
        "board": [
            {
                "code": b.control_key.code, "status": b.status, "decision_date": b.decision_date,
                "reference": b.reference, "notes": b.notes, "requested": timezone.localdate(b.created_at),
            }
            for b in sorted(board_by_control.values(), key=lambda b: b.control_key.code)
        ],  # stato corrente (IL-038)
        "aging": sorted(episodes, key=lambda e: (e["start"], e["control"])),
        "deliverables": _deliverables_section(project),
        "raid_open": raid_open,
        "effort_summary": _effort_section(project, as_of),
        "evidences": evidences,
        "closure": _closure_section(project),
        "sessions_after_as_of": sum(
            s.status == VerificationSession.Status.ESEGUITA and s.executed_date > as_of for s in all_sessions
        ),
    }
    return to_jsonable(payload)
