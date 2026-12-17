"""M8.B1 · Test Effort del Solution (R13, IL-043, separazione effort.view_aggregate vs effort.view_team)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from catalog.models import CatalogVersion
from core import roles
from lifecycle.models import EffortActivity, EffortEntry
from projects.models import Project

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture
def proj(db, users):
    cat = CatalogVersion.objects.get(code="2026.1")
    return Project.objects.create(
        code="SOL-M8-001",
        name="Progetto Effort",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=cat,
        managed_in_app=False,
    )


def test_r13_limiti_ore_e_vincolo_db(api_as, proj, users, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)

    # Ore <= 0 o > 24 -> 400 (R13)
    for bad in ("0.00", "-1.50", "24.25"):
        res = arch.post(
            f"{API}/effort/entries",
            {
                "project": str(proj.pk),
                "work_date": today.isoformat(),
                "activity": EffortActivity.ANALISI,
                "hours": bad,
            },
            format="json",
        )
        assert res.status_code == 400

    # CheckConstraint DB
    with pytest.raises(IntegrityError), transaction.atomic():
        EffortEntry.objects.create(
            project=proj,
            user=users[roles.SOLUTION_ARCHITECT],
            work_date=today,
            activity=EffortActivity.ANALISI,
            hours=Decimal("25.00"),
        )


def test_stima_consuntivo_lock_ottimistico_e_il043(api_as, proj, users, make_user, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)
    mon = api_as(roles.MONITORAGGIO)

    # 1. Stima pianificata su progetto
    est = arch.put(
        f"{API}/projects/{proj.pk}/effort",
        {"activity": EffortActivity.DESIGN, "planned_hours": "16.00", "notes": "Stima iniziale"},
        format="json",
    )
    assert est.status_code == 200
    proj.refresh_from_db()
    assert proj.managed_in_app is True

    # 2. Architect registra consuntivo
    e1 = arch.post(
        f"{API}/effort/entries",
        {
            "project": str(proj.pk),
            "work_date": today.isoformat(),
            "activity": EffortActivity.DESIGN,
            "hours": "6.50",
            "notes": "Redazione Solution Design",
        },
        format="json",
    )
    assert e1.status_code == 201
    entry_id = e1.json()["id"]
    ver = e1.json()["version"]

    # 3. Lead registra consuntivo sullo stesso progetto
    e2 = lead.post(
        f"{API}/effort/entries",
        {
            "project": str(proj.pk),
            "work_date": today.isoformat(),
            "activity": EffortActivity.REVIEW,
            "hours": "2.00",
        },
        format="json",
    )
    assert e2.status_code == 201

    # 4. PATCH con lock ottimistico (428 senza version)
    assert arch.patch(f"{API}/effort/entries/{entry_id}", {"hours": "7.00"}, format="json").status_code == 428
    upd = arch.patch(
        f"{API}/effort/entries/{entry_id}",
        {"hours": "7.00", "expected_version": ver},
        format="json",
    )
    assert upd.status_code == 200 and upd.json()["hours"] == "7.00"

    # 5. Architect non può vedere/modificare riga altrui -> 403/404
    assert (
        arch.patch(
            f"{API}/effort/entries/{e2.json()['id']}",
            {"hours": "1.00", "expected_version": e2.json()["version"]},
            format="json",
        ).status_code
        in (403, 404)
    )

    # 6. Correzione #4 + IL-043: Monitoraggio vede aggregati progetto/attività, MAI dettaglio persona
    mon_proj = mon.get(f"{API}/projects/{proj.pk}/effort")
    assert mon_proj.status_code == 200
    body_mon = mon_proj.json()
    assert body_mon["planned_hours_total"] == "16.00"
    assert body_mon["actual_hours_total"] == "9.00"
    assert body_mon["delta_hours_total"] == "-7.00"
    assert body_mon["entries"] == []  # nessuna riga nominativa per Monitoraggio
    assert mon.get(f"{API}/effort/team").status_code == 403
    assert arch.get(f"{API}/effort/team").status_code == 403
    assert mon.post(
        f"{API}/effort/entries",
        {
            "project": str(proj.pk),
            "work_date": today.isoformat(),
            "activity": EffortActivity.ANALISI,
            "hours": "1.00",
        },
        format="json",
    ).status_code == 403

    # 7. Lead vede /effort/team in ordine alfabetico, solo dati fattuali (IL-043)
    team = lead.get(f"{API}/effort/team")
    assert team.status_code == 200
    team_body = team.json()
    assert "non una valutazione" in team_body["note"]
    names = [m["name"].lower() for m in team_body["members"]]
    assert names == sorted(names)
    for m in team_body["members"]:
        assert "iaa" not in m and "score" not in m and "rank" not in m

    # 8. Progetto CHIUSO blocca nuove registrazioni
    proj.status = Project.Status.CHIUSO
    proj.save()
    assert (
        arch.post(
            f"{API}/effort/entries",
            {
                "project": str(proj.pk),
                "work_date": (today - dt.timedelta(days=1)).isoformat(),
                "activity": EffortActivity.SUPPORTO,
                "hours": "1.00",
            },
            format="json",
        ).status_code
        == 400
    )
