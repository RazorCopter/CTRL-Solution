"""M7.B1 · Test Deliverable Architetturali: Solution Design, ADR, Integrazioni e Deroghe."""

from __future__ import annotations

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from catalog.models import CatalogVersion
from core import roles
from core.models import AdminAuditEvent
from projects.models import Project

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def proj(db, users):
    cat = CatalogVersion.objects.get(code="2026.1")
    return Project.objects.create(
        code="SOL-M7-001",
        name="Progetto Deliverable",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=cat,
        managed_in_app=False,
    )


def test_solution_design_upload_download_e_approvazione_lead(api_as, proj, make_user):
    # Monitoraggio e altro Architect non proprietario non possono creare
    assert (
        api_as(roles.MONITORAGGIO)
        .post(f"{API}/projects/{proj.pk}/designs", {"version_label": "v1", "title": "SD"})
        .status_code
        == 403
    )

    arch = api_as(roles.SOLUTION_ARCHITECT)
    # Estensione non ammessa -> 400
    bad_file = SimpleUploadedFile("virus.exe", b"mz", content_type="application/octet-stream")
    assert (
        arch.post(
            f"{API}/projects/{proj.pk}/designs",
            {"version_label": "v1.0", "title": "SD", "file": bad_file},
            format="multipart",
        ).status_code
        == 400
    )

    pdf = SimpleUploadedFile("design_v1.pdf", b"%PDF-1.4\n%ok", content_type="application/pdf")
    created = arch.post(
        f"{API}/projects/{proj.pk}/designs",
        {"version_label": "v1.0", "title": "Solution Design Pagamenti", "file": pdf},
        format="multipart",
    )
    assert created.status_code == 201
    body = created.json()
    design_id = body["id"]
    ver = body["version"]
    assert body["status"] == "BOZZA"
    assert body["file_name"] == "design_v1.pdf"

    # IL-012
    proj.refresh_from_db()
    assert proj.managed_in_app is True

    # Download autenticato con header sicuri
    dl = api_as(roles.MONITORAGGIO).get(f"{API}/designs/{design_id}/download")
    assert dl.status_code == 200
    assert dl["X-Content-Type-Options"] == "nosniff"
    assert "no-store" in dl["Cache-Control"]
    assert b"%PDF-1.4" in b"".join(dl.streaming_content)

    # Architect non può approvare
    assert (
        arch.post(
            f"{API}/designs/{design_id}/approve",
            {"approve": True, "expected_version": ver},
            format="json",
        ).status_code
        == 403
    )

    # Lead approva con lock ottimistico
    lead = api_as(roles.LEAD_SOLUTION)
    assert (
        lead.post(f"{API}/designs/{design_id}/approve", {"approve": True}, format="json").status_code
        == 428
    )
    approved = lead.post(
        f"{API}/designs/{design_id}/approve",
        {"approve": True, "notes": "Approvato da Lead", "expected_version": ver},
        format="json",
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVATO"
    assert approved.json()["approved_by_name"] is not None
    assert AdminAuditEvent.objects.filter(action="deliverable.design_approved").exists()

    # Rifiuto senza motivo >= 5 char -> 400
    assert (
        lead.post(
            f"{API}/designs/{design_id}/approve",
            {"approve": False, "notes": "no", "expected_version": approved.json()["version"]},
            format="json",
        ).status_code
        == 400
    )


def test_adr_autonumbering_crud_e_lock_ottimistico(api_as, proj, make_user):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    r1 = arch.post(
        f"{API}/projects/{proj.pk}/adrs",
        {"title": "Adozione Kafka", "context": "Disaccoppiamento", "decision": "Kafka"},
        format="json",
    )
    assert r1.status_code == 201 and r1.json()["code"] == "ADR-001"

    # M12 · Task 3: ACCETTATA/RESPINTA solo con la capability di approvazione (Lead/Admin)
    lead = api_as(roles.LEAD_SOLUTION)
    r2 = lead.post(
        f"{API}/projects/{proj.pk}/adrs",
        {"title": "Cache Redis", "status": "ACCETTATA"},
        format="json",
    )
    assert r2.status_code == 201 and r2.json()["code"] == "ADR-002"
    assert r2.json()["decided_by_name"] is not None

    # PATCH senza expected_version -> 428; con version -> 200
    adr_id = r1.json()["id"]
    assert arch.patch(f"{API}/adrs/{adr_id}", {"status": "SUPERATA"}, format="json").status_code == 428
    upd = arch.patch(
        f"{API}/adrs/{adr_id}",
        {"status": "SUPERATA", "expected_version": r1.json()["version"]},
        format="json",
    )
    assert upd.status_code == 200 and upd.json()["status"] == "SUPERATA"


def test_integrazioni_deroghe_e_progetto_chiuso(api_as, proj):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)

    integ = arch.post(
        f"{API}/projects/{proj.pk}/integrations",
        {
            "source_system": "Portale Web",
            "target_system": "Core Banking",
            "protocol": "REST",
            "direction": "OUTBOUND",
        },
        format="json",
    )
    assert integ.status_code == 201

    der = arch.post(
        f"{API}/projects/{proj.pk}/derogations",
        {
            "standard_ref": "STD-API-02",
            "title": "Uso temporaneo SOAP",
            "rationale": "Sistema legacy non supporta REST",
            "expiry_date": "2027-06-30",
        },
        format="json",
    )
    assert der.status_code == 201
    der_id = der.json()["id"]
    der_ver = der.json()["version"]

    # Architect non decide sulla deroga
    assert (
        arch.post(
            f"{API}/derogations/{der_id}/decide",
            {"status": "APPROVATA", "expected_version": der_ver},
            format="json",
        ).status_code
        == 403
    )

    # Lead approva deroga
    dec = lead.post(
        f"{API}/derogations/{der_id}/decide",
        {"status": "APPROVATA", "notes": "Temporanea fino a Q2", "expected_version": der_ver},
        format="json",
    )
    assert dec.status_code == 200 and dec.json()["status"] == "APPROVATA"

    # Progetto CHIUSO blocca creazione/modifica (R5)
    proj.status = Project.Status.CHIUSO
    proj.save()
    assert (
        lead.post(
            f"{API}/projects/{proj.pk}/integrations",
            {"source_system": "A", "target_system": "B"},
            format="json",
        ).status_code
        == 400
    )
