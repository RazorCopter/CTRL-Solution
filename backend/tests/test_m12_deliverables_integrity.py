"""M12 · Task 3 · Integrità delle approvazioni dei deliverable.

* Solution Design approvato: la modifica di titolo/versione/URL/file ne invalida l'approvazione.
* ADR: ACCETTATA/RESPINTA solo con la capability di approvazione (`deliverables.approve`).
* Deroghe: una deroga APPROVATA con scadenza passata è trattata come SCADUTA (calcolo lazy).
"""

from __future__ import annotations

import datetime as dt

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from catalog.models import CatalogVersion
from core import roles
from core.models import AdminAuditEvent
from domain import deliverables as deliv_domain
from lifecycle.models import ArchitecturalDecision, SolutionDesign, StandardDerogation
from projects.models import Project

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def proj(db, users):
    return Project.objects.create(
        code="SOL-M12-DLV",
        name="Progetto Integrità Deliverable",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=CatalogVersion.objects.get(code="2026.1"),
        managed_in_app=False,
    )


def _approved_design(api_as, proj) -> dict:
    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)
    created = arch.post(
        f"{API}/projects/{proj.pk}/designs",
        {"version_label": "v1.0", "title": "SD Pagamenti", "document_url": "https://wiki.example.org/sd"},
        format="json",
    )
    assert created.status_code == 201
    approved = lead.post(
        f"{API}/designs/{created.json()['id']}/approve",
        {"approve": True, "expected_version": created.json()["version"]},
        format="json",
    )
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVATO"
    return approved.json()


# ── Solution Design ────────────────────────────────────────────────────────


def test_modifica_note_non_resetta_approvazione(api_as, proj):
    design = _approved_design(api_as, proj)
    res = api_as(roles.SOLUTION_ARCHITECT).patch(
        f"{API}/designs/{design['id']}",
        {"notes": "Solo una nota", "expected_version": design["version"]},
        format="json",
    )
    assert res.status_code == 200
    assert res.json()["status"] == "APPROVATO"
    assert res.json()["approved_by"] is not None
    assert not AdminAuditEvent.objects.filter(action="deliverable.approval_reset").exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "SD Pagamenti (rev. 2)"),
        ("version_label", "v1.1"),
        ("document_url", "https://wiki.example.org/sd-v2"),
    ],
)
def test_modifica_campi_sensibili_resetta_approvazione(api_as, proj, field, value):
    design = _approved_design(api_as, proj)
    res = api_as(roles.SOLUTION_ARCHITECT).patch(
        f"{API}/designs/{design['id']}",
        {field: value, "expected_version": design["version"]},
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "IN_REVIEW"
    assert body["approved_by"] is None and body["approved_at"] is None
    assert body[field] == value

    ev = AdminAuditEvent.objects.get(action="deliverable.approval_reset", target_id=str(design["id"]))
    assert ev.details["changed_fields"] == [field]
    assert ev.details["project"] == proj.code

    db_design = SolutionDesign.objects.get(pk=design["id"])
    assert db_design.status == SolutionDesign.Status.IN_REVIEW
    assert db_design.approved_by_id is None and db_design.approved_at is None


def test_nuovo_file_resetta_approvazione(api_as, proj):
    design = _approved_design(api_as, proj)
    pdf = SimpleUploadedFile("sd_v2.pdf", b"%PDF-1.4\n%ok", content_type="application/pdf")
    res = api_as(roles.SOLUTION_ARCHITECT).patch(
        f"{API}/designs/{design['id']}",
        {"file": pdf, "expected_version": design["version"]},
        format="multipart",
    )
    assert res.status_code == 200
    assert res.json()["status"] == "IN_REVIEW"
    assert AdminAuditEvent.objects.filter(action="deliverable.approval_reset").exists()


def test_valori_invariati_non_resettano_e_riapprovazione_possibile(api_as, proj):
    design = _approved_design(api_as, proj)
    arch = api_as(roles.SOLUTION_ARCHITECT)
    same = arch.patch(
        f"{API}/designs/{design['id']}",
        {"title": design["title"], "expected_version": design["version"]},
        format="json",
    )
    assert same.status_code == 200 and same.json()["status"] == "APPROVATO"

    changed = arch.patch(
        f"{API}/designs/{design['id']}",
        {"title": "Nuovo titolo", "expected_version": same.json()["version"]},
        format="json",
    )
    assert changed.json()["status"] == "IN_REVIEW"

    reapproved = api_as(roles.LEAD_SOLUTION).post(
        f"{API}/designs/{design['id']}/approve",
        {"approve": True, "expected_version": changed.json()["version"]},
        format="json",
    )
    assert reapproved.status_code == 200 and reapproved.json()["status"] == "APPROVATO"


def test_modifica_design_non_approvato_non_cambia_stato(api_as, proj):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    created = arch.post(
        f"{API}/projects/{proj.pk}/designs", {"version_label": "v0.1", "title": "Bozza"}, format="json"
    )
    res = arch.patch(
        f"{API}/designs/{created.json()['id']}",
        {"title": "Bozza 2", "expected_version": created.json()["version"]},
        format="json",
    )
    assert res.status_code == 200 and res.json()["status"] == "BOZZA"
    assert not AdminAuditEvent.objects.filter(action="deliverable.approval_reset").exists()


# ── ADR ────────────────────────────────────────────────────────────────────


def test_architect_non_puo_accettare_o_respingere_adr(api_as, proj):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    for status in ("ACCETTATA", "RESPINTA"):
        res = arch.post(
            f"{API}/projects/{proj.pk}/adrs", {"title": f"ADR {status}", "status": status}, format="json"
        )
        assert res.status_code == 400
        assert res.json()["code"] == "regola-deliv"
    assert not proj.adrs.exists()

    created = arch.post(f"{API}/projects/{proj.pk}/adrs", {"title": "Adozione Kafka"}, format="json")
    assert created.status_code == 201 and created.json()["status"] == "PROPOSTA"
    adr_id, ver = created.json()["id"], created.json()["version"]

    denied = arch.patch(
        f"{API}/adrs/{adr_id}", {"status": "ACCETTATA", "expected_version": ver}, format="json"
    )
    assert denied.status_code == 400 and denied.json()["code"] == "regola-deliv"
    assert ArchitecturalDecision.objects.get(pk=adr_id).status == ArchitecturalDecision.Status.PROPOSTA

    # PROPOSTA/SUPERATA restano nelle sue facoltà
    superseded = arch.patch(
        f"{API}/adrs/{adr_id}", {"status": "SUPERATA", "expected_version": ver}, format="json"
    )
    assert superseded.status_code == 200 and superseded.json()["status"] == "SUPERATA"
    back = arch.patch(
        f"{API}/adrs/{adr_id}",
        {"status": "PROPOSTA", "expected_version": superseded.json()["version"]},
        format="json",
    )
    assert back.status_code == 200 and back.json()["status"] == "PROPOSTA"


def test_lead_decide_adr_e_tracciamento(api_as, proj, users):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)

    direct = lead.post(
        f"{API}/projects/{proj.pk}/adrs", {"title": "Cache Redis", "status": "ACCETTATA"}, format="json"
    )
    assert direct.status_code == 201 and direct.json()["status"] == "ACCETTATA"
    assert direct.json()["decided_by_name"] is not None
    assert ArchitecturalDecision.objects.get(pk=direct.json()["id"]).decided_at is not None

    created = arch.post(f"{API}/projects/{proj.pk}/adrs", {"title": "Event Bus"}, format="json")
    res = lead.patch(
        f"{API}/adrs/{created.json()['id']}",
        {"status": "RESPINTA", "expected_version": created.json()["version"]},
        format="json",
    )
    assert res.status_code == 200 and res.json()["status"] == "RESPINTA"
    adr = ArchitecturalDecision.objects.get(pk=created.json()["id"])
    assert adr.decided_by_id == users[roles.LEAD_SOLUTION].pk


def test_architect_modifica_adr_accettata_senza_cambiare_stato(api_as, proj):
    lead = api_as(roles.LEAD_SOLUTION)
    arch = api_as(roles.SOLUTION_ARCHITECT)
    adr = lead.post(
        f"{API}/projects/{proj.pk}/adrs", {"title": "Gateway", "status": "ACCETTATA"}, format="json"
    ).json()
    # Reinviare lo stesso stato (come fa un form completo) non è un cambio di stato.
    res = arch.patch(
        f"{API}/adrs/{adr['id']}",
        {"status": "ACCETTATA", "consequences": "Latenza +5ms", "expected_version": adr["version"]},
        format="json",
    )
    assert res.status_code == 200
    assert res.json()["status"] == "ACCETTATA" and res.json()["consequences"] == "Latenza +5ms"


def test_resolve_adr_status_dominio(users):
    arch, lead = users[roles.SOLUTION_ARCHITECT], users[roles.LEAD_SOLUTION]
    Status = ArchitecturalDecision.Status
    assert deliv_domain.resolve_adr_status(arch, current=Status.PROPOSTA, requested=None) == {}
    assert deliv_domain.resolve_adr_status(arch, current=Status.ACCETTATA, requested=Status.ACCETTATA) == {}
    assert deliv_domain.resolve_adr_status(arch, current=None, requested=Status.SUPERATA) == {
        "status": Status.SUPERATA
    }
    fields = deliv_domain.resolve_adr_status(lead, current=Status.PROPOSTA, requested=Status.ACCETTATA)
    assert fields["decided_by"] == lead and fields["decided_at"] is not None


# ── Deroghe scadute (lazy) ─────────────────────────────────────────────────


def _derogation(proj, *, status, expiry, ref="STD-X"):
    return StandardDerogation.objects.create(
        project=proj, standard_ref=ref, title="Deroga", rationale="Motivo", status=status, expiry_date=expiry
    )


def test_deroga_approvata_scaduta_e_trattata_come_scaduta(api_as, proj, today):
    S = StandardDerogation.Status
    expired = _derogation(proj, status=S.APPROVATA, expiry=today - D(days=1), ref="STD-OLD")
    valid = _derogation(proj, status=S.APPROVATA, expiry=today + D(days=30), ref="STD-OK")
    no_expiry = _derogation(proj, status=S.APPROVATA, expiry=None, ref="STD-NOEXP")
    rejected = _derogation(proj, status=S.RESPINTA, expiry=today - D(days=5), ref="STD-REJ")

    assert deliv_domain.derogation_effective_status(expired) == S.SCADUTA
    assert deliv_domain.derogation_is_expired(expired) is True
    assert deliv_domain.derogation_is_expired(valid) is False
    assert deliv_domain.derogation_is_expired(no_expiry) is False
    assert deliv_domain.derogation_is_expired(rejected) is False
    # Il giorno di scadenza la deroga è ancora valida
    assert deliv_domain.derogation_is_expired(_derogation(proj, status=S.APPROVATA, expiry=today)) is False

    rows = {r["standard_ref"]: r for r in api_as(roles.MONITORAGGIO).get(
        f"{API}/projects/{proj.pk}/derogations"
    ).json()}
    assert rows["STD-OLD"]["status"] == "SCADUTA"
    assert rows["STD-OLD"]["is_expired"] is True
    assert rows["STD-OLD"]["stored_status"] == "APPROVATA"
    assert rows["STD-OK"]["status"] == "APPROVATA" and rows["STD-OK"]["is_expired"] is False
    assert rows["STD-NOEXP"]["status"] == "APPROVATA"
    assert rows["STD-REJ"]["status"] == "RESPINTA" and rows["STD-REJ"]["is_expired"] is False

    # Nessuna scrittura lazy: lo stato persistito resta invariato
    expired.refresh_from_db()
    assert expired.status == S.APPROVATA
