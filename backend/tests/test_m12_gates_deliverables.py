"""M12 · Task 2 · Gate G3/G4/G5 legati ai deliverable (Solution Design, ADR, integrazioni,
evidenze di test, deroghe scadute) e flag `blocking` negli item di checklist (default D2)."""

from __future__ import annotations

import datetime as dt

import pytest

from assessments.models import ControlAssessment, Evidence, Outcome, VerificationSession
from catalog.models import CatalogVersion
from core import roles
from core.exceptions import RuleViolation
from domain import lifecycle
from domain import sessions as session_domain
from lifecycle.models import (
    ArchitecturalDecision,
    ProjectIntegration,
    SolutionDesign,
    StandardDerogation,
)
from projects.models import LifecyclePhase, Project, ProjectControl

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


def _item(evaluation: dict, key: str) -> dict:
    return next(i for i in evaluation["items"] if i["key"] == key)


def _project(users, phase: str, **extra) -> Project:
    return Project.objects.create(
        code=f"SOL-M12-{phase[:4]}",
        name=f"Progetto gate {phase}",
        description="Descrizione architetturale",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        lifecycle_phase=phase,
        catalog_version=CatalogVersion.objects.get(code="2026.1"),
        **extra,
    )


def _planned_session(project: Project, today) -> VerificationSession:
    return VerificationSession.objects.create(
        project=project, seq=1, status=VerificationSession.Status.PIANIFICATA, planned_date=today + D(days=7)
    )


def _executed_session(project: Project, today) -> ControlAssessment:
    definition = CatalogVersion.objects.get(code="2026.1").definitions.first()
    pc = ProjectControl.objects.create(project=project, definition=definition, applicable=True)
    session = VerificationSession.objects.create(
        project=project, seq=1, status=VerificationSession.Status.ESEGUITA, executed_date=today
    )
    return ControlAssessment.objects.create(session=session, project_control=pc, outcome=Outcome.CONFORME)


def _approved_design(project: Project, user) -> SolutionDesign:
    return SolutionDesign.objects.create(
        project=project,
        version_label="v1.0",
        title="SD",
        status=SolutionDesign.Status.APPROVATO,
        approved_by=user,
    )


# ── G3 · Design ────────────────────────────────────────────────────────────


def test_g3_richiede_solution_design_approvato(users, today):
    project = _project(users, LifecyclePhase.SOLUTION_DESIGN)
    _planned_session(project, today)

    ev = lifecycle.evaluate_gate(project, "G3_DESIGN")
    sd = _item(ev, "solution_design_approved")
    assert sd["ok"] is False and sd["blocking"] is True
    assert ev["can_pass"] is False
    assert any("Solution Design" in b for b in ev["blocking"])

    # Un SD in bozza o in review non basta
    draft = SolutionDesign.objects.create(project=project, version_label="v0.1", title="Bozza")
    assert _item(lifecycle.evaluate_gate(project, "G3_DESIGN"), "solution_design_approved")["ok"] is False
    draft.status = SolutionDesign.Status.IN_REVIEW
    draft.save()
    assert _item(lifecycle.evaluate_gate(project, "G3_DESIGN"), "solution_design_approved")["ok"] is False

    _approved_design(project, users[roles.LEAD_SOLUTION])
    ev = lifecycle.evaluate_gate(project, "G3_DESIGN")
    assert _item(ev, "solution_design_approved")["ok"] is True
    assert ev["can_pass"] is True and ev["blocking"] == []


def test_g3_adr_in_proposta_blocca(users, today):
    project = _project(users, LifecyclePhase.SOLUTION_DESIGN)
    _planned_session(project, today)
    _approved_design(project, users[roles.LEAD_SOLUTION])
    adr = ArchitecturalDecision.objects.create(project=project, code="ADR-001", title="Kafka")

    ev = lifecycle.evaluate_gate(project, "G3_DESIGN")
    item = _item(ev, "no_open_adr")
    assert item["ok"] is False and "ADR-001" in item["detail"]
    assert ev["can_pass"] is False

    for status in (ArchitecturalDecision.Status.ACCETTATA, ArchitecturalDecision.Status.SUPERATA):
        adr.status = status
        adr.save()
        assert _item(lifecycle.evaluate_gate(project, "G3_DESIGN"), "no_open_adr")["ok"] is True
    assert lifecycle.evaluate_gate(project, "G3_DESIGN")["can_pass"] is True


def test_avanzamento_g3_senza_sd_rifiutato_poi_consentito_con_override_lead(api_as, users, today):
    project = _project(users, LifecyclePhase.SOLUTION_DESIGN)
    _planned_session(project, today)

    # Dominio: RuleViolation R10 senza override
    with pytest.raises(RuleViolation) as exc:
        lifecycle.advance_phase(project, users[roles.SOLUTION_ARCHITECT])
    assert exc.value.extra["rule"] == "R10"

    # API: 400 senza override, anche per l'owner
    arch = api_as(roles.SOLUTION_ARCHITECT)
    denied = arch.post(
        f"{API}/projects/{project.pk}/phase/advance", {"expected_version": project.version}, format="json"
    )
    assert denied.status_code == 400 and denied.json()["code"] == "regola-r10"
    # L'Architect non ha gates.override
    assert (
        arch.post(
            f"{API}/projects/{project.pk}/phase/advance",
            {"override": True, "notes": "Procedo comunque", "expected_version": project.version},
            format="json",
        ).status_code
        == 400
    )

    # Lead con override + motivo: ammesso
    lead = api_as(roles.LEAD_SOLUTION)
    adv = lead.post(
        f"{API}/projects/{project.pk}/phase/advance",
        {"override": True, "notes": "SD in approvazione, avvio build concordato", "expected_version": project.version},
        format="json",
    )
    assert adv.status_code == 200
    assert adv.json()["lifecycle_phase"] == LifecyclePhase.REALIZZAZIONE


def test_avanzamento_g3_con_sd_approvato_senza_override(users, today):
    project = _project(users, LifecyclePhase.SOLUTION_DESIGN)
    _planned_session(project, today)
    _approved_design(project, users[roles.LEAD_SOLUTION])
    updated = lifecycle.advance_phase(project, users[roles.SOLUTION_ARCHITECT])
    assert updated.lifecycle_phase == LifecyclePhase.REALIZZAZIONE


# ── G4 · Build (integrazioni: avviso non bloccante, D2) ────────────────────


def test_g4_integrazioni_assenti_e_solo_avviso(users, today):
    project = _project(users, LifecyclePhase.REALIZZAZIONE)
    _executed_session(project, today)

    ev = lifecycle.evaluate_gate(project, "G4_BUILD")
    item = _item(ev, "integrations_censite")
    assert item["ok"] is False and item["blocking"] is False and item["detail"]
    assert ev["can_pass"] is True and ev["blocking"] == []
    # Gli item esistenti restano bloccanti
    assert _item(ev, "executed_session")["blocking"] is True

    ProjectIntegration.objects.create(project=project, source_system="A", target_system="B")
    ev = lifecycle.evaluate_gate(project, "G4_BUILD")
    assert _item(ev, "integrations_censite")["ok"] is True
    assert ev["can_pass"] is True


def test_g4_avviso_non_maschera_i_blocchi_reali(users):
    project = _project(users, LifecyclePhase.REALIZZAZIONE)
    ev = lifecycle.evaluate_gate(project, "G4_BUILD")
    assert ev["can_pass"] is False
    # Il messaggio dell'avviso non compare tra i bloccanti
    assert all("integrazion" not in b.lower() for b in ev["blocking"])
    assert len(ev["blocking"]) == 1


# ── G5 · Test (evidenze e deroghe scadute bloccanti, D2) ───────────────────


def _g5_project(users, today) -> tuple[Project, ControlAssessment]:
    project = _project(users, LifecyclePhase.TEST, golive_planned_date=today + D(days=30))
    return project, _executed_session(project, today)


def test_g5_richiede_evidenza_sulla_ultima_sessione(users, today):
    project, assessment = _g5_project(users, today)

    ev = lifecycle.evaluate_gate(project, "G5_TEST")
    item = _item(ev, "test_evidence")
    assert item["ok"] is False and item["blocking"] is True
    assert ev["can_pass"] is False

    Evidence.objects.create(
        assessment=assessment, kind=Evidence.Kind.LINK, title="Report test", url="https://example.org/t"
    )
    ev = lifecycle.evaluate_gate(project, "G5_TEST")
    assert _item(ev, "test_evidence")["ok"] is True
    assert ev["can_pass"] is True


def test_g5_evidenza_di_sessione_precedente_non_conta(users, today):
    project, assessment = _g5_project(users, today)
    Evidence.objects.create(assessment=assessment, kind=Evidence.Kind.LINK, title="Vecchia", url="https://e.org/1")
    # Una sessione più recente, senza evidenze, diventa l'«ultima eseguita»
    VerificationSession.objects.create(
        project=project, seq=2, status=VerificationSession.Status.ESEGUITA, executed_date=today
    )
    last = session_domain.last_executed(project)
    assert last.seq == 2
    assert _item(lifecycle.evaluate_gate(project, "G5_TEST"), "test_evidence")["ok"] is False


def test_g5_senza_sessione_eseguita_evidenza_non_soddisfatta(users, today):
    project = _project(users, LifecyclePhase.TEST, golive_planned_date=today + D(days=30))
    ev = lifecycle.evaluate_gate(project, "G5_TEST")
    assert _item(ev, "test_evidence")["ok"] is False
    assert ev["can_pass"] is False


def test_g5_deroga_scaduta_blocca(users, today):
    project, assessment = _g5_project(users, today)
    Evidence.objects.create(assessment=assessment, kind=Evidence.Kind.LINK, title="E", url="https://e.org/1")
    S = StandardDerogation.Status

    def mk(ref, status, expiry):
        return StandardDerogation.objects.create(
            project=project, standard_ref=ref, title=ref, rationale="r", status=status, expiry_date=expiry
        )

    # Non bloccanti: approvata valida, approvata con scadenza oggi, senza scadenza,
    # respinta/rientrata con scadenza passata
    mk("STD-FUT", S.APPROVATA, today + D(days=10))
    mk("STD-OGGI", S.APPROVATA, today)
    mk("STD-NOEXP", S.APPROVATA, None)
    mk("STD-REJ", S.RESPINTA, today - D(days=3))
    mk("STD-RIE", S.RIENTRATA, today - D(days=3))
    mk("STD-REQ", S.RICHIESTA, today - D(days=3))
    ev = lifecycle.evaluate_gate(project, "G5_TEST")
    assert _item(ev, "no_expired_derogation")["ok"] is True
    assert ev["can_pass"] is True

    # Bloccante: approvata e scaduta (lazy, senza job) e persistita SCADUTA
    mk("STD-OLD", S.APPROVATA, today - D(days=1))
    mk("STD-FLAG", S.SCADUTA, None)
    ev = lifecycle.evaluate_gate(project, "G5_TEST")
    item = _item(ev, "no_expired_derogation")
    assert item["ok"] is False and item["blocking"] is True
    assert "STD-OLD" in item["detail"] and "STD-FLAG" in item["detail"]
    assert "STD-FUT" not in item["detail"] and "STD-OGGI" not in item["detail"]
    assert ev["can_pass"] is False


def test_g5_avanzamento_con_checklist_verde(users, today):
    project, assessment = _g5_project(users, today)
    Evidence.objects.create(assessment=assessment, kind=Evidence.Kind.LINK, title="E", url="https://e.org/1")
    updated = lifecycle.advance_phase(project, users[roles.SOLUTION_ARCHITECT])
    assert updated.lifecycle_phase == LifecyclePhase.GO_LIVE


# ── Payload API ────────────────────────────────────────────────────────────


def test_endpoint_gate_espone_flag_blocking(api_as, users, today):
    project = _project(users, LifecyclePhase.REALIZZAZIONE)
    _executed_session(project, today)
    body = api_as(roles.SOLUTION_ARCHITECT).get(f"{API}/projects/{project.pk}/gates/G4_BUILD").json()
    flags = {i["key"]: i["blocking"] for i in body["items"]}
    assert flags == {"executed_session": True, "integrations_censite": False}
    assert body["can_pass"] is True and body["overridable"] is True
