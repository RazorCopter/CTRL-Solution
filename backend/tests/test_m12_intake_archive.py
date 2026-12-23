"""M12 T1 · Archiviazione automatica degli intake respinti.

Triage RIFIUTATA => progetto archiviato (audit `project.archived`, fuori dai KPI e dalla coda);
IN_ATTESA => resta in coda e nei KPI; la migrazione 0007 sana lo storico.
"""

from __future__ import annotations

import importlib

import pytest
from django.apps import apps as django_apps

from catalog.models import CatalogVersion
from core import roles
from core.models import AdminAuditEvent
from domain import lifecycle as lifecycle_domain
from domain import lifecycle_kpi, project_admin
from projects.models import LifecyclePhase, Project

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture
def catalog_2026(db):
    return CatalogVersion.objects.get(code="2026.1")


def make_intake(catalog, code="TKT-2026-901", **extra) -> Project:
    data = {
        "name": f"Richiesta {code}",
        "status": Project.Status.BOZZA,
        "lifecycle_phase": LifecyclePhase.INTAKE,
        "triage_status": Project.TriageStatus.DA_VALUTARE,
        "catalog_version": catalog,
    }
    data.update(extra)
    return Project.objects.create(code=code, **data)


def intake_total(phase=LifecyclePhase.INTAKE) -> int:
    pipeline = lifecycle_kpi.compute_lifecycle_dashboard()["pipeline"]
    return next(row["count"] for row in pipeline if row["phase"] == phase)


def test_triage_rifiutata_archivia_il_progetto_e_lo_toglie_dai_kpi(catalog_2026, users):
    lead = users[roles.LEAD_SOLUTION]
    project = make_intake(catalog_2026)
    assert intake_total() == 1

    lifecycle_domain.triage_intake(
        project, lead, decision=Project.TriageStatus.RIFIUTATA, notes="Fuori perimetro Solution"
    )

    project.refresh_from_db()
    assert project.triage_status == Project.TriageStatus.RIFIUTATA
    assert project.archived is True
    assert project.archived_at is not None
    assert project.archived_reason == "Intake respinto: Fuori perimetro Solution"
    assert project.archived_by_username == lead.username
    assert AdminAuditEvent.objects.filter(action="project.archived", target_id=str(project.pk)).exists()
    assert AdminAuditEvent.objects.filter(action="intake.triaged", target_id=str(project.pk)).exists()
    # KPI: il progetto respinto non è più conteggiato
    assert intake_total() == 0
    assert lifecycle_kpi.compute_lifecycle_dashboard()["summary"]["intake_pending"] == 0


def test_triage_in_attesa_non_archivia_e_resta_nei_kpi(catalog_2026, users):
    project = make_intake(catalog_2026)

    lifecycle_domain.triage_intake(
        project, users[roles.LEAD_SOLUTION], decision=Project.TriageStatus.IN_ATTESA, notes="Attesa budget 2027"
    )

    project.refresh_from_db()
    assert project.triage_status == Project.TriageStatus.IN_ATTESA
    assert project.archived is False
    assert not AdminAuditEvent.objects.filter(action="project.archived", target_id=str(project.pk)).exists()
    assert intake_total() == 1
    assert lifecycle_kpi.compute_lifecycle_dashboard()["summary"]["intake_pending"] == 1


def test_triage_rifiutata_via_api_esce_dalla_coda_e_si_ripristina_con_unarchive(
    api_as, catalog_2026, users
):
    project = make_intake(catalog_2026)
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.post(
        f"{API}/intake/{project.pk}/triage",
        {"decision": "RIFIUTATA", "notes": "Duplicato di un'altra richiesta", "expected_version": project.version},
        format="json",
    )
    assert res.status_code == 200
    assert res.json()["triage_status"] == "RIFIUTATA"

    queue = lead.get(f"{API}/intake").json()
    items = queue["results"] if isinstance(queue, dict) else queue
    assert not any(p["id"] == str(project.pk) for p in items)
    # anche con `all=true` la coda esclude gli archiviati
    everything = lead.get(f"{API}/intake?all=true").json()
    all_items = everything["results"] if isinstance(everything, dict) else everything
    assert not any(p["id"] == str(project.pk) for p in all_items)

    # la disarchiviazione lo riporta in coda (comportamento accettato, nessuna modifica)
    project.refresh_from_db()
    project_admin.unarchive_project(project, user=users[roles.LEAD_SOLUTION])
    queue = lead.get(f"{API}/intake").json()
    items = queue["results"] if isinstance(queue, dict) else queue
    assert any(p["id"] == str(project.pk) for p in items)


def test_triage_rifiutata_richiede_motivo_e_non_archivia_se_manca(catalog_2026, users):
    from core.exceptions import RuleViolation

    project = make_intake(catalog_2026)
    with pytest.raises(RuleViolation):
        lifecycle_domain.triage_intake(
            project, users[roles.LEAD_SOLUTION], decision=Project.TriageStatus.RIFIUTATA, notes="no"
        )
    project.refresh_from_db()
    assert project.archived is False
    assert project.triage_status == Project.TriageStatus.DA_VALUTARE


# ── Migrazione dati 0007 ───────────────────────────────────────────────────


def test_migrazione_archivia_solo_i_respinti_non_archiviati(catalog_2026):
    migration = importlib.import_module("projects.migrations.0007_archive_rejected_intakes")

    rejected = make_intake(catalog_2026, "TKT-2026-910", triage_status=Project.TriageStatus.RIFIUTATA)
    waiting = make_intake(catalog_2026, "TKT-2026-911", triage_status=Project.TriageStatus.IN_ATTESA)
    already = make_intake(
        catalog_2026,
        "TKT-2026-912",
        triage_status=Project.TriageStatus.RIFIUTATA,
        archived=True,
        archived_reason="Archiviato a mano",
    )

    migration.archive_rejected_intakes(django_apps, None)

    rejected.refresh_from_db()
    waiting.refresh_from_db()
    already.refresh_from_db()
    assert rejected.archived is True
    assert rejected.archived_reason == "Intake respinto (migrazione M12)"
    assert rejected.archived_at is not None
    assert waiting.archived is False
    assert already.archived_reason == "Archiviato a mano"  # già archiviato: non toccato

    # idempotente e reversibile come no-op
    migration.archive_rejected_intakes(django_apps, None)
    rejected.refresh_from_db()
    assert rejected.archived is True
