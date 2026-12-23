"""M12 Task 6 — Sincronizzazione CI da Distinta: codice univoco, nessuna rimozione, CI orfani."""

from __future__ import annotations

import pytest

from core import roles
from core.models import AdminAuditEvent
from domain import census
from registry.models import ApplicationCI

pytestmark = pytest.mark.django_db
API = "/api/v1"

LONG_PREFIX = "Piattaforma di integrazione applicativa del canale digitale "  # > 40 caratteri
LONG_A = LONG_PREFIX + "retail"
LONG_B = LONG_PREFIX + "corporate"


def test_codice_generato_univoco_e_deterministico_per_nomi_lunghi():
    assert LONG_A[:40] == LONG_B[:40]  # il vecchio schema li faceva collidere
    code_a, code_b = census.generated_ci_code(LONG_A), census.generated_ci_code(LONG_B)
    assert code_a != code_b
    assert len(code_a) <= 40 and len(code_b) <= 40
    assert census.generated_ci_code(LONG_A) == code_a
    assert census.generated_ci_code("  " + LONG_A.upper() + " ") == code_a  # normalizzato


def test_nomi_lunghi_con_stesso_prefisso_creano_due_ci_distinti(project):
    result = census.sync_distinta_cis(project, [LONG_A, LONG_B])
    assert result["synced"] == 2 and result["created"] == 2
    assert ApplicationCI.objects.filter(name__in=[LONG_A, LONG_B]).count() == 2
    assert project.applications.count() == 2
    # idempotente: una seconda sincronizzazione non crea né duplica
    again = census.sync_distinta_cis(project, [LONG_A, LONG_B])
    assert again["created"] == 0 and project.applications.count() == 2


def test_con_id_distinta_usa_codice_dist_id(project):
    result = census.sync_distinta_cis(
        project, [{"id": 4711, "name": LONG_A}, {"id": 4712, "name": LONG_B}]
    )
    assert result["created"] == 2
    assert set(project.applications.values_list("code", flat=True)) == {"DIST-4711", "DIST-4712"}
    # Distinta rinomina il CI: stesso id → stesso CI, nessun duplicato
    census.sync_distinta_cis(project, [{"id": 4711, "name": "Nome rinominato"}])
    assert ApplicationCI.objects.filter(code="DIST-4711").count() == 1
    assert ApplicationCI.objects.count() == 2


def test_ci_legacy_creato_con_vecchio_schema_viene_riusato_per_nome(project):
    legacy = ApplicationCI.objects.create(code=LONG_A[:40], name=LONG_A, domain_area="Distinta")
    result = census.sync_distinta_cis(project, [{"id": 99, "name": LONG_A}])
    assert result["created"] == 0
    assert list(project.applications.all()) == [legacy]
    legacy.refresh_from_db()
    assert legacy.code == LONG_A[:40]  # nessuna modifica distruttiva ai record esistenti


def test_ci_legacy_non_viene_piu_agganciato_per_solo_prefisso(project):
    legacy = ApplicationCI.objects.create(code=LONG_A[:40], name=LONG_A, domain_area="Distinta")
    census.sync_distinta_cis(project, [LONG_B])
    assert legacy not in project.applications.all()
    created = project.applications.get()
    assert created.name == LONG_B and created.code != legacy.code


def test_ci_non_in_distinta_riportati_come_orfani_e_non_rimossi(project):
    manual = ApplicationCI.objects.create(code="APM-1", name="CRM Rete")
    project.applications.add(manual)
    census.sync_distinta_cis(project, ["Core Banking", "Gateway Pagamenti"])
    gone = project.applications.get(name="Gateway Pagamenti")

    result = census.sync_distinta_cis(project, ["Core Banking"])
    orphans = {o["code"]: o for o in result["orphans"]}
    assert set(orphans) == {"APM-1", gone.code}
    assert orphans["APM-1"]["from_distinta"] is False
    assert orphans[gone.code]["from_distinta"] is True
    # nessuna rimozione automatica
    assert project.applications.count() == 3
    event = AdminAuditEvent.objects.filter(action="project.distinta_cis_synced").latest("created_at")
    assert set(event.details["orphans"]) == {"APM-1", gone.code}


def test_elenco_distinta_vuoto_non_rimuove_nulla_e_riporta_tutto(project):
    census.sync_distinta_cis(project, ["Core Banking"])
    result = census.sync_distinta_cis(project, [])
    assert result["synced"] == 0 and len(result["orphans"]) == 1
    assert project.applications.count() == 1


def test_sync_non_richiesta_non_calcola_orfani(project):
    project.applications.add(ApplicationCI.objects.create(code="APM-2", name="Altro"))
    assert census.sync_distinta_cis(project, None) == {"synced": 0, "created": 0, "orphans": []}


def test_api_patch_restituisce_orfani_e_accetta_stringhe_e_oggetti(api_as, project):
    lead = api_as(roles.LEAD_SOLUTION)
    manual = ApplicationCI.objects.create(code="APM-9", name="Anagrafica Clienti")
    project.applications.add(manual)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {
            "distinta_cis": [{"id": 7, "name": "Core Banking"}, "Gateway Pagamenti"],
            "expected_version": project.version,
        },
        format="json",
    )
    assert res.status_code == 200, res.content
    sync = res.json()["distinta_sync"]
    assert sync["synced"] == 2 and sync["created"] == 2
    assert [o["code"] for o in sync["orphans"]] == ["APM-9"]
    assert {a["code"] for a in res.json()["applications"]} >= {"APM-9", "DIST-7"}

    # PATCH senza distinta_cis: nessun campo distinta_sync
    version = res.json()["version"]
    res2 = lead.patch(
        f"{API}/projects/{project.pk}", {"description": "x", "expected_version": version}, format="json"
    )
    assert res2.status_code == 200, res2.content
    assert "distinta_sync" not in res2.json()

    bad = lead.patch(
        f"{API}/projects/{project.pk}",
        {"distinta_cis": [{"id": 0, "name": "X"}], "expected_version": res2.json()["version"]},
        format="json",
    )
    assert bad.status_code == 400

