"""M12 Â· Task 5c/5d â€” sorgente `REDMINE` sui debiti tecnici (Redmine master).

* `source=REDMINE` + `external_id`: la scadenza passata Ã¨ ammessa (resta obbligatoria la presenza);
* `source=CTRL` (default): R4 invariata, la scadenza passata Ã¨ rifiutata;
* update con `source=REDMINE` â†’ audit `debt.synced_from_redmine` con i campi cambiati.
"""

from __future__ import annotations

import datetime as dt

import pytest

from assessments.models import TechnicalDebt
from catalog.models import CatalogVersion
from core import roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import governance
from projects.models import Project
from registry.models import Person

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture
def world(db, users, today):
    cat = CatalogVersion.objects.get(code="2026.1")
    owner = Person.objects.create(full_name="Owner Redmine", kind=Person.Kind.ALTRO)
    project = Project.objects.create(
        code="SOL-M12-RM-001",
        name="Progetto Redmine Debiti",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=cat,
        golive_planned_date=today + D(days=60),
    )
    return {"project": project, "owner": owner}


def _manual(world, **over):
    kwargs = {
        "owner": world["owner"],
        "origin_kind": TechnicalDebt.OriginKind.MANUAL,
        "category": TechnicalDebt.Category.SICUREZZA,
        "description": "Debito importato",
        "external_id": "#313868",
    }
    kwargs.update(over)
    return governance.create_debt(world["project"], None, **kwargs)


# â”€â”€ Dominio: create_debt â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def test_create_source_redmine_accetta_scadenza_passata(world, today):
    past = today - D(days=12)
    debt = _manual(world, due_date=past, source="REDMINE")
    assert debt.due_date == past
    assert debt.external_id == "#313868"
    ev = AdminAuditEvent.objects.filter(action="debt.created", target_id=str(debt.pk)).get()
    assert ev.details["source"] == "REDMINE"


def test_create_source_ctrl_rifiuta_scadenza_passata(world, today):
    with pytest.raises(RuleViolation) as exc:
        _manual(world, due_date=today - D(days=1))
    assert exc.value.error_code == "regola-r4"
    with pytest.raises(RuleViolation):
        _manual(world, due_date=today - D(days=1), source="CTRL")


def test_create_source_redmine_senza_external_id_resta_soggetto_a_r4(world, today):
    with pytest.raises(RuleViolation):
        _manual(world, due_date=today - D(days=1), source="REDMINE", external_id="")


def test_create_source_redmine_richiede_comunque_la_scadenza(world):
    with pytest.raises(RuleViolation) as exc:
        _manual(world, due_date=None, source="REDMINE")
    assert exc.value.error_code == "regola-r4"


def test_create_source_non_valida(world, today):
    with pytest.raises(RuleViolation):
        _manual(world, due_date=today + D(days=5), source="JIRA")


# â”€â”€ Dominio: update_debt â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def test_update_source_redmine_allinea_scadenza_passata_e_audit(world, today):
    debt = _manual(world, due_date=today + D(days=20))
    past = today - D(days=7)
    updated = governance.update_debt(
        debt, {"due_date": past, "severity": TechnicalDebt.Severity.ALTA}, source="REDMINE"
    )
    assert updated.due_date == past
    assert updated.severity == "ALTA"
    ev = AdminAuditEvent.objects.get(action="debt.synced_from_redmine", target_id=str(debt.pk))
    assert ev.details["external_id"] == "#313868"
    assert set(ev.details["changed"]) == {"due_date", "severity"}
    assert ev.details["after"]["due_date"] == past.isoformat()
    assert not AdminAuditEvent.objects.filter(action="debt.updated", target_id=str(debt.pk)).exists()


def test_update_source_ctrl_rifiuta_scadenza_passata(world, today):
    debt = _manual(world, due_date=today + D(days=20))
    with pytest.raises(RuleViolation) as exc:
        governance.update_debt(debt, {"due_date": today - D(days=1)})
    assert exc.value.error_code == "regola-r4"
    debt.refresh_from_db()
    assert debt.due_date == today + D(days=20)


def test_update_source_redmine_senza_external_id_resta_soggetto_a_r4(world, today):
    debt = _manual(world, due_date=today + D(days=20), external_id="")
    with pytest.raises(RuleViolation):
        governance.update_debt(debt, {"due_date": today - D(days=1)}, source="REDMINE")


def test_update_source_redmine_scadenza_nulla_rifiutata(world, today):
    debt = _manual(world, due_date=today + D(days=20))
    with pytest.raises(RuleViolation):
        governance.update_debt(debt, {"due_date": None}, source="REDMINE")


def test_update_source_ctrl_audit_invariato(world, today):
    debt = _manual(world, due_date=today + D(days=20))
    governance.update_debt(debt, {"remediation_plan": "Sprint 9"})
    assert AdminAuditEvent.objects.filter(action="debt.updated", target_id=str(debt.pk)).exists()
    assert not AdminAuditEvent.objects.filter(action="debt.synced_from_redmine").exists()


# â”€â”€ API â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def _payload(world, due: dt.date, **over):
    body = {
        "origin_kind": "MANUAL",
        "project": str(world["project"].pk),
        "owner": str(world["owner"].pk),
        "category": "DATI",
        "severity": "ALTA",
        "description": "Da Redmine",
        "external_id": "#4242",
        "due_date": due.isoformat(),
    }
    body.update(over)
    return body


def test_api_create_con_source_redmine_scadenza_passata(api_as, world, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    past = today - D(days=30)
    res = arch.post(f"{API}/debts", _payload(world, past, source="REDMINE"), format="json")
    assert res.status_code == 201, res.content
    body = res.json()
    assert body["due_date"] == past.isoformat()
    assert body["overdue"] is True
    assert "source" not in body  # write-only


def test_api_create_senza_source_rifiuta_scadenza_passata(api_as, world, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    res = arch.post(f"{API}/debts", _payload(world, today - D(days=30)), format="json")
    assert res.status_code == 400


def test_api_source_non_valida_400(api_as, world, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    res = arch.post(f"{API}/debts", _payload(world, today + D(days=3), source="JIRA"), format="json")
    assert res.status_code == 400
    assert "source" in res.json() or "source" in str(res.json())


def test_api_patch_source_redmine_allinea_scadenza(api_as, world, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    created = arch.post(f"{API}/debts", _payload(world, today + D(days=15)), format="json").json()
    past = today - D(days=3)
    # senza source: rifiutato
    bad = arch.patch(
        f"{API}/debts/{created['id']}",
        {"due_date": past.isoformat(), "expected_version": created["version"]},
        format="json",
    )
    assert bad.status_code == 400
    ok = arch.patch(
        f"{API}/debts/{created['id']}",
        {"due_date": past.isoformat(), "source": "REDMINE", "expected_version": created["version"]},
        format="json",
    )
    assert ok.status_code == 200, ok.content
    assert ok.json()["due_date"] == past.isoformat()
    assert AdminAuditEvent.objects.filter(action="debt.synced_from_redmine", target_id=created["id"]).exists()
