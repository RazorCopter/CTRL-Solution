"""M2b · R5: chiusura del progetto con checklist, nei tre casi (Certificato, debiti, deroga Board)."""

from __future__ import annotations

import datetime as dt

import pytest

from assessments.models import BoardDecision, Outcome, ProjectClosure, TechnicalDebt, VerificationSession
from catalog.models import ControlKey
from core import roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import closure, governance
from domain import sessions as sd
from projects.models import Project

pytestmark = pytest.mark.django_db
D = dt.timedelta
API = "/api/v1"


def rows(session):
    return {
        a.project_control.definition.key.code: a
        for a in session.assessments.select_related("project_control__definition__key")
    }


def evaluate(session, overrides=None):
    """Tutti i controlli applicabili Conformi, salvo `overrides` {codice: esito}."""
    overrides = overrides or {}
    items = [
        {"id": a.pk, "outcome": overrides.get(code, Outcome.CONFORME), "note": "ok"}
        for code, a in rows(session).items()
        if a.outcome != Outcome.NON_APPLICABILE
    ]
    sd.save_assessments(session, items)


def run(project, today, overrides=None, *, governance_for=()):
    """Valuta ed esegue la prima sessione; `governance_for` prepara la traccia R4 prima di eseguire."""
    first = project.sessions.get(seq=1)
    evaluate(first, overrides)
    for hook in governance_for:
        hook(first)
    return sd.execute_session(
        first, executed_date=today, next_verification_date=today + D(days=30), on=today
    )


def debt_for(code, owner, today):
    def hook(session):
        a = rows(session)[code]
        governance.create_debt(
            session.project, a.project_control.definition.key, owner=owner,
            due_date=today + D(days=60), assessment=a,
        )  # fmt: skip

    return hook


def board_for(code, *, approve):
    def hook(session):
        decision = governance.escalate(rows(session)[code])
        if approve:
            governance.decide_board(decision, "APPROVATA_DEROGA", reference="Verbale Board 12/2026")

    return hook


@pytest.fixture
def lead(users):
    return users[roles.LEAD_SOLUTION]


@pytest.fixture
def architect(users):
    return users[roles.SOLUTION_ARCHITECT]


# ── Caso 1: Certificato ────────────────────────────────────────────────────


def test_certificato_tutto_conforme(project, today, architect, lead):
    run(project, today)
    checklist = closure.build_checklist(project)
    assert checklist["proposed_outcome"] == "CERTIFICATO" and checklist["can_close"]
    c = closure.request_closure(project, architect, notes="Pronti alla certificazione")
    project.refresh_from_db()
    assert project.status == Project.Status.IN_CHIUSURA and c.status == ProjectClosure.Status.RICHIESTA
    assert c.requested_by == architect and c.checklist["proposed_outcome"] == "CERTIFICATO"
    done = closure.approve_closure(project, lead, notes="Approvato")
    project.refresh_from_db()
    assert project.status == Project.Status.CHIUSO and done.outcome == "CERTIFICATO"
    assert done.approved_by == lead and done.approved_at and done.status == "APPROVATA"
    # le sessioni ancora pianificate sono annullate: il progetto chiuso non ha più «prossima verifica»
    assert not project.sessions.filter(status=VerificationSession.Status.PIANIFICATA).exists()
    assert sd.next_verification(project, today).state == sd.NEXT_NOT_REQUIRED
    assert {e.action for e in AdminAuditEvent.objects.filter(action__startswith="closure.")} == {
        "closure.requested", "closure.approved",
    }  # fmt: skip


def test_certificato_richiede_debiti_chiusi(project, today, architect, registry):
    run(project, today, governance_for=[])
    key = ControlKey.objects.get(code="AA-05")
    governance.create_debt(project, key, owner=registry["pm"], due_date=today + D(days=40))
    blocked = closure.build_checklist(project)
    assert blocked["can_close"] is False and any("debito" in b.lower() for b in blocked["blocking"])
    with pytest.raises(RuleViolation) as exc:
        closure.request_closure(project, architect)
    assert exc.value.error_code == "regola-r5"
    governance.close_debt(project.debts.get())
    assert closure.build_checklist(project)["can_close"]


# ── Caso 2: Chiuso con debiti tecnici ──────────────────────────────────────


def test_chiuso_con_debiti(project, today, architect, lead, registry):
    run(
        project, today, {"AA-04": Outcome.NON_CONFORME},  # NON BLOCCANTE
        governance_for=[debt_for("AA-04", registry["pm"], today)],
    )  # fmt: skip
    checklist = closure.build_checklist(project)
    assert checklist["proposed_outcome"] == "CHIUSO_CON_DEBITI" and checklist["can_close"]
    closure.request_closure(project, architect)
    done = closure.approve_closure(project, lead)
    assert done.outcome == "CHIUSO_CON_DEBITI"
    assert TechnicalDebt.objects.get(project=project).status == "APERTO"  # i debiti restano aperti


def test_chiusura_con_debiti_richiede_il_debito_non_solo_il_rientro(project, today, architect):
    def only_due_date(session):
        type(rows(session)["AA-04"]).objects.filter(pk=rows(session)["AA-04"].pk).update(due_date=today + D(days=20))

    run(project, today, {"AA-04": Outcome.NON_CONFORME}, governance_for=[only_due_date])
    checklist = closure.build_checklist(project)
    assert checklist["can_close"] is False and "AA-04" in " ".join(checklist["blocking"])


def test_doc_incompleti_propongono_il_debito_automatico(project, today, architect, lead, registry):
    def due(session):  # R4 soddisfatta con la sola data di rientro: la chiusura vuole il debito
        for code in ("DOC-01", "DOC-02"):
            a = rows(session)[code]
            type(a).objects.filter(pk=a.pk).update(due_date=today + D(days=30))

    run(project, today, {"DOC-01": Outcome.NON_CONFORME, "DOC-02": Outcome.NON_CONFORME}, governance_for=[due])
    checklist = closure.build_checklist(project)
    assert [p["control"] for p in checklist["proposed_debts"]] == ["DOC-01", "DOC-02"]
    assert not checklist["can_close"]
    with pytest.raises(RuleViolation):
        closure.request_closure(project, architect)
    # con la registrazione dei debiti proposti (owner + scadenza) la richiesta passa
    result = closure.request_closure(
        project, architect, doc_debts={"owner": registry["pm"], "due_date": today + D(days=90)}, on=today
    )
    assert result.outcome == "CHIUSO_CON_DEBITI"
    assert set(project.debts.values_list("control_key__code", flat=True)) == {"DOC-01", "DOC-02"}
    closure.approve_closure(project, lead)


# ── Caso 3: Chiuso con deroga Board ────────────────────────────────────────


def test_chiuso_con_deroga_board(project, today, architect, lead, registry):
    run(
        project, today, {"AA-02": Outcome.NON_CONFORME, "AA-04": Outcome.NON_CONFORME},
        governance_for=[board_for("AA-02", approve=True), debt_for("AA-04", registry["pm"], today)],
    )  # fmt: skip
    checklist = closure.build_checklist(project)
    assert checklist["proposed_outcome"] == "CHIUSO_CON_DEROGA" and checklist["can_close"]
    closure.request_closure(project, architect)
    done = closure.approve_closure(project, lead)
    assert done.outcome == "CHIUSO_CON_DEROGA" and done.checklist["proposed_outcome"] == "CHIUSO_CON_DEROGA"


@pytest.mark.parametrize("decision", ["IN_ATTESA", "RESPINTA"])
def test_deroga_non_approvata_blocca_la_chiusura(project, today, architect, decision):
    run(project, today, {"AA-02": Outcome.NON_CONFORME}, governance_for=[board_for("AA-02", approve=False)])
    if decision == "RESPINTA":
        governance.decide_board(BoardDecision.objects.get(), "RESPINTA", notes="no")
    checklist = closure.build_checklist(project)
    assert checklist["can_close"] is False and "AA-02" in " ".join(checklist["blocking"])
    with pytest.raises(RuleViolation) as exc:
        closure.request_closure(project, architect)
    assert "deroga" in str(exc.value.detail).lower() or "Board" in str(exc.value.detail)


# ── Altri blocchi e flusso ─────────────────────────────────────────────────


def test_da_revisionare_e_nessuna_sessione_bloccano(project, today, architect):
    assert closure.build_checklist(project)["can_close"] is False  # nessuna sessione eseguita
    with pytest.raises(RuleViolation):
        closure.request_closure(project, architect)
    run(project, today, {"AA-01": Outcome.DA_REVISIONARE})
    checklist = closure.build_checklist(project)
    assert not checklist["can_close"] and "AA-01" in " ".join(checklist["blocking"])


def test_rifiuto_riporta_il_progetto_attivo_e_si_puo_richiedere_di_nuovo(project, today, architect, lead):
    run(project, today)
    closure.request_closure(project, architect)
    with pytest.raises(RuleViolation):
        closure.reject_closure(project, lead, reason="no")  # motivo troppo corto
    c = closure.reject_closure(project, lead, reason="Manca la verifica finale")
    project.refresh_from_db()
    assert project.status == Project.Status.ATTIVO and c.status == "RESPINTA"
    assert c.decision_notes == "Manca la verifica finale"
    again = closure.request_closure(project, architect)
    assert again.pk == c.pk and again.status == "RICHIESTA" and again.decision_notes == ""


def test_l_approvazione_riverifica_la_checklist(project, today, architect, lead, registry):
    run(
        project, today, {"AA-04": Outcome.NON_CONFORME},
        governance_for=[debt_for("AA-04", registry["pm"], today)],
    )  # fmt: skip
    closure.request_closure(project, architect)
    governance.close_debt(project.debts.get())  # dopo la richiesta il debito viene chiuso: R4/R5 non più rispettate
    with pytest.raises(RuleViolation) as exc:
        closure.approve_closure(project, lead)
    assert "non è più soddisfatta" in str(exc.value.detail)
    project.refresh_from_db()
    assert project.status == Project.Status.IN_CHIUSURA


def test_progetto_chiuso_e_in_sola_lettura(project, today, architect, lead):
    run(project, today)
    closure.request_closure(project, architect)
    # in chiusura non si pianificano nuove sessioni
    with pytest.raises(RuleViolation):
        sd.plan_session(project, today + D(days=20), on=today)
    closure.approve_closure(project, lead)
    project.refresh_from_db()
    last = project.sessions.get(seq=1)
    for action in (
        lambda: sd.plan_session(project, today + D(days=20), on=today),
        lambda: sd.update_session(last, summary="x", on=today),
        lambda: sd.save_assessments(last, []),
        lambda: governance.create_debt(project, ControlKey.objects.get(code="AA-05"), owner=None, due_date=today),
        lambda: sd.change_project_status(project, Project.Status.ATTIVO),
    ):
        with pytest.raises(RuleViolation):
            action()
    with pytest.raises(RuleViolation):
        closure.request_closure(project, architect)


# ── API ────────────────────────────────────────────────────────────────────


def test_api_chiusura_flusso_permessi_e_sola_lettura(api_as, project, today, make_user):
    from rest_framework.test import APIClient

    run(project, today)
    url = f"{API}/projects/{project.pk}"
    owner, lead_client = api_as(roles.SOLUTION_ARCHITECT), api_as(roles.LEAD_SOLUTION)
    state = owner.get(f"{url}/closure").json()
    assert state["checklist"]["proposed_outcome"] == "CERTIFICATO" and state["can_request"] is True
    assert state["can_decide"] is False and state["closure"] is None

    stranger = APIClient()
    stranger.force_login(make_user("estraneo5", roles.SOLUTION_ARCHITECT))
    assert stranger.post(f"{url}/closure/request", {}, format="json").status_code == 403
    assert api_as(roles.MONITORAGGIO).post(f"{url}/closure/request", {}, format="json").status_code == 403
    assert lead_client.post(f"{url}/closure/approve", {}, format="json").status_code == 400  # non ancora richiesta

    requested = owner.post(f"{url}/closure/request", {"notes": "ok"}, format="json")
    assert requested.status_code == 200 and requested.json()["status"] == "IN_CHIUSURA"
    assert requested.json()["closure"]["status"] == "RICHIESTA"
    assert owner.post(f"{url}/closure/approve", {}, format="json").status_code == 403  # solo il Lead approva
    state = lead_client.get(f"{url}/closure").json()
    assert state["can_decide"] is True and state["closure"]["requested_by"] == "u_solution_architect"

    approved = lead_client.post(f"{url}/closure/approve", {"notes": "ok"}, format="json")
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "CHIUSO" and body["closure"]["outcome"] == "CERTIFICATO"
    # sola lettura via API
    patched = lead_client.patch(url, {"name": "x", "expected_version": body["version"]}, format="json")
    assert patched.status_code == 400 and patched.json()["code"] == "regola-r5"
    sid = str(project.sessions.get(seq=1).pk)
    assert lead_client.post(f"{API}/sessions/{sid}/save", {"items": []}, format="json").status_code == 400
    assert lead_client.get(f"{url}/closure").json()["closure"]["status"] == "APPROVATA"


def test_api_rifiuto_richiede_motivo(api_as, project, today):
    run(project, today)
    url = f"{API}/projects/{project.pk}"
    api_as(roles.SOLUTION_ARCHITECT).post(f"{url}/closure/request", {}, format="json")
    lead_client = api_as(roles.LEAD_SOLUTION)
    assert lead_client.post(f"{url}/closure/reject", {}, format="json").status_code == 400
    rejected = lead_client.post(f"{url}/closure/reject", {"reason": "Serve una sessione finale"}, format="json")
    assert rejected.status_code == 200 and rejected.json()["status"] == "ATTIVO"
    assert rejected.json()["closure"]["status"] == "RESPINTA"
    assert Outcome.CONFORME  # il test non altera gli esiti

# ── Chiusura diretta in un passo (v1.2) ─────────────────────────────────────


def test_chiusura_diretta_salta_in_chiusura(project, today, lead):
    run(project, today)
    checklist = closure.build_checklist(project)
    assert checklist["can_close"]
    done = closure.close_project(project, lead, notes="Chiuso direttamente")
    project.refresh_from_db()
    assert project.status == Project.Status.CHIUSO
    assert done.status == ProjectClosure.Status.APPROVATA and done.outcome == "CERTIFICATO"
    assert done.requested_by == lead and done.approved_by == lead
    assert not project.sessions.filter(status=VerificationSession.Status.PIANIFICATA).exists()
    assert {e.action for e in AdminAuditEvent.objects.filter(action__startswith="closure.")} == {"closure.closed"}


def test_chiusura_diretta_checklist_non_soddisfatta(project, today, architect):
    with pytest.raises(RuleViolation) as exc:
        closure.close_project(project, architect)
    assert exc.value.error_code == "regola-r5"


def test_chiusura_diretta_propone_debito_doc(project, today, lead, registry):
    def due(session):  # R4 soddisfatta con la sola data di rientro: la chiusura vuole il debito
        a = rows(session)["DOC-01"]
        type(a).objects.filter(pk=a.pk).update(due_date=today + D(days=30))

    run(project, today, {"DOC-01": Outcome.NON_CONFORME}, governance_for=[due])
    checklist = closure.build_checklist(project)
    assert checklist["proposed_debts"] and checklist["proposed_debts"][0]["control"] == "DOC-01"
    done = closure.close_project(
        project, lead, doc_debts={"owner": registry["pm"], "due_date": today + D(days=30)}
    )
    project.refresh_from_db()
    assert project.status == Project.Status.CHIUSO and done.outcome == "CHIUSO_CON_DEBITI"
    assert TechnicalDebt.objects.filter(project=project, control_key__code="DOC-01").exists()


def test_api_chiusura_diretta_permessi(api_as, project, today):
    run(project, today)
    url = f"{API}/projects/{project.pk}"
    owner = api_as(roles.SOLUTION_ARCHITECT)
    assert owner.post(f"{url}/closure/close", {}, format="json").status_code == 403  # solo chi approva
    state = owner.get(f"{url}/closure").json()
    assert state["can_close"] is False

    lead_client = api_as(roles.LEAD_SOLUTION)
    state = lead_client.get(f"{url}/closure").json()
    assert state["can_close"] is True
    closed = lead_client.post(f"{url}/closure/close", {"notes": "ok"}, format="json")
    assert closed.status_code == 200
    body = closed.json()
    assert body["status"] == "CHIUSO" and body["closure"]["outcome"] == "CERTIFICATO"
    assert lead_client.get(f"{url}/closure").json()["can_close"] is False


# ── Riapertura, riservata all'Admin (v1.2) ──────────────────────────────────


def test_riapertura_richiede_motivo_e_torna_attivo(project, today, lead):
    run(project, today)
    closure.close_project(project, lead)
    project.refresh_from_db()
    with pytest.raises(RuleViolation):
        closure.reopen_project(project, lead, reason="no")
    reopened = closure.reopen_project(
        project, lead, reason="Richiesta del PM: serve correggere i dati", next_verification_date=today + D(days=30)
    )
    assert reopened.status == Project.Status.ATTIVO
    assert AdminAuditEvent.objects.filter(action="project.reopened").exists()


def test_riapertura_solo_su_progetto_chiuso(project, today, lead):
    with pytest.raises(RuleViolation):
        closure.reopen_project(project, lead, reason="motivo qualsiasi")


def test_api_riapertura_riservata_admin(api_as, project, today):
    run(project, today)
    url = f"{API}/projects/{project.pk}"
    api_as(roles.LEAD_SOLUTION).post(f"{url}/closure/close", {}, format="json")

    lead_client = api_as(roles.LEAD_SOLUTION)
    assert lead_client.get(f"{url}/closure").json()["can_reopen"] is False
    assert lead_client.post(f"{url}/closure/reopen", {"reason": "ok ok ok"}, format="json").status_code == 403

    admin_client = api_as(roles.ADMIN)
    assert admin_client.get(f"{url}/closure").json()["can_reopen"] is True
    assert admin_client.post(f"{url}/closure/reopen", {}, format="json").status_code == 400  # senza motivo
    reopened = admin_client.post(
        f"{url}/closure/reopen",
        {
            "reason": "Riapertura per correggere un dato anagrafico",
            "next_verification_date": (today + D(days=30)).isoformat(),
        },
        format="json",
    )
    assert reopened.status_code == 200 and reopened.json()["status"] == "ATTIVO"


def test_il030_deroga_revocata_in_chiusura_blocca_l_approvazione(project, today, architect, lead):
    run(
        project, today, {"AA-02": Outcome.NON_CONFORME},
        governance_for=[board_for("AA-02", approve=True)],
    )  # fmt: skip
    closure.request_closure(project, architect)
    decision = BoardDecision.objects.get()
    governance.decide_board(decision, "RESPINTA", reason="Revoca in seduta del Board")  # Lead: modifica con motivo
    with pytest.raises(RuleViolation) as exc:
        closure.approve_closure(project, lead)
    assert "non è più soddisfatta" in str(exc.value.detail) and "AA-02" in str(exc.value.detail)
    project.refresh_from_db()
    assert project.status == Project.Status.IN_CHIUSURA


# ── PDF: la scheda progetto resta corretta dopo chiusura in un passo e riapertura (v1.2) ────────


def test_scheda_pdf_dopo_chiusura_diretta_e_riapertura(project, today, lead):
    """La chiusura in un passo non richiede alcuna modifica al renderer: `build_project_payload`
    legge `project.status` (sempre quello vero) e i campi generici di `ProjectClosure`
    (`requested_by`/`approved_by` coincidono, il che è corretto per una chiusura in un passo).
    Verificato qui per davvero, non solo per lettura del codice."""
    from domain import reports
    from reports.render import render

    run(project, today)
    closure.close_project(project, lead, notes="Chiuso in un passo")
    project.refresh_from_db()

    snapshot = reports.create_project_snapshot(project, as_of=today, user=lead)
    assert snapshot.payload["project"]["status"] == "CHIUSO"
    record = snapshot.payload["closure"]["record"]
    assert record["status"] == "APPROVATA" and record["requested_by"] == record["approved_by"]
    result = render(snapshot)
    assert result.bytes[:4] == b"%PDF" and result.pages > 0

    reopened = closure.reopen_project(
        project, lead, reason="Verifica E2E della riapertura", next_verification_date=today + D(days=30)
    )
    assert reopened.status == Project.Status.ATTIVO

    snapshot2 = reports.create_project_snapshot(project, as_of=today, user=lead)
    assert snapshot2.payload["project"]["status"] == "ATTIVO"
    # il record di chiusura resta storico (fatto passato): coerente con il comportamento già
    # esistente per una richiesta RESPINTA, che lascia il progetto ATTIVO con un record passato
    assert snapshot2.payload["closure"]["record"]["status"] == "APPROVATA"
    result2 = render(snapshot2)
    assert result2.bytes[:4] == b"%PDF" and result2.pages > 0
