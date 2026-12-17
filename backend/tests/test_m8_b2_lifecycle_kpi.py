"""M8.B2 · Test Motore KPI Lifecycle (/api/v1/kpi/lifecycle): pipeline, scadenze, effort, IL-043 e query fisse."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from assessments.models import TechnicalDebt
from catalog.models import CatalogVersion
from core import roles
from domain import lifecycle_kpi
from lifecycle.models import (
    ArchitecturalDecision,
    EffortActivity,
    EffortEntry,
    EffortEstimate,
    RaidItem,
    StandardDerogation,
)
from projects.models import LifecyclePhase, Project
from registry.models import Person

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture
def cat(db):
    return CatalogVersion.objects.get(code="2026.1")


def test_kpi_lifecycle_pipeline_scadenze_effort_e_il043(api_as, cat, users, today):
    arch = users[roles.SOLUTION_ARCHITECT]
    owner = Person.objects.create(full_name="Owner Kpi", kind=Person.Kind.PM)

    p1 = Project.objects.create(
        code="SOL-LC-1",
        name="In Intake",
        status=Project.Status.BOZZA,
        lifecycle_phase=LifecyclePhase.INTAKE,
        triage_status=Project.TriageStatus.DA_VALUTARE,
        catalog_version=cat,
    )
    p2 = Project.objects.create(
        code="SOL-LC-2",
        name="In Design",
        owner=arch,
        status=Project.Status.ATTIVO,
        lifecycle_phase=LifecyclePhase.SOLUTION_DESIGN,
        triage_status=Project.TriageStatus.ACCETTATA,
        catalog_version=cat,
    )
    adr = ArchitecturalDecision.objects.create(project=p2, code="ADR-001", title="Scelta API")
    TechnicalDebt.objects.create(
        project=p2,
        origin_kind=TechnicalDebt.OriginKind.ADR,
        origin_adr=adr,
        owner=owner,
        due_date=today - D(days=2),  # scaduto
        description="Debito ADR scaduto",
    )
    RaidItem.objects.create(
        project=p2,
        kind=RaidItem.Kind.RISK,
        code="R-001",
        title="Rischio test",
        due_date=today + D(days=5),
    )
    StandardDerogation.objects.create(
        project=p2,
        standard_ref="STD-01",
        title="Deroga scaduta",
        rationale="Legacy",
        status=StandardDerogation.Status.APPROVATA,
        expiry_date=today - D(days=1),
    )
    EffortEstimate.objects.create(
        project=p2, activity=EffortActivity.DESIGN, planned_hours=Decimal("10.00")
    )
    EffortEntry.objects.create(
        project=p2,
        user=arch,
        work_date=today,
        activity=EffortActivity.DESIGN,
        hours=Decimal("4.50"),
    )

    # Monitoraggio: vede pipeline, scadenze, effort aggregato, MA team_workload è None (IL-043)
    mon_res = api_as(roles.MONITORAGGIO).get(f"{API}/kpi/lifecycle", {"as_of": today.isoformat()})
    assert mon_res.status_code == 200
    body = mon_res.json()
    assert body["summary"]["total_projects"] == 2
    assert body["summary"]["intake_pending"] == 1
    assert body["summary"]["debts_open_total"] == 1
    assert body["summary"]["debts_overdue"] == 1
    assert body["deadlines"]["debts"]["by_origin"]["ADR"] == 1
    assert body["summary"]["raid_open_total"] == 1
    assert body["summary"]["derogations_overdue"] == 1
    assert body["effort_aggregate"]["planned_hours_total"] == "10.00"
    assert body["effort_aggregate"]["actual_hours_total"] == "4.50"
    assert body["team_workload"] is None

    # Architect: anch'esso NON vede team_workload (Correzione #4)
    arch_res = api_as(roles.SOLUTION_ARCHITECT).get(f"{API}/kpi/lifecycle")
    assert arch_res.status_code == 200 and arch_res.json()["team_workload"] is None

    # Lead: vede team_workload fattuale (senza IAA/ranking)
    lead_res = api_as(roles.LEAD_SOLUTION).get(f"{API}/kpi/lifecycle")
    assert lead_res.status_code == 200
    tw = lead_res.json()["team_workload"]
    assert tw is not None
    assert "non una valutazione" in tw["note"]
    assert any(m["hours_period"] == "4.50" for m in tw["members"])
    assert p1.code in [p["code"] for p in lead_res.json()["pipeline"][0]["projects"]]


def test_kpi_lifecycle_query_fisse_indipendenti_dal_numero_progetti(cat, users, today):
    """Verifica assenza di N+1: il numero di query resta costante al crescere dei progetti."""
    arch = users[roles.SOLUTION_ARCHITECT]
    for i in range(2):
        p = Project.objects.create(
            code=f"SOL-Q1-{i}",
            name=f"P{i}",
            owner=arch,
            status=Project.Status.ATTIVO,
            lifecycle_phase=LifecyclePhase.ANALISI,
            catalog_version=cat,
        )
        EffortEntry.objects.create(
            project=p, user=arch, work_date=today, activity=EffortActivity.ANALISI, hours=Decimal("2.00")
        )

    with CaptureQueriesContext(connection) as q_small:
        lifecycle_kpi.compute_lifecycle_dashboard(as_of=today, include_team=False)

    for i in range(2, 12):
        p = Project.objects.create(
            code=f"SOL-Q1-{i}",
            name=f"P{i}",
            owner=arch,
            status=Project.Status.ATTIVO,
            lifecycle_phase=LifecyclePhase.REALIZZAZIONE,
            catalog_version=cat,
        )
        EffortEntry.objects.create(
            project=p, user=arch, work_date=today, activity=EffortActivity.ANALISI, hours=Decimal("1.50")
        )

    with CaptureQueriesContext(connection) as q_large:
        lifecycle_kpi.compute_lifecycle_dashboard(as_of=today, include_team=False)

    assert len(q_large) == len(q_small)
