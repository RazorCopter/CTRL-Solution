"""M12 T4 · Chiusura dei bypass di processo.

1. bulk-correct non porta in fase CHIUSURA (si arriva solo con la chiusura formale R5);
2. PATCH di owner/co-architetti su progetti non BOZZA passa da `reassign_project` (R12, con motivo);
3. la riapertura richiede la data della prossima verifica, ripristina la fase e pianifica una sessione.
"""

from __future__ import annotations

import datetime as dt

import pytest

from assessments.models import Outcome, ProjectClosure, VerificationSession
from catalog.models import CatalogVersion
from core import roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import closure as closure_domain
from domain import lifecycle as lifecycle_domain
from domain import sessions as sd
from lifecycle.models import ProjectAssignmentHistory, ProjectPhaseTransition
from projects.models import LifecyclePhase, Project

pytestmark = pytest.mark.django_db
API = "/api/v1"
D = dt.timedelta


@pytest.fixture
def catalog_2026(db):
    return CatalogVersion.objects.get(code="2026.1")


def make_project(catalog, owner, code="SOL-M12-1", **extra) -> Project:
    data = {
        "name": f"Progetto {code}",
        "owner": owner,
        "status": Project.Status.ATTIVO,
        "lifecycle_phase": LifecyclePhase.ANALISI,
        "catalog_version": catalog,
    }
    data.update(extra)
    return Project.objects.create(code=code, **data)


# ── 1. bulk-correct verso CHIUSURA ─────────────────────────────────────────


def test_bulk_correct_verso_chiusura_rifiutato_nel_dominio(catalog_2026, users):
    lead = users[roles.LEAD_SOLUTION]
    project = make_project(catalog_2026, lead, lifecycle_phase=LifecyclePhase.TEST)

    with pytest.raises(RuleViolation) as exc:
        lifecycle_domain.bulk_correct_phases(
            [{"project": project, "lifecycle_phase": LifecyclePhase.CHIUSURA}],
            lead,
            reason="Allineamento post-migrazione",
        )
    assert exc.value.error_code == "regola-r5"
    assert "chiusura formale" in str(exc.value.detail)
    project.refresh_from_db()
    assert project.lifecycle_phase == LifecyclePhase.TEST
    assert project.status == Project.Status.ATTIVO


def test_bulk_correct_verso_chiusura_rifiutato_via_api_e_blocca_tutto_il_lotto(
    api_as, catalog_2026, users
):
    lead = users[roles.LEAD_SOLUTION]
    ok = make_project(catalog_2026, lead, code="SOL-M12-2")
    bad = make_project(catalog_2026, lead, code="SOL-M12-3")

    res = api_as(roles.LEAD_SOLUTION).post(
        f"{API}/lifecycle/phases/bulk-correct",
        {
            "reason": "Allineamento post-migrazione Q6",
            "items": [
                {"project": str(ok.pk), "lifecycle_phase": LifecyclePhase.TEST},
                {"project": str(bad.pk), "lifecycle_phase": LifecyclePhase.CHIUSURA},
            ],
        },
        format="json",
    )
    assert res.status_code == 400
    assert res.json()["code"] == "regola-r5"
    ok.refresh_from_db()
    bad.refresh_from_db()
    assert ok.lifecycle_phase == LifecyclePhase.ANALISI  # transazione unica: nessuna modifica parziale
    assert bad.lifecycle_phase == LifecyclePhase.ANALISI


def test_bulk_correct_verso_altre_fasi_resta_consentito(catalog_2026, users):
    lead = users[roles.LEAD_SOLUTION]
    project = make_project(catalog_2026, lead)
    results = lifecycle_domain.bulk_correct_phases(
        [{"project": project, "lifecycle_phase": LifecyclePhase.GO_LIVE}], lead, reason="Allineamento Q6"
    )
    assert results[0]["changed"] is True
    project.refresh_from_db()
    assert project.lifecycle_phase == LifecyclePhase.GO_LIVE


# ── 2. PATCH owner / co-architetti → reassign_project (R12) ────────────────


def test_patch_owner_senza_reason_su_progetto_attivo_400_r12(api_as, catalog_2026, users, make_user):
    arch1 = users[roles.SOLUTION_ARCHITECT]
    arch2 = make_user("arch2.m12", roles.SOLUTION_ARCHITECT)
    project = make_project(catalog_2026, arch1)
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {"owner": arch2.pk, "expected_version": project.version},
        format="json",
    )
    assert res.status_code == 400
    assert res.json()["code"] == "regola-r12"

    short = lead.patch(
        f"{API}/projects/{project.pk}",
        {"owner": arch2.pk, "reason": "ok", "expected_version": project.version},
        format="json",
    )
    assert short.status_code == 400 and short.json()["code"] == "regola-r12"

    project.refresh_from_db()
    assert project.owner_id == arch1.pk
    assert ProjectAssignmentHistory.objects.filter(project=project).count() == 0


def test_patch_owner_con_reason_crea_storico_e_audit(api_as, catalog_2026, users, make_user):
    arch1 = users[roles.SOLUTION_ARCHITECT]
    arch2 = make_user("arch2.m12", roles.SOLUTION_ARCHITECT)
    project = make_project(catalog_2026, arch1)
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {
            "owner": arch2.pk,
            "co_architects": [arch1.pk],
            "reason": "Bilanciamento carico team",
            "name": "Nome aggiornato insieme all'owner",
            "expected_version": project.version,
        },
        format="json",
    )
    assert res.status_code == 200, res.content
    project.refresh_from_db()
    assert project.owner_id == arch2.pk
    assert project.name == "Nome aggiornato insieme all'owner"
    assert list(project.co_architects.values_list("pk", flat=True)) == [arch1.pk]

    history = ProjectAssignmentHistory.objects.get(project=project)
    assert history.previous_owner_id == arch1.pk
    assert history.new_owner_id == arch2.pk
    assert history.reason == "Bilanciamento carico team"
    assert AdminAuditEvent.objects.filter(action="project.reassigned", target_id=str(project.pk)).exists()


def test_patch_co_architetti_modificati_richiedono_reason(api_as, catalog_2026, users, make_user):
    arch1 = users[roles.SOLUTION_ARCHITECT]
    arch2 = make_user("arch2.m12", roles.SOLUTION_ARCHITECT)
    project = make_project(catalog_2026, arch1)
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {"co_architects": [arch2.pk], "expected_version": project.version},
        format="json",
    )
    assert res.status_code == 400 and res.json()["code"] == "regola-r12"

    project.refresh_from_db()
    ok = lead.patch(
        f"{API}/projects/{project.pk}",
        {"co_architects": [arch2.pk], "reason": "Serve un secondo architetto", "expected_version": project.version},
        format="json",
    )
    assert ok.status_code == 200
    project.refresh_from_db()
    assert project.owner_id == arch1.pk
    assert list(project.co_architects.values_list("pk", flat=True)) == [arch2.pk]
    assert ProjectAssignmentHistory.objects.filter(project=project).count() == 1


def test_patch_con_owner_e_co_architetti_invariati_non_richiede_reason(api_as, catalog_2026, users):
    """Il wizard di modifica rimanda sempre owner/co-architetti: senza differenze nessun R12."""
    arch1 = users[roles.SOLUTION_ARCHITECT]
    project = make_project(catalog_2026, arch1)
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {"owner": arch1.pk, "co_architects": [], "name": "Solo il nome", "expected_version": project.version},
        format="json",
    )
    assert res.status_code == 200
    project.refresh_from_db()
    assert project.name == "Solo il nome"
    assert ProjectAssignmentHistory.objects.filter(project=project).count() == 0


def test_patch_owner_su_bozza_resta_invariato(api_as, catalog_2026, users, make_user):
    arch1 = users[roles.SOLUTION_ARCHITECT]
    arch2 = make_user("arch2.m12", roles.SOLUTION_ARCHITECT)
    project = make_project(
        catalog_2026, arch1, code="SOL-M12-BZ", status=Project.Status.BOZZA, lifecycle_phase=LifecyclePhase.INTAKE
    )
    lead = api_as(roles.LEAD_SOLUTION)

    res = lead.patch(
        f"{API}/projects/{project.pk}",
        {"owner": arch2.pk, "expected_version": project.version},
        format="json",
    )
    assert res.status_code == 200, res.content
    project.refresh_from_db()
    assert project.owner_id == arch2.pk
    assert ProjectAssignmentHistory.objects.filter(project=project).count() == 0


# ── 3. Riapertura: data prossima verifica, fase ripristinata, nuova sessione ──


@pytest.fixture
def closed_project(project, today, users):
    """Progetto censito, prima sessione eseguita (tutto Conforme), portato a TEST e chiuso."""
    lead = users[roles.LEAD_SOLUTION]
    first = project.sessions.get(seq=1)
    sd.save_assessments(
        first,
        [
            {"id": a.pk, "outcome": Outcome.CONFORME, "note": "ok"}
            for a in first.assessments.all()
            if a.outcome != Outcome.NON_APPLICABILE
        ],
    )
    sd.execute_session(first, executed_date=today, next_verification_date=today + D(days=30), on=today)
    Project.objects.filter(pk=project.pk).update(lifecycle_phase=LifecyclePhase.TEST)
    project.refresh_from_db()
    closure_domain.close_project(project, lead, notes="Chiusura per test M12", on=today)
    project.refresh_from_db()
    assert project.status == Project.Status.CHIUSO
    assert project.lifecycle_phase == LifecyclePhase.CHIUSURA
    return project


def test_riapertura_senza_data_o_con_data_passata_r3(closed_project, today, users):
    admin = users[roles.ADMIN]
    with pytest.raises(RuleViolation) as no_date:
        closure_domain.reopen_project(closed_project, admin, reason="Correzione dati anagrafici")
    assert no_date.value.error_code == "regola-r3"

    with pytest.raises(RuleViolation) as past:
        closure_domain.reopen_project(
            closed_project,
            admin,
            reason="Correzione dati anagrafici",
            next_verification_date=today - D(days=1),
        )
    assert past.value.error_code == "regola-r3"

    closed_project.refresh_from_db()
    assert closed_project.status == Project.Status.CHIUSO
    assert closed_project.lifecycle_phase == LifecyclePhase.CHIUSURA
    assert not AdminAuditEvent.objects.filter(action="project.reopened").exists()


def test_riapertura_ripristina_fase_e_pianifica_sessione(closed_project, today, users):
    admin = users[roles.ADMIN]
    when = today + D(days=21)
    closure_row = ProjectClosure.objects.get(project=closed_project)

    reopened = closure_domain.reopen_project(
        closed_project, admin, reason="Correzione dati anagrafici", next_verification_date=when
    )

    reopened.refresh_from_db()
    assert reopened.status == Project.Status.ATTIVO
    assert reopened.lifecycle_phase == LifecyclePhase.TEST  # fase da cui era partita la chiusura

    reverse = ProjectPhaseTransition.objects.filter(
        project=reopened, from_phase=LifecyclePhase.CHIUSURA, to_phase=LifecyclePhase.TEST
    ).get()
    assert "Correzione dati anagrafici" in reverse.notes
    assert reverse.transitioned_by_id == admin.pk

    planned = reopened.sessions.filter(status=VerificationSession.Status.PIANIFICATA)
    assert planned.count() == 1
    assert planned.get().planned_date == when
    assert sd.next_verification(reopened, today).date == when

    # la riga di chiusura resta come storico
    closure_row.refresh_from_db()
    assert closure_row.status == ProjectClosure.Status.APPROVATA

    event = AdminAuditEvent.objects.filter(action="project.reopened", target_id=str(reopened.pk)).get()
    assert event.details["closure_id"] == str(closure_row.pk)
    assert event.details["reason"] == "Correzione dati anagrafici"
    assert event.details["restored_phase"] == LifecyclePhase.TEST


def test_riapertura_senza_transizione_di_chiusura_ripiega_su_go_live(closed_project, today, users):
    ProjectPhaseTransition.objects.filter(
        project=closed_project, to_phase=LifecyclePhase.CHIUSURA
    ).delete()

    reopened = closure_domain.reopen_project(
        closed_project,
        users[roles.ADMIN],
        reason="Storico transizioni non disponibile",
        next_verification_date=today + D(days=7),
    )
    reopened.refresh_from_db()
    assert reopened.lifecycle_phase == LifecyclePhase.GO_LIVE


def test_api_riapertura_richiede_data_e_pianifica_la_sessione(api_as, closed_project, today):
    url = f"{API}/projects/{closed_project.pk}/closure/reopen"
    admin = api_as(roles.ADMIN)

    missing = admin.post(url, {"reason": "Correzione dati anagrafici"}, format="json")
    assert missing.status_code == 400 and missing.json()["code"] == "regola-r3"

    when = today + D(days=14)
    ok = admin.post(
        url,
        {"reason": "Correzione dati anagrafici", "next_verification_date": when.isoformat()},
        format="json",
    )
    assert ok.status_code == 200, ok.content
    body = ok.json()
    assert body["status"] == "ATTIVO"
    assert body["lifecycle_phase"] == LifecyclePhase.TEST
    assert body["next_verification"] == {"date": when.isoformat(), "state": "OK"}
