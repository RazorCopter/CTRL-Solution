"""M6.B2 · Test dominio e API ciclo di vita E2E: Intake/Triage (R8), Fasi/Gate (R9–R11),
Riassegnazioni (R12), Correzione massiva (Q6), ApplicationCI e Stakeholder."""

from __future__ import annotations

import datetime as dt

import pytest

from assessments.models import VerificationSession
from catalog.models import CatalogVersion
from core import roles
from core.models import AdminAuditEvent
from domain import closure as closure_domain
from lifecycle.models import (
    ProjectAssignmentHistory,
    ProjectPhaseTransition,
    StageGateEvaluation,
)
from projects.models import LifecyclePhase, Project, ProjectStakeholder
from registry.models import ApplicationCI, Person

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture
def catalog_2026(db):
    return CatalogVersion.objects.get(code="2026.1")


# ── ApplicationCI & Stakeholder ────────────────────────────────────────────


def test_registry_applications_crud_e_delete_protetta(api_as, catalog_2026):
    # Monitoraggio e Architect in sola lettura
    assert api_as(roles.MONITORAGGIO).post(f"{API}/registry/applications", {"code": "CI-1", "name": "A"}).status_code == 403
    assert api_as(roles.SOLUTION_ARCHITECT).post(f"{API}/registry/applications", {"code": "CI-1", "name": "A"}).status_code == 403

    lead = api_as(roles.LEAD_SOLUTION)
    created = lead.post(
        f"{API}/registry/applications",
        {"code": "APM-100", "name": "Core Banking", "domain_area": "Core", "criticality": "ALTA"},
        format="json",
    )
    assert created.status_code == 201
    ci_id = created.json()["id"]
    ci_ver = created.json()["version"]

    # Non referenziata: DELETE elimina davvero
    res_del = lead.delete(f"{API}/registry/applications/{ci_id}", HTTP_IF_MATCH=f'W/"{ci_id}-{ci_ver}"')
    assert res_del.status_code == 200 and res_del.json()["deleted"] is True

    # Referenziata da un progetto: DELETE disattiva (active=False)
    ci2 = ApplicationCI.objects.create(code="APM-200", name="OpenBanking")
    proj = Project.objects.create(code="SOL-CI-1", name="P", catalog_version=catalog_2026)
    proj.applications.add(ci2)
    res_deact = lead.delete(
        f"{API}/registry/applications/{ci2.pk}", HTTP_IF_MATCH=f'W/"{ci2.pk}-{ci2.version}"'
    )
    assert res_deact.status_code == 200
    assert res_deact.json()["deleted"] is False and res_deact.json()["deactivated"] is True
    ci2.refresh_from_db()
    assert ci2.active is False


def test_stakeholder_crud_e_il012(api_as, catalog_2026, users):
    arch_user = users[roles.SOLUTION_ARCHITECT]
    person = Person.objects.create(full_name="Laura Verdi", kind=Person.Kind.ALTRO)
    proj = Project.objects.create(
        code="SOL-STK-1", name="P", owner=arch_user, catalog_version=catalog_2026, managed_in_app=False
    )

    # Monitoraggio non può aggiungere stakeholder
    assert api_as(roles.MONITORAGGIO).post(
        f"{API}/projects/{proj.pk}/stakeholders",
        {"person": str(person.pk), "role": "SECURITY"},
        format="json",
    ).status_code == 403

    arch = api_as(roles.SOLUTION_ARCHITECT)
    created = arch.post(
        f"{API}/projects/{proj.pk}/stakeholders",
        {"person": str(person.pk), "role": "SECURITY", "notes": "Referente CISO"},
        format="json",
    )
    assert created.status_code == 201
    stk_id = created.json()["id"]
    stk_ver = created.json()["version"]

    # IL-012: scrittura da UI marca managed_in_app=True
    proj.refresh_from_db()
    assert proj.managed_in_app is True

    # PATCH con lock ottimistico
    assert arch.patch(f"{API}/stakeholders/{stk_id}", {"notes": "x"}, format="json").status_code == 428
    patched = arch.patch(
        f"{API}/stakeholders/{stk_id}",
        {"notes": "Aggiornato", "expected_version": stk_ver},
        format="json",
    )
    assert patched.status_code == 200 and patched.json()["notes"] == "Aggiornato"

    # DELETE con lock ottimistico
    new_ver = patched.json()["version"]
    deleted = arch.delete(f"{API}/stakeholders/{stk_id}", HTTP_IF_MATCH=f'W/"{stk_id}-{new_ver}"')
    assert deleted.status_code == 204
    assert ProjectStakeholder.objects.filter(project=proj).count() == 0


# ── R8: Intake & Triage (G1) ───────────────────────────────────────────────


def test_intake_e_triage_g1_completo_r8_r3(api_as, catalog_2026, registry, users, today):
    # Monitoraggio non può aprire intake
    assert api_as(roles.MONITORAGGIO).post(f"{API}/intake", {"name": "X"}, format="json").status_code == 403

    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)
    ci = ApplicationCI.objects.create(code="APM-INT", name="CRM Rete")

    res = arch.post(
        f"{API}/intake",
        {
            "name": "Nuovo CRM Rete",
            "demand_id": "DEM-2026-88",
            "intake_requester": "Direzione Rete",
            "intake_reason": "Rinnovo piattaforma",
            "intake_priority": "ALTA",
            "change_office": str(registry["office"].pk),
            "pm": str(registry["pm"].pk),
            "applications": [str(ci.pk)],
        },
        format="json",
    )
    assert res.status_code == 201
    body = res.json()
    proj_id = body["id"]
    ver = body["version"]
    assert body["code"].startswith("TKT-")
    assert body["status"] == "BOZZA"
    assert body["lifecycle_phase"] == "INTAKE"
    assert body["triage_status"] == "DA_VALUTARE"
    assert body["managed_in_app"] is True

    # Coda intake lo elenca, ma NON compare nella lista /projects finché è in INTAKE
    queue = lead.get(f"{API}/intake").json()
    items = queue["results"] if isinstance(queue, dict) else queue
    assert any(p["id"] == proj_id for p in items)
    projects_list = lead.get(f"{API}/projects").json()
    p_items = projects_list["results"] if isinstance(projects_list, dict) else projects_list
    assert not any(p["id"] == proj_id for p in p_items)

    # Architect non può fare triage
    assert arch.post(
        f"{API}/intake/{proj_id}/triage",
        {"decision": "ACCETTATA", "expected_version": ver},
        format="json",
    ).status_code == 403

    # Lock ottimistico mancante -> 428
    assert lead.post(
        f"{API}/intake/{proj_id}/triage", {"decision": "IN_ATTESA", "notes": "Attesa budget"}, format="json"
    ).status_code == 428

    # R8: rifiuto/attesa richiede motivo >= 5 char
    assert lead.post(
        f"{API}/intake/{proj_id}/triage",
        {"decision": "IN_ATTESA", "notes": "no", "expected_version": ver},
        format="json",
    ).status_code == 400

    # R8 + R3: accettazione senza first_verification_date o con data passata -> 400
    assert lead.post(
        f"{API}/intake/{proj_id}/triage",
        {"decision": "ACCETTATA", "owner": users[roles.SOLUTION_ARCHITECT].pk, "expected_version": ver},
        format="json",
    ).status_code == 400
    assert lead.post(
        f"{API}/intake/{proj_id}/triage",
        {
            "decision": "ACCETTATA",
            "owner": users[roles.SOLUTION_ARCHITECT].pk,
            "first_verification_date": (today - D(days=1)).isoformat(),
            "expected_version": ver,
        },
        format="json",
    ).status_code == 400

    # Accettazione valida G1
    accepted = lead.post(
        f"{API}/intake/{proj_id}/triage",
        {
            "decision": "ACCETTATA",
            "owner": users[roles.SOLUTION_ARCHITECT].pk,
            "first_verification_date": (today + D(days=10)).isoformat(),
            "notes": "Ingaggio confermato dal Lead",
            "expected_version": ver,
        },
        format="json",
    )
    assert accepted.status_code == 200
    acc = accepted.json()
    assert acc["code"].startswith("SOL-")
    assert acc["status"] == "ATTIVO"
    assert acc["lifecycle_phase"] == "ANALISI"
    assert acc["triage_status"] == "ACCETTATA"
    assert acc["next_verification"] == {"date": (today + D(days=10)).isoformat(), "state": "OK"}

    # Dopo promozione G1 compare nella lista /projects con codice SOL-
    projects_after = lead.get(f"{API}/projects").json()
    p_after = projects_after["results"] if isinstance(projects_after, dict) else projects_after
    assert any(p["id"] == proj_id and p["code"].startswith("SOL-") for p in p_after)

    proj = Project.objects.get(pk=proj_id)
    assert proj.controls.count() == 15
    first_sess = proj.sessions.get()
    assert first_sess.status == VerificationSession.Status.PIANIFICATA
    assert first_sess.lifecycle_phase == LifecyclePhase.ANALISI
    assert ProjectAssignmentHistory.objects.filter(project=proj).count() == 1
    assert StageGateEvaluation.objects.filter(
        project=proj, gate_code=StageGateEvaluation.GateCode.G1_INTAKE, status=StageGateEvaluation.Status.APPROVATO
    ).exists()

    # Sessione modificabile nella sua lifecycle_phase via PATCH (correzione #6)
    sess_patch = arch.patch(
        f"{API}/sessions/{first_sess.pk}",
        {"lifecycle_phase": LifecyclePhase.SOLUTION_DESIGN, "expected_version": first_sess.version},
        format="json",
    )
    assert sess_patch.status_code == 200
    assert sess_patch.json()["lifecycle_phase"] == LifecyclePhase.SOLUTION_DESIGN


# ── R9, R10, R11: Fasi, Gate, Override & Ritorno ───────────────────────────


def test_fasi_gate_override_e_ritorno_r9_r10_r11(api_as, catalog_2026, users, today):
    arch_user = users[roles.SOLUTION_ARCHITECT]
    arch = api_as(roles.SOLUTION_ARCHITECT)
    lead = api_as(roles.LEAD_SOLUTION)

    proj = Project.objects.create(
        code="SOL-GATE-1",
        name="Progetto Gate",
        owner=arch_user,
        status=Project.Status.ATTIVO,
        lifecycle_phase=LifecyclePhase.ANALISI,
        catalog_version=catalog_2026,
    )

    # Gate G2 non soddisfatto (mancano controlli, stakeholder, CI)
    gate_eval = arch.get(f"{API}/projects/{proj.pk}/gates/G2_ANALISI").json()
    assert gate_eval["can_pass"] is False

    # Avanzamento senza override -> 400
    assert arch.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"expected_version": proj.version},
        format="json",
    ).status_code == 400

    # Architect non può fare override -> 400
    assert arch.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"override": True, "notes": "Motivo valido lungo", "expected_version": proj.version},
        format="json",
    ).status_code == 400

    # Lead override con motivo < 5 char -> 400
    assert lead.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"override": True, "notes": "ok", "expected_version": proj.version},
        format="json",
    ).status_code == 400

    # Lead override valido -> avanza a SOLUTION_DESIGN con riserva + audit gate.overridden
    adv = lead.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"override": True, "notes": "Avvio design urgente concordato", "expected_version": proj.version},
        format="json",
    )
    assert adv.status_code == 200
    assert adv.json()["lifecycle_phase"] == LifecyclePhase.SOLUTION_DESIGN
    assert AdminAuditEvent.objects.filter(action="gate.overridden", target_id=str(proj.pk)).exists()

    # R11: ritorno a fase precedente richiede motivo >= 5 char
    ver = adv.json()["version"]
    assert arch.post(
        f"{API}/projects/{proj.pk}/phase/revert",
        {"target_phase": LifecyclePhase.ANALISI, "reason": "no", "expected_version": ver},
        format="json",
    ).status_code == 400
    # R11: progetto ATTIVO non può tornare a INTAKE
    assert arch.post(
        f"{API}/projects/{proj.pk}/phase/revert",
        {"target_phase": LifecyclePhase.INTAKE, "reason": "Ritorno non valido", "expected_version": ver},
        format="json",
    ).status_code == 400
    # R11: ritorno valido ad ANALISI
    rev = arch.post(
        f"{API}/projects/{proj.pk}/phase/revert",
        {"target_phase": LifecyclePhase.ANALISI, "reason": "Nuovi requisiti emersi", "expected_version": ver},
        format="json",
    )
    assert rev.status_code == 200 and rev.json()["lifecycle_phase"] == LifecyclePhase.ANALISI

    # R9: progetto SOSPESO congela le transizioni
    proj.refresh_from_db()
    proj.status = Project.Status.SOSPESO
    proj.save()
    assert lead.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"override": True, "notes": "Tentativo su sospeso", "expected_version": proj.version},
        format="json",
    ).status_code == 400

    # R10: G6 (GO_LIVE -> CHIUSURA) non aggirabile neanche con override Lead
    proj.status = Project.Status.ATTIVO
    proj.lifecycle_phase = LifecyclePhase.GO_LIVE
    proj.save()
    assert lead.post(
        f"{API}/projects/{proj.pk}/phase/advance",
        {"override": True, "notes": "Tentativo bypass R5", "expected_version": proj.version},
        format="json",
    ).status_code == 400


def test_r9_chiusura_r5_aggiorna_lifecycle_phase_a_chiusura(catalog_2026, users, today):
    """R9: la chiusura formale R5 porta automaticamente lifecycle_phase a CHIUSURA e registra G6."""
    from assessments.models import ControlAssessment, Outcome
    from projects.models import ProjectControl

    lead = users[roles.LEAD_SOLUTION]
    proj = Project.objects.create(
        code="SOL-R9-CLOSE",
        name="Chiusura R9",
        owner=lead,
        status=Project.Status.ATTIVO,
        lifecycle_phase=LifecyclePhase.GO_LIVE,
        catalog_version=catalog_2026,
    )
    for d in catalog_2026.definitions.all():
        ProjectControl.objects.create(project=proj, definition=d, applicable=True)
    sess = VerificationSession.objects.create(
        project=proj, seq=1, status=VerificationSession.Status.ESEGUITA, executed_date=today
    )
    for pc in proj.controls.all():
        ControlAssessment.objects.create(session=sess, project_control=pc, outcome=Outcome.CONFORME)

    closure_domain.close_project(proj, lead, notes="Chiusura OK", on=today)
    proj.refresh_from_db()
    assert proj.status == Project.Status.CHIUSO
    assert proj.lifecycle_phase == LifecyclePhase.CHIUSURA
    assert ProjectPhaseTransition.objects.filter(
        project=proj, to_phase=LifecyclePhase.CHIUSURA
    ).exists()
    assert StageGateEvaluation.objects.filter(
        project=proj, gate_code=StageGateEvaluation.GateCode.G6_CHIUSURA, status=StageGateEvaluation.Status.APPROVATO
    ).exists()


# ── R12: Riassegnazione & Q6: Correzione Massiva ───────────────────────────


def test_riassegnazione_r12_e_correzione_massiva_q6(api_as, catalog_2026, users, make_user):
    arch1 = users[roles.SOLUTION_ARCHITECT]
    arch2 = make_user("arch2.m6", roles.SOLUTION_ARCHITECT)
    proj = Project.objects.create(
        code="SOL-ASS-1",
        name="Progetto Assegnazione",
        owner=arch1,
        status=Project.Status.ATTIVO,
        lifecycle_phase=LifecyclePhase.ANALISI,
        catalog_version=catalog_2026,
    )

    # Architect non può riassegnare
    assert api_as(roles.SOLUTION_ARCHITECT).post(
        f"{API}/projects/{proj.pk}/assignments",
        {"owner": arch2.pk, "reason": "Cambio owner", "expected_version": proj.version},
        format="json",
    ).status_code == 403

    lead = api_as(roles.LEAD_SOLUTION)
    # R12: motivo < 5 char rifiutato su progetto ATTIVO
    assert lead.post(
        f"{API}/projects/{proj.pk}/assignments",
        {"owner": arch2.pk, "reason": "ok", "expected_version": proj.version},
        format="json",
    ).status_code == 400

    res = lead.post(
        f"{API}/projects/{proj.pk}/assignments",
        {"owner": arch2.pk, "co_architects": [arch1.pk], "reason": "Bilanciamento carico team", "expected_version": proj.version},
        format="json",
    )
    assert res.status_code == 201
    proj.refresh_from_db()
    assert proj.owner_id == arch2.pk
    assert list(proj.co_architects.values_list("pk", flat=True)) == [arch1.pk]

    # Q6: correzione massiva fasi post-migrazione
    assert api_as(roles.SOLUTION_ARCHITECT).post(
        f"{API}/lifecycle/phases/bulk-correct",
        {"reason": "Allineamento", "items": [{"project": str(proj.pk), "lifecycle_phase": "TEST"}]},
        format="json",
    ).status_code == 403

    bulk = lead.post(
        f"{API}/lifecycle/phases/bulk-correct",
        {
            "reason": "Allineamento post-migrazione Q6",
            "items": [{"project": str(proj.pk), "lifecycle_phase": LifecyclePhase.TEST}],
        },
        format="json",
    )
    assert bulk.status_code == 200
    assert bulk.json()["results"][0]["changed"] is True
    proj.refresh_from_db()
    assert proj.lifecycle_phase == LifecyclePhase.TEST
    assert ProjectPhaseTransition.objects.filter(
        project=proj, gate_outcome=ProjectPhaseTransition.GateOutcome.FORZATO_LEAD
    ).exists()

    # Endpoint dettaglio lifecycle aggrega tutto
    detail = lead.get(f"{API}/projects/{proj.pk}/lifecycle")
    assert detail.status_code == 200
    body = detail.json()
    assert body["lifecycle_phase"] == LifecyclePhase.TEST
    assert body["next_gate"]["gate_code"] == StageGateEvaluation.GateCode.G5_TEST
    assert len(body["assignments"]) == 1
    assert len(body["transitions"]) >= 1
