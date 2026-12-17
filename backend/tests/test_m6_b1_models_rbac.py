"""M6.B1 · Modelli base (Intake, CI, Stakeholder, Lifecycle), migrazione iniziale Q6 e RBAC."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest
from django.db import IntegrityError

from assessments.models import VerificationSession
from catalog.models import CatalogVersion
from core import capabilities, permissions, roles
from lifecycle.models import (
    ProjectAssignmentHistory,
    ProjectPhaseTransition,
    StageGateEvaluation,
)
from projects.models import LifecyclePhase, Project, ProjectStakeholder
from registry.models import ApplicationCI, Person

pytestmark = pytest.mark.django_db


@pytest.fixture
def catalog_v():
    return CatalogVersion.objects.create(code="2026.1-m6", status=CatalogVersion.Status.PUBLISHED)


def _make_project(catalog_v, code: str, **kwargs) -> Project:
    defaults = {
        "name": f"Progetto {code}",
        "catalog_version": catalog_v,
        "status": Project.Status.ATTIVO,
    }
    defaults.update(kwargs)
    return Project.objects.create(code=code, **defaults)


# ── Modelli M6.B1 ──────────────────────────────────────────────────────────


def test_application_ci_e_stakeholder_su_progetto(catalog_v):
    ci = ApplicationCI.objects.create(
        code="APM-001",
        name="Core Pagamenti",
        domain_area="Pagamenti",
        criticality=ApplicationCI.Criticality.ALTA,
    )
    person = Person.objects.create(full_name="Mario Rossi", kind=Person.Kind.ALTRO)
    project = _make_project(
        catalog_v,
        "SOL-2026-901",
        lifecycle_phase=LifecyclePhase.INTAKE,
        triage_status=Project.TriageStatus.DA_VALUTARE,
        intake_requester="Direzione Canali",
        intake_requested_at=dt.date(2026, 12, 1),
        intake_reason="Nuovo servizio pagamenti istantanei",
        intake_priority=Project.IntakePriority.ALTA,
        sponsor=person,
    )
    project.applications.add(ci)
    stakeholder = ProjectStakeholder.objects.create(
        project=project,
        person=person,
        role=ProjectStakeholder.Role.SECURITY,
        notes="Referente sicurezza applicativa",
    )

    assert project.applications.count() == 1
    assert stakeholder.role == ProjectStakeholder.Role.SECURITY
    assert ci.history.count() == 1
    assert stakeholder.history.count() == 1

    # Unicità (project, person, role)
    with pytest.raises(IntegrityError):
        ProjectStakeholder.objects.create(
            project=project, person=person, role=ProjectStakeholder.Role.SECURITY
        )


def test_person_kind_non_esteso_correzione_5():
    """Correzione #5: Person.Kind resta invariato; i ruoli stanno in ProjectStakeholder.role."""
    assert set(Person.Kind.values) == {"PM", "ARCHITETTO", "ALTRO"}


def test_verification_session_eredita_lifecycle_phase_alla_creazione_e_modificabile(catalog_v):
    """Correzione #6: VerificationSession.lifecycle_phase si auto-popola alla creazione ed è modificabile."""
    project = _make_project(
        catalog_v, "SOL-2026-902", lifecycle_phase=LifecyclePhase.SOLUTION_DESIGN
    )
    session = VerificationSession.objects.create(
        project=project, seq=1, planned_date=dt.date(2026, 12, 20)
    )
    assert session.lifecycle_phase == LifecyclePhase.SOLUTION_DESIGN

    session.lifecycle_phase = LifecyclePhase.REALIZZAZIONE
    session.save()
    session.refresh_from_db()
    assert session.lifecycle_phase == LifecyclePhase.REALIZZAZIONE


def test_lifecycle_models_e_vincolo_unicita_gate(catalog_v, make_user):
    lead = make_user("lead.m6", roles.LEAD_SOLUTION)
    arch = make_user("arch.m6", roles.SOLUTION_ARCHITECT)
    project = _make_project(catalog_v, "SOL-2026-903")

    t = ProjectPhaseTransition.objects.create(
        project=project,
        from_phase=LifecyclePhase.INTAKE,
        to_phase=LifecyclePhase.ANALISI,
        transitioned_by=lead,
        gate_outcome=ProjectPhaseTransition.GateOutcome.PASSATO,
        notes="Triage completato",
    )
    g = StageGateEvaluation.objects.create(
        project=project,
        gate_code=StageGateEvaluation.GateCode.G1_INTAKE,
        status=StageGateEvaluation.Status.APPROVATO,
        evaluated_by=lead,
    )
    a = ProjectAssignmentHistory.objects.create(
        project=project,
        previous_owner=None,
        new_owner=arch,
        co_architects_snapshot=[],
        reason="Assegnazione iniziale da triage",
        changed_by=lead,
    )

    assert t.history.count() == 1
    assert g.history.count() == 1
    assert a.history.count() == 1

    with pytest.raises(IntegrityError):
        StageGateEvaluation.objects.create(
            project=project,
            gate_code=StageGateEvaluation.GateCode.G1_INTAKE,
        )


# ── Migrazione dati iniziale Q6 ────────────────────────────────────────────


def test_data_migration_q6_mapping_e_transizione_iniziale(catalog_v):
    """Q6: mapping fase per progetti esistenti + ProjectPhaseTransition 'Migrazione iniziale' (NA)."""
    from importlib import import_module

    mig = import_module("lifecycle.migrations.0002_initial_project_phases")
    from django.apps import apps as django_apps

    p_closed = _make_project(catalog_v, "SOL-Q6-1", status=Project.Status.CHIUSO)
    p_closing = _make_project(catalog_v, "SOL-Q6-2", status=Project.Status.IN_CHIUSURA)
    p_active_exec = _make_project(catalog_v, "SOL-Q6-3", status=Project.Status.ATTIVO)
    VerificationSession.objects.create(
        project=p_active_exec,
        seq=1,
        status=VerificationSession.Status.ESEGUITA,
        executed_date=dt.date(2026, 11, 1),
    )
    p_active_no_exec = _make_project(catalog_v, "SOL-Q6-4", status=Project.Status.ATTIVO)
    p_draft = _make_project(catalog_v, "SOL-Q6-5", status=Project.Status.BOZZA)

    mig.populate_initial_phases(django_apps, None)

    for proj, expected in [
        (p_closed, LifecyclePhase.CHIUSURA),
        (p_closing, LifecyclePhase.GO_LIVE),
        (p_active_exec, LifecyclePhase.REALIZZAZIONE),
        (p_active_no_exec, LifecyclePhase.ANALISI),
        (p_draft, LifecyclePhase.INTAKE),
    ]:
        proj.refresh_from_db()
        assert proj.lifecycle_phase == expected
        tr = ProjectPhaseTransition.objects.get(project=proj, notes="Migrazione iniziale")
        assert tr.from_phase == ""
        assert tr.to_phase == expected
        assert tr.gate_outcome == ProjectPhaseTransition.GateOutcome.NA

    # Idempotenza: una seconda esecuzione non duplica le transizioni
    mig.populate_initial_phases(django_apps, None)
    assert ProjectPhaseTransition.objects.filter(notes="Migrazione iniziale").count() == 5

    # Reversibilità
    mig.reverse_initial_phases(django_apps, None)
    assert ProjectPhaseTransition.objects.filter(notes="Migrazione iniziale").count() == 0


# ── RBAC & Allineamento Frontend ───────────────────────────────────────────


def test_rbac_effort_il043_e_capability_riservate():
    """Correzione #4: Monitoraggio vede solo aggregati, non dettaglio per persona; 6 riservate intatte."""
    assert len(capabilities.RESERVED_CAPABILITIES) == 6
    assert capabilities.REOPEN_PROJECT in capabilities.RESERVED_CAPABILITIES

    mon_caps = capabilities.capabilities_for_role(roles.MONITORAGGIO)
    assert capabilities.EFFORT_VIEW_AGGREGATE in mon_caps
    assert capabilities.EFFORT_VIEW_TEAM not in mon_caps

    arch_caps = capabilities.capabilities_for_role(roles.SOLUTION_ARCHITECT)
    assert capabilities.EFFORT_LOG_OWN in arch_caps
    assert capabilities.EFFORT_VIEW_AGGREGATE in arch_caps
    assert capabilities.EFFORT_VIEW_TEAM not in arch_caps

    lead_caps = capabilities.capabilities_for_role(roles.LEAD_SOLUTION)
    assert capabilities.EFFORT_VIEW_TEAM in lead_caps
    assert capabilities.INTAKE_TRIAGE in lead_caps
    assert capabilities.GATES_OVERRIDE in lead_caps
    assert capabilities.DELIVERABLES_APPROVE in lead_caps


def test_permissions_ts_specchio_1_a_1_con_backend():
    """Garantisce che frontend/src/lib/permissions.ts elenchi esattamente tutte le capability backend."""
    repo_root = Path(__file__).resolve().parents[2]
    ts_path = repo_root / "frontend" / "src" / "lib" / "permissions.ts"
    content = ts_path.read_text(encoding="utf-8")
    block = re.search(r"export const CAPABILITIES = \{(.*?)\} as const;", content, re.S)
    assert block is not None
    ts_caps = set(re.findall(r'"([a-z0-9_.]+)"', block.group(1)))
    assert ts_caps == set(capabilities.ALL_CAPABILITIES)


def test_permission_helpers_m6(make_user, catalog_v):
    arch = make_user("arch.perm", roles.SOLUTION_ARCHITECT)
    other = make_user("other.perm", roles.SOLUTION_ARCHITECT)
    lead = make_user("lead.perm", roles.LEAD_SOLUTION)
    project = _make_project(catalog_v, "SOL-PERM-1", owner=arch)

    assert permissions.can_advance_lifecycle(arch, project) is True
    assert permissions.can_advance_lifecycle(other, project) is False
    assert permissions.can_advance_lifecycle(lead, project) is True

    assert permissions.can_manage_deliverables(arch, project) is True
    assert permissions.can_manage_deliverables(other, project) is False
    assert permissions.can_manage_deliverables(lead, project) is True

    assert permissions.can_manage_raid(arch, project) is True
    assert permissions.can_manage_raid(other, project) is False
    assert permissions.can_manage_raid(lead, project) is True
