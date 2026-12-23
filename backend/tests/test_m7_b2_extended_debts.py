"""M7.B2 · Test Debito Tecnico Esteso (R14, R14.b) e invarianza KPI M3 / Snapshot v1 (correzione #1)."""

from __future__ import annotations

import datetime as dt

import pytest
from django.db import IntegrityError, transaction

from assessments.models import (
    ControlAssessment,
    Outcome,
    TechnicalDebt,
    VerificationSession,
)
from catalog.models import CatalogVersion, ControlKey
from core import roles
from domain import closure as closure_domain
from domain import reports as reports_domain
from lifecycle.models import ArchitecturalDecision, StandardDerogation
from projects.models import Project, ProjectControl
from registry.models import Person

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture
def setup_world(db, users, today):
    cat = CatalogVersion.objects.get(code="2026.1")
    owner = Person.objects.create(full_name="Owner Debiti", kind=Person.Kind.ALTRO)
    proj = Project.objects.create(
        code="SOL-M7B2-001",
        name="Progetto Debiti Estesi",
        owner=users[roles.SOLUTION_ARCHITECT],
        status=Project.Status.ATTIVO,
        catalog_version=cat,
        golive_planned_date=today + D(days=60),
    )
    for d in cat.definitions.all():
        ProjectControl.objects.create(project=proj, definition=d, applicable=True)
    sess = VerificationSession.objects.create(
        project=proj,
        seq=1,
        status=VerificationSession.Status.ESEGUITA,
        executed_date=today,
        architect=users[roles.SOLUTION_ARCHITECT],
        next_verification_date=today + D(days=30),
    )
    for pc in proj.controls.all():
        ControlAssessment.objects.create(session=sess, project_control=pc, outcome=Outcome.CONFORME)
    adr = ArchitecturalDecision.objects.create(
        project=proj, code="ADR-001", title="Scelta DB", status=ArchitecturalDecision.Status.ACCETTATA
    )
    der = StandardDerogation.objects.create(
        project=proj,
        standard_ref="STD-SEC-01",
        title="Deroga TLS legacy",
        rationale="Sistema legacy",
        status=StandardDerogation.Status.APPROVATA,
    )
    return {"project": proj, "owner": owner, "adr": adr, "der": der, "session": sess}


# ── R14: Debito tecnico multi-origine ──────────────────────────────────────


def test_r14_creazione_debiti_adr_deroga_manuale_e_vincoli(api_as, setup_world, today):
    arch = api_as(roles.SOLUTION_ARCHITECT)
    proj = setup_world["project"]
    owner = setup_world["owner"]
    adr = setup_world["adr"]
    der = setup_world["der"]
    due = (today + D(days=20)).isoformat()

    # 1. Da ADR
    r_adr = arch.post(
        f"{API}/debts",
        {
            "origin_kind": "ADR",
            "origin_adr": str(adr.pk),
            "category": "DATI",
            "severity": "ALTA",
            "remediation_plan": "Migrazione schema Q3",
            "description": "Debito da ADR-001",
            "owner": str(owner.pk),
            "due_date": due,
        },
        format="json",
    )
    assert r_adr.status_code == 201
    b_adr = r_adr.json()
    assert b_adr["origin_kind"] == "ADR"
    assert b_adr["origin_adr_code"] == "ADR-001"
    assert b_adr["control_code"] is None
    assert b_adr["severity"] == "ALTA"

    # 2. Da Deroga
    r_der = arch.post(
        f"{API}/debts",
        {
            "origin_kind": "DEROGATION",
            "origin_derogation": str(der.pk),
            "category": "SICUREZZA",
            "severity": "CRITICA",
            "description": "Rientro TLS 1.3",
            "owner": str(owner.pk),
            "due_date": due,
        },
        format="json",
    )
    assert r_der.status_code == 201
    assert r_der.json()["origin_derogation_ref"] == "STD-SEC-01"

    # 3. Manuale: senza categoria o descrizione -> 400 (R14)
    assert (
        arch.post(
            f"{API}/debts",
            {"origin_kind": "MANUAL", "project": str(proj.pk), "owner": str(owner.pk), "due_date": due},
            format="json",
        ).status_code
        == 400
    )
    r_man = arch.post(
        f"{API}/debts",
        {
            "origin_kind": "MANUAL",
            "project": str(proj.pk),
            "category": "ARCHITETTURALE",
            "severity": "MEDIA",
            "description": "Refactoring modulo batch",
            "remediation_plan": "Sprint 4",
            "owner": str(owner.pk),
            "due_date": due,
        },
        format="json",
    )
    assert r_man.status_code == 201
    man_id = r_man.json()["id"]
    man_ver = r_man.json()["version"]

    # Filtri API /debts per origin_kind, severity, category
    filtered = arch.get(f"{API}/debts", {"origin_kind": "DEROGATION", "severity": "CRITICA"}).json()
    rows = filtered["results"] if isinstance(filtered, dict) else filtered
    assert len(rows) == 1 and rows[0]["origin_derogation_ref"] == "STD-SEC-01"

    # Scadenzario include tutte le origini con origin_kind/origin_label
    sched = arch.get(f"{API}/debts/schedule", {"project": str(proj.pk)}).json()
    assert {r["origin_kind"] for r in sched["rows"]} == {"ADR", "DEROGATION", "MANUAL"}

    # Export Excel funziona con control_key=None
    exp = arch.get(f"{API}/projects/{proj.pk}/export")
    assert exp.status_code == 200

    # PATCH + DELETE su debito manuale con lock ottimistico
    upd = arch.patch(
        f"{API}/debts/{man_id}",
        {"remediation_plan": "Sprint 5", "expected_version": man_ver},
        format="json",
    )
    assert upd.status_code == 200 and upd.json()["remediation_plan"] == "Sprint 5"
    del_res = arch.delete(
        f"{API}/debts/{man_id}", HTTP_IF_MATCH=f'W/"{man_id}-{upd.json()["version"]}"'
    )
    assert del_res.status_code == 204


def test_db_check_constraints_r14(setup_world):
    proj = setup_world["project"]
    with pytest.raises(IntegrityError), transaction.atomic():
        TechnicalDebt.objects.create(
            project=proj, origin_kind=TechnicalDebt.OriginKind.CONTROL, control_key=None
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        TechnicalDebt.objects.create(
            project=proj, origin_kind=TechnicalDebt.OriginKind.ADR, origin_adr=None
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        TechnicalDebt.objects.create(
            project=proj, origin_kind=TechnicalDebt.OriginKind.DEROGATION, origin_derogation=None
        )


# ── Correzione #1: Invarianza KPI M3 e Snapshot v1 ─────────────────────────


def test_invarianza_kpi_m3_e_snapshot_v1_con_debiti_non_controllo(api_as, setup_world, users, today):
    """Correzione #1: debts_board, conteggi A13 e payload snapshot v1 considerano SOLO origin_kind=CONTROL."""
    lead_client = api_as(roles.LEAD_SOLUTION)
    lead_user = users[roles.LEAD_SOLUTION]
    proj = setup_world["project"]
    owner = setup_world["owner"]

    # Baseline PRIMA dei debiti estesi
    dash_before = lead_client.get(f"{API}/kpi/dashboard", {"as_of": today.isoformat()}).json()
    snap_before = reports_domain.create_portfolio_snapshot(
        as_of=today, date_from=today - D(days=90), user=lead_user
    )

    # Aggiunge debiti ADR, DEROGATION e MANUAL (incluso uno scaduto)
    TechnicalDebt.objects.create(
        project=proj,
        origin_kind=TechnicalDebt.OriginKind.ADR,
        origin_adr=setup_world["adr"],
        owner=owner,
        due_date=today - D(days=5),  # scaduto!
        description="ADR scaduto",
    )
    TechnicalDebt.objects.create(
        project=proj,
        origin_kind=TechnicalDebt.OriginKind.DEROGATION,
        origin_derogation=setup_world["der"],
        owner=owner,
        due_date=today + D(days=15),
        description="Deroga aperta",
    )
    TechnicalDebt.objects.create(
        project=proj,
        origin_kind=TechnicalDebt.OriginKind.MANUAL,
        category=TechnicalDebt.Category.SICUREZZA,
        owner=owner,
        due_date=today + D(days=15),
        description="Manuale aperto",
    )

    # Verifica DOPO: KPI M3 e payload v1 identici al bit!
    dash_after = lead_client.get(f"{API}/kpi/dashboard", {"as_of": today.isoformat()}).json()
    snap_after = reports_domain.create_portfolio_snapshot(
        as_of=today, date_from=today - D(days=90), user=lead_user
    )

    assert dash_after["debts_board"] == dash_before["debts_board"]
    assert dash_after["cards"] == dash_before["cards"]
    assert dash_after["ranking"] == dash_before["ranking"]
    assert snap_after.payload["debts_open"] == snap_before.payload["debts_open"]
    assert snap_after.payload["dashboard"]["debts_board"] == snap_before.payload["dashboard"]["debts_board"]


# ── Q7 / R14.b: Chiusura R5 (invarianza CONTROL + estensione ADR/MANUAL) ───


def test_r14b_chiusura_r5_invarianza_control_e_blocco_certificato_da_adr(setup_world, users, today):
    """Q7 / R14.b:
    1) Un progetto con soli debiti CONTROL mantiene lo stesso esito di chiusura di oggi.
    2) Un debito aperto ADR/DEROGATION/MANUAL blocca CERTIFICATO e porta a CHIUSO_CON_DEBITI.
    """
    proj = setup_world["project"]
    owner = setup_world["owner"]
    lead = users[roles.LEAD_SOLUTION]

    # Caso base: nessun debito -> CERTIFICATO chiudibile
    ck0 = closure_domain.build_checklist(proj)
    assert ck0["proposed_outcome"] == "CERTIFICATO"
    assert ck0["can_close"] is True

    # Caso 1 (invarianza CONTROL): debito CONTROL aperto con tutti i controlli Conformi ->
    # resta CERTIFICATO ma bloccato da open_debts (identico a M2–M5)
    key = ControlKey.objects.get(code="DOC-01")
    d_ctrl = TechnicalDebt.objects.create(
        project=proj,
        origin_kind=TechnicalDebt.OriginKind.CONTROL,
        control_key=key,
        owner=owner,
        due_date=today + D(days=10),
        description="Debito residuo controllo",
    )
    ck_ctrl = closure_domain.build_checklist(proj)
    assert ck_ctrl["proposed_outcome"] == "CERTIFICATO"
    assert ck_ctrl["can_close"] is False
    d_ctrl.status = TechnicalDebt.Status.CHIUSO
    d_ctrl.save()

    # Caso 2 (R14.b): debito ADR aperto con owner e scadenza -> blocca CERTIFICATO, propone CHIUSO_CON_DEBITI
    d_adr = TechnicalDebt.objects.create(
        project=proj,
        origin_kind=TechnicalDebt.OriginKind.ADR,
        origin_adr=setup_world["adr"],
        owner=owner,
        due_date=today + D(days=20),
        description="Debito tecnico da ADR-001",
    )
    ck_adr = closure_domain.build_checklist(proj)
    assert ck_adr["proposed_outcome"] == "CHIUSO_CON_DEBITI"
    assert ck_adr["can_close"] is True

    # Chiusura effettiva registra CHIUSO_CON_DEBITI
    closed = closure_domain.close_project(proj, lead, notes="Chiusura con debito ADR", on=today)
    assert closed.outcome == "CHIUSO_CON_DEBITI"

    # Riapri e chiudi il debito ADR -> torna CERTIFICATO
    closure_domain.reopen_project(
        proj, lead, reason="Verifica chiusura certificata", next_verification_date=today + D(days=30)
    )
    d_adr.status = TechnicalDebt.Status.CHIUSO
    d_adr.save()
    ck_final = closure_domain.build_checklist(proj)
    assert ck_final["proposed_outcome"] == "CERTIFICATO"
    assert ck_final["can_close"] is True
