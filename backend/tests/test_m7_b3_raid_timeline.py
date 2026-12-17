"""M7.B3 · Test RAID Log, Verbali Riunioni & Timeline Progetto (whitelist, correzione #3)."""

from __future__ import annotations

import datetime as dt

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from catalog.models import CatalogVersion
from core import roles
from core.models import AdminAuditEvent
from projects.models import Project
from registry.models import Person

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def proj(db, users):
    cat = CatalogVersion.objects.get(code="2026.1")
    return Project.objects.create(
        code="SOL-M7B3-001",
        name="Progetto RAID & Timeline",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=cat,
        managed_in_app=False,
    )


def test_raid_crud_autonumbering_e_permessi(api_as, proj, today):
    person = Person.objects.create(full_name="Referente RAID", kind=Person.Kind.PM)

    # Monitoraggio in sola lettura
    assert (
        api_as(roles.MONITORAGGIO)
        .post(f"{API}/projects/{proj.pk}/raid", {"kind": "RISK", "title": "Rischio"})
        .status_code
        == 403
    )

    arch = api_as(roles.SOLUTION_ARCHITECT)
    r = arch.post(
        f"{API}/projects/{proj.pk}/raid",
        {
            "kind": "RISK",
            "title": "Ritardo fornitore",
            "severity": "ALTA",
            "owner": str(person.pk),
            "due_date": (today + dt.timedelta(days=15)).isoformat(),
            "mitigation_plan": "Allineamento settimanale",
        },
        format="json",
    )
    assert r.status_code == 201
    body = r.json()
    assert body["code"] == "R-001"
    assert body["status"] == "APERTO"

    proj.refresh_from_db()
    assert proj.managed_in_app is True

    # PATCH con lock ottimistico
    assert arch.patch(f"{API}/raid/{body['id']}", {"status": "IN_CORSO"}, format="json").status_code == 428
    upd = arch.patch(
        f"{API}/raid/{body['id']}",
        {"status": "MITIGATO", "expected_version": body["version"]},
        format="json",
    )
    assert upd.status_code == 200 and upd.json()["status"] == "MITIGATO"

    # Filtri list
    filtered = arch.get(f"{API}/projects/{proj.pk}/raid", {"kind": "RISK", "status": "MITIGATO"}).json()
    assert len(filtered) == 1


def test_verbale_upload_download_e_generazione_azione_raid(api_as, proj, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    pdf = SimpleUploadedFile("sal_01.pdf", b"%PDF-1.4\n%sal", content_type="application/pdf")
    m = arch.post(
        f"{API}/projects/{proj.pk}/minutes",
        {
            "meeting_date": today.isoformat(),
            "title": "SAL Architetturale #1",
            "attendees": "Arch, PM, Security",
            "summary": "Approvato schema eventi",
            "file": pdf,
        },
        format="multipart",
    )
    assert m.status_code == 201
    minute_id = m.json()["id"]

    # Download sicuro
    dl = api_as(roles.MONITORAGGIO).get(f"{API}/minutes/{minute_id}/download")
    assert dl.status_code == 200
    assert dl["X-Content-Type-Options"] == "nosniff"
    assert b"%PDF-1.4" in b"".join(dl.streaming_content)

    # Crea azione RAID collegata al verbale
    act = arch.post(
        f"{API}/minutes/{minute_id}/create-action",
        {"title": "Condividere XSD", "severity": "MEDIA"},
        format="json",
    )
    assert act.status_code == 201
    assert act.json()["kind"] == "ACTION"
    assert act.json()["code"] == "A-001"
    assert act.json()["source_minute"] == minute_id
    assert act.json()["source_minute_title"] == "SAL Architetturale #1"


def test_timeline_whitelist_esclude_eventi_admin_per_portfolio_read(api_as, proj, users, today):
    """Correzione #3: un utente con il solo portfolio.read vede gli eventi di progetto
    ma NON vede mai eventi admin/utenti/backup/import/auth."""
    arch = api_as(roles.SOLUTION_ARCHITECT)
    arch.post(
        f"{API}/projects/{proj.pk}/raid",
        {"kind": "ISSUE", "title": "Issue di test"},
        format="json",
    )

    # Simula eventi amministrativi (anche con target_id/details che citano il progetto!)
    forbidden_actions = [
        "auth.login",
        "user.created",
        "user.password_reset",
        "role.capabilities_updated",
        "backup.created",
        "import.applied",
        "kpi.settings_changed",
    ]
    for action in forbidden_actions:
        AdminAuditEvent.record(
            action,
            "System",
            str(proj.pk),
            "evento-admin",
            {"project": proj.code, "secret": "non-deve-apparire"},
            actor=users[roles.ADMIN],
        )

    # Utente con solo portfolio.read (Monitoraggio)
    mon = api_as(roles.MONITORAGGIO)
    tl = mon.get(f"{API}/projects/{proj.pk}/timeline")
    assert tl.status_code == 200
    events = tl.json()["events"]
    titles = [e["title"] for e in events]

    # Gli eventi di progetto compaiono
    assert any("Issue di test" in t for t in titles)
    assert any(t == "raid.created" for t in titles)

    # Nessun evento amministrativo compare mai
    for forbidden in forbidden_actions:
        assert forbidden not in titles
    assert "non-deve-apparire" not in str(events)
