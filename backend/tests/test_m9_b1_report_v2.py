"""M9.B1 · Report PDF v2 (schema_version="2"): sezioni E2E, invarianza M3/v1, IL-043, 0 query e retrocompatibilità v1."""

from __future__ import annotations

import datetime as dt
import io
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from pypdf import PdfReader

from assessments.models import TechnicalDebt
from catalog.models import ControlKey
from core import roles
from domain import census, effort, governance, lifecycle, reports
from lifecycle.models import (
    ArchitecturalDecision,
    EffortActivity,
    ProjectIntegration,
    RaidItem,
    SolutionDesign,
    StandardDerogation,
)
from projects.models import LifecyclePhase, ProjectStakeholder
from registry.models import ApplicationCI, Person
from reports import render as pdf_render
from reports.canonical import payload_sha256
from reports.models import ReportSnapshot

pytestmark = pytest.mark.django_db
D = dt.timedelta


def _assert_no_floats(obj: Any, path: str = "root") -> None:
    assert not isinstance(obj, float), f"Float vietato nello snapshot canonico a {path}: {obj!r}"
    if isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_floats(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_no_floats(v, f"{path}[{i}]")


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@pytest.fixture
def rich_project(census_data, today, users):
    lead = users[roles.LEAD_SOLUTION]
    arch = users[roles.SOLUTION_ARCHITECT]
    sponsor = Person.objects.create(full_name="Sponsor E2E", kind="ALTRO")
    sec_person = Person.objects.create(full_name="Referente Security", kind="ALTRO")
    ci = ApplicationCI.objects.create(
        code="APP-CORE-01", name="Core Banking API", domain_area="Core", criticality="ALTA"
    )
    proj = census.create_project(census_data(name="Progetto E2E Report", owner=arch))
    proj.sponsor = sponsor
    proj.save(update_fields=["sponsor"])
    proj.applications.add(ci)
    ProjectStakeholder.objects.create(
        project=proj, person=sec_person, role=ProjectStakeholder.Role.SECURITY, notes="Review auth"
    )

    # Transizione di fase + gate (ANALISI -> SOLUTION_DESIGN con override Lead)
    proj.lifecycle_phase = LifecyclePhase.ANALISI
    proj.save(update_fields=["lifecycle_phase"])
    lifecycle.advance_phase(
        proj,
        lead,
        override=True,
        notes="Avanzamento di test per report v2",
    )
    proj.refresh_from_db()

    # Deliverable: Design, ADR, Integrazione, Deroga
    SolutionDesign.objects.create(
        project=proj,
        version_label="v1.0",
        title="HLD Core API",
        status=SolutionDesign.Status.APPROVATO,
        approved_by=lead,
        notes="Prima bozza",
    )
    adr = ArchitecturalDecision.objects.create(
        project=proj,
        code="ADR-001",
        title="Uso Event Bus Kafka",
        decision="Adottare topic partizionati",
        status=ArchitecturalDecision.Status.ACCETTATA,
        decided_at=today,
        decided_by=arch,
    )
    ProjectIntegration.objects.create(
        project=proj,
        source_system="Core Banking",
        target_system="CRM",
        protocol=ProjectIntegration.Protocol.REST,
        direction=ProjectIntegration.Direction.OUTBOUND,
        status=ProjectIntegration.Status.CONFERMATA,
    )
    derog = StandardDerogation.objects.create(
        project=proj,
        standard_ref="STD-SEC-09",
        title="TLS 1.2 legacy temporaneo",
        rationale="Dipendenza fornitore esterno",
        expiry_date=today + D(days=60),
        status=StandardDerogation.Status.APPROVATA,
    )

    # Debito da controllo (va in debts_open) + debito da ADR e manuale (vanno in debts_extended)
    governance.create_debt(
        proj,
        ControlKey.objects.get(code="AA-01"),
        owner=sec_person,
        due_date=today + D(days=15),
        external_id="#CTL-1",
        description="Debito controllo classico",
    )
    governance.create_debt(
        proj,
        None,
        origin_kind=TechnicalDebt.OriginKind.ADR,
        origin_adr=adr,
        owner=sec_person,
        due_date=today + D(days=20),
        external_id="#ADR-1",
        description="Debito nato da ADR",
    )
    governance.create_debt(
        proj,
        None,
        origin_kind=TechnicalDebt.OriginKind.DEROGATION,
        origin_derogation=derog,
        owner=sec_person,
        due_date=today + D(days=30),
        external_id="#DER-1",
        description="Debito nato da deroga",
    )

    # RAID: 1 aperto + 1 chiuso (solo l'aperto deve entrare in raid_open)
    RaidItem.objects.create(
        project=proj,
        kind=RaidItem.Kind.RISK,
        code="R-001",
        title="Ritardo fornitore gateway",
        severity=RaidItem.Severity.ALTA,
        status=RaidItem.Status.APERTO,
        owner=sec_person,
        due_date=today + D(days=10),
    )
    RaidItem.objects.create(
        project=proj,
        kind=RaidItem.Kind.ACTION,
        code="A-001",
        title="Azione gia chiusa",
        severity=RaidItem.Severity.BASSA,
        status=RaidItem.Status.CHIUSO,
    )

    # Effort: stima + consuntivi di 2 persone (nel report solo aggregato, zero nomi persone: IL-043)
    effort.upsert_effort_estimate(
        proj, lead, activity=EffortActivity.DESIGN, planned_hours=Decimal("16.00")
    )
    effort.log_effort(
        proj, arch, work_date=today, activity=EffortActivity.DESIGN, hours=Decimal("6.50")
    )
    effort.log_effort(
        proj, lead, work_date=today, activity=EffortActivity.REVIEW, hours=Decimal("2.00")
    )
    return proj


def test_report_v2_payload_completo_invarianza_il043_e_zero_query(rich_project, today, users):
    lead = users[roles.LEAD_SOLUTION]
    snap = reports.create_project_snapshot(
        rich_project, as_of=today, date_from=today - D(days=90), user=lead
    )
    p = snap.payload

    # Versioni, integrità e zero float
    assert (snap.schema_version, snap.generator_version) == ("2", "reports-2.0")
    assert p["meta"]["schema_version"] == "2"
    assert snap.is_intact() and snap.payload_sha256 == payload_sha256(p)
    _assert_no_floats(p)

    # Invarianza M3 / Correzione #1: debts_open contiene SOLO CONTROL; ADR/DEROGATION stanno in debts_extended
    assert [d["external_id"] for d in p["debts_open"]] == ["#CTL-1"]
    assert {d["external_id"] for d in p["debts_extended"]} == {"#ADR-1", "#DER-1"}

    # Sezioni v2 popolate
    assert p["project"]["lifecycle_phase"] == LifecyclePhase.SOLUTION_DESIGN
    assert p["project"]["sponsor"] == "Sponsor E2E"
    assert p["lifecycle"]["phase"] == LifecyclePhase.SOLUTION_DESIGN
    assert len(p["lifecycle"]["transitions"]) >= 1
    assert len(p["lifecycle"]["gates"]) >= 1
    assert [(s["person"], s["role"]) for s in p["stakeholders"]] == [("Referente Security", "SECURITY")]
    assert [a["code"] for a in p["applications"]] == ["APP-CORE-01"]
    assert len(p["deliverables"]["designs"]) == 1
    assert p["deliverables"]["adrs"][0]["code"] == "ADR-001"
    assert len(p["deliverables"]["integrations"]) == 1
    assert p["deliverables"]["derogations"][0]["standard_ref"] == "STD-SEC-09"
    assert [r["code"] for r in p["raid_open"]] == ["R-001"]  # A-001 chiuso escluso

    # Effort aggregato (IL-043: nessun dettaglio per persona / username)
    eff = p["effort_summary"]
    assert eff["planned_hours_total"] == "16.00"
    assert eff["actual_hours_total"] == "8.50"
    assert eff["delta_hours_total"] == "-7.50"
    assert "members" not in eff
    assert "by_user" not in eff
    assert users[roles.SOLUTION_ARCHITECT].username not in str(eff)

    # Rendering PDF: 0 query al DB, PDF valido e testo delle nuove sezioni presente
    with CaptureQueriesContext(connection) as q:
        res = pdf_render.render(snap)
    assert len(q) == 0, f"Il renderer non deve eseguire query DB, trovate: {len(q)}"
    assert res.bytes.startswith(b"%PDF") and res.pages >= 5
    text = _pdf_text(res.bytes)
    assert "Ciclo di vita, stage gate e contesto" in text
    assert "APP-CORE-01" in text
    assert "ADR-001" in text
    assert "STD-SEC-09" in text
    assert "R-001" in text
    assert "Debiti tecnici extra-controllo" in text
    assert "Riepilogo Effort del Solution" in text
    assert "16,00 h" in text and "8,50 h" in text


def test_retrocompatibilita_rendering_snapshot_v1(rich_project, today, users):
    """Uno snapshot v1 già presente su DB (privo di chiavi v2) deve continuare a renderizzarsi con 0 query."""
    lead = users[roles.LEAD_SOLUTION]
    v2_snap = reports.create_project_snapshot(
        rich_project, as_of=today, date_from=today - D(days=90), user=lead
    )
    legacy_payload = dict(v2_snap.payload)
    legacy_payload["meta"] = {
        **legacy_payload["meta"],
        "schema_version": "1",
        "generator_version": "reports-1.0",
    }
    legacy_payload["project"] = {
        k: v
        for k, v in legacy_payload["project"].items()
        if k not in ("lifecycle_phase", "triage_status", "sponsor")
    }
    for v2_key in (
        "lifecycle",
        "stakeholders",
        "applications",
        "debts_extended",
        "deliverables",
        "raid_open",
        "effort_summary",
    ):
        legacy_payload.pop(v2_key, None)

    v1_snap = ReportSnapshot.objects.create(
        kind=ReportSnapshot.Kind.PROJECT,
        project=rich_project,
        project_code=rich_project.code,
        as_of=today,
        date_from=today - D(days=90),
        filters=legacy_payload["meta"]["filters"],
        options={},
        generated_at=v2_snap.generated_at,
        schema_version="1",
        generator_version="reports-1.0",
        catalog_versions=legacy_payload["meta"]["catalog_versions"],
        kpi_params=legacy_payload["meta"]["kpi_params"],
        payload=legacy_payload,
        payload_sha256=payload_sha256(legacy_payload),
    )

    with CaptureQueriesContext(connection) as q:
        res = pdf_render.render(v1_snap)
    assert len(q) == 0
    assert res.bytes.startswith(b"%PDF")
    text = _pdf_text(res.bytes)
    assert rich_project.code in text
    assert "Ciclo di vita, stage gate e contesto" not in text
