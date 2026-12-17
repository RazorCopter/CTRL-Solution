"""M4 · Blocco 1: assemblatori, ReportSnapshot/ReportFile, JSON canonico, immutabilità e riconciliazione con M3.

Test sintetici (dataset in-DB costruito con il dominio); i valori reali sono in `test_m4_snapshot_real.py`.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test.utils import CaptureQueriesContext

from assessments.models import BoardDecision, ControlAssessment, Evidence, Outcome, TechnicalDebt
from catalog.models import ControlKey
from core import roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent, KpiSettings
from domain import census, governance, kpi, reports
from domain import sessions as sd
from projects.models import Project
from registry.models import ChangeOffice, Person
from reports.canonical import canonical_dumps, payload_sha256, to_jsonable
from reports.models import ImmutableRecordError, ReportFile, ReportSnapshot

pytestmark = pytest.mark.django_db
D = dt.timedelta
NC, DR, OK = Outcome.NON_CONFORME, Outcome.DA_REVISIONARE, Outcome.CONFORME
TOP_KEYS = {"meta", "dashboard", "offices", "debts_open", "board_pending", "without_golive", "attention", "team", "catalogue", "projects"}
PROJECT_KEYS = {
    "meta", "dashboard", "project", "lifecycle", "stakeholders", "applications",
    "controls", "sessions", "open_points", "debts_open", "debts_extended", "board",
    "aging", "deliverables", "raid_open", "effort_summary", "evidences", "closure",
    "sessions_after_as_of",
}  # fmt: skip


# ── Costruzione dei dati ───────────────────────────────────────────────────


def by_code(session):
    return {
        a.project_control.definition.key.code: a
        for a in session.assessments.select_related("project_control__definition__key")
    }


def run(project, seq, outcomes, *, executed, today, nxt=None, due=None):
    """Valuta la sessione `seq` (tutto Conforme tranne `outcomes`) ed esegue a `executed`."""
    session = project.sessions.get(seq=seq)
    items = []
    for code, a in by_code(session).items():
        if a.outcome == Outcome.NON_APPLICABILE:
            continue
        item = {"id": a.pk, "outcome": outcomes.get(code, OK), "note": "x"}
        if due and code in due:
            item["due_date"] = due[code]
        items.append(item)
    sd.save_assessments(session, items)
    for code, outcome in outcomes.items():
        a = ControlAssessment.objects.get(pk=by_code(session)[code].pk)
        if outcome == NC and a.project_control.definition.priority == "BLOCCANTE":
            governance.escalate(a)
    return sd.execute_session(session, executed_date=executed, next_verification_date=nxt or today + D(days=30), on=today)


@pytest.fixture
def lead(users):
    return users[roles.LEAD_SOLUTION]


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def world(census_data, registry, today, users):
    """Alfa (senza go-live, 2 sessioni + bozza, Board e debito scaduto), Beta (altro ufficio), Gamma (senza sessioni)."""
    office2 = ChangeOffice.objects.create(name="Ufficio Due", kind="INTERNO")
    alfa = census.create_project(census_data(name="Alfa", golive_planned_date=None))
    beta = census.create_project(census_data(name="Beta", change_office=office2, owner=users[roles.LEAD_SOLUTION]))
    gamma = census.create_project(census_data(name="Gamma"))
    run(alfa, 1, {"AA-02": NC, "AA-03": DR, "DOC-01": NC}, executed=today - D(days=60), today=today, due={"DOC-01": today + D(days=20)})
    run(alfa, 2, {"AA-02": NC, "PRE-05": DR}, executed=today - D(days=20), today=today)
    run(beta, 1, {"PRE-04": DR}, executed=today, today=today)
    owner = Person.objects.create(full_name="Owner Debito", kind="ALTRO")
    debt = governance.create_debt(
        alfa, ControlKey.objects.get(code="AA-01"), owner=owner, due_date=today + D(days=5), external_id="#900", description="Rientro"
    )
    TechnicalDebt.objects.filter(pk=debt.pk).update(due_date=today - D(days=3))  # scaduto (R4 vieta di crearlo scaduto)
    s2 = alfa.sessions.get(seq=2)
    evidence = Evidence.objects.create(
        assessment=by_code(s2)["AA-03"], kind=Evidence.Kind.LINK, title="Verbale di verifica", url="https://example.org/v/1"
    )
    return {"alfa": alfa, "beta": beta, "gamma": gamma, "office2": office2, "debt": debt, "evidence": evidence}


@pytest.fixture
def portfolio_snapshot(world, today, lead):
    return reports.create_portfolio_snapshot(as_of=today, date_from=today - D(days=90), user=lead)


@pytest.fixture
def project_snapshot(world, today, lead):
    return reports.create_project_snapshot(world["alfa"], as_of=today, date_from=today - D(days=90), user=lead)


# ── JSON canonico ──────────────────────────────────────────────────────────


def test_canonico_ordine_chiavi_e_tipi():
    a = {"b": 1, "a": [dt.date(2026, 1, 2), Decimal("1.50"), uuid.UUID(int=1)], "è": "à"}
    b = {"è": "à", "a": [dt.date(2026, 1, 2), Decimal("1.50"), uuid.UUID(int=1)], "b": 1}
    assert canonical_dumps(a) == canonical_dumps(b)
    assert canonical_dumps(a) == '{"a":["2026-01-02","1.50","00000000-0000-0000-0000-000000000001"],"b":1,"è":"à"}'
    assert payload_sha256(a) == payload_sha256(b) and len(payload_sha256(a)) == 64
    assert canonical_dumps({"x": {3, 1, 2}}) == '{"x":[1,2,3]}'
    assert to_jsonable(dt.datetime(2026, 1, 1, 10, tzinfo=dt.UTC)) == "2026-01-01T10:00:00+00:00"


@pytest.mark.parametrize("bad", [1.5, float("nan"), object()])
def test_canonico_rifiuta_float_e_tipi_ignoti(bad):
    with pytest.raises(TypeError):
        canonical_dumps({"v": bad})


def test_hash_dipende_dal_contenuto():
    assert payload_sha256({"v": "1"}) != payload_sha256({"v": "2"})
    assert payload_sha256({"v": 1}) != payload_sha256({"v": "1"})


# ── Struttura e contenuto: portafoglio ─────────────────────────────────────


def test_portafoglio_struttura_metadati_e_hash(portfolio_snapshot, world, today, lead):
    snap = portfolio_snapshot
    payload = snap.payload
    assert set(payload) == TOP_KEYS
    assert (snap.kind, snap.project, snap.project_code) == ("PORTFOLIO", None, "")
    assert (snap.schema_version, snap.generator_version) == ("2", "reports-2.0")
    assert snap.payload_sha256 == payload_sha256(payload) and snap.is_intact()
    assert snapshot_ok(snap)
    meta = payload["meta"]
    assert meta["kind"] == "PORTFOLIO" and meta["as_of"] == today.isoformat() and meta["historical"] is False
    assert meta["state_at_generation"] == [] and meta["generated_by"]["username"] == lead.username
    assert meta["kpi_params"] == {"weight_blocking": 2, "weight_non_blocking": 1, "readiness_days": 30, "coverage_days": 45}
    assert [v["code"] for v in meta["catalog_versions"]] == ["2026.1"] == [v["code"] for v in snap.catalog_versions]
    assert snap.kpi_params == meta["kpi_params"] and snap.filters == meta["filters"]
    assert meta["options"] == {"include_project_appendix": True} == snap.options
    assert (snap.generated_by_username, snap.generated_by_user_id) == (lead.username, lead.pk)


def snapshot_ok(snap) -> bool:
    return reports.snapshot_integrity(snap)["intact"]


def test_portafoglio_sezioni_di_dettaglio(portfolio_snapshot, world, today):
    p = portfolio_snapshot.payload
    blocking = p["dashboard"]["cards"]["blocking"]
    assert (blocking["total"], blocking["non_conformi"], blocking["da_revisionare"]) == (3, 1, 2)
    # bloccanti per ufficio: somma = totale del cruscotto, NC/DR distinti
    offices = {o["name"]: o for o in p["offices"]}
    assert offices["Ufficio Prova"]["blocking"] == {"total": 2, "non_conformi": 1, "da_revisionare": 1}
    assert offices["Ufficio Due"]["blocking"] == {"total": 1, "non_conformi": 0, "da_revisionare": 1}
    assert sum(o["blocking"]["total"] for o in p["offices"]) == blocking["total"]
    assert offices["Ufficio Prova"]["iaa"] == next(g["iaa"] for g in p["dashboard"]["by_office"] if g["name"] == "Ufficio Prova")
    # debiti aperti: elenco con scadenza e flag «scaduto» (stessa regola di debts_board)
    (debt,) = p["debts_open"]
    assert (debt["project"], debt["control"], debt["external_id"], debt["owner"], debt["overdue"]) == ("SOL-2026-001", "AA-01", "#900", "Owner Debito", True)
    assert debt["due_date"] == (today - D(days=3)).isoformat()
    assert p["dashboard"]["cards"]["debts"] == {"open": 1, "overdue": 1}
    # Board in attesa e progetti senza go-live
    assert [(b["project"], b["control"]) for b in p["board_pending"]] == [("SOL-2026-001", "AA-02")]
    assert p["dashboard"]["debts_board"]["board"]["IN_ATTESA"] == 1
    assert [g["project"] for g in p["without_golive"]] == ["SOL-2026-001"]
    assert p["dashboard"]["cards"]["at_risk"]["without_golive"] == 1


def test_portafoglio_punti_di_attenzione_strutturati(portfolio_snapshot):
    items = {a["key"]: a for a in portfolio_snapshot.payload["attention"]}
    assert set(items) == {"blocking_open", "debts_overdue", "board_pending", "without_golive", "without_sessions"}
    assert items["blocking_open"]["count"] == 3 and items["blocking_open"]["projects"] == ["SOL-2026-001", "SOL-2026-002"]
    assert items["debts_overdue"] == {"key": "debts_overdue", "count": 1, "projects": ["SOL-2026-001"]}
    assert items["without_sessions"]["projects"] == ["SOL-2026-003"]  # Gamma: nessuna sessione eseguita
    assert all(set(i) == {"key", "count", "projects"} for i in items.values())  # nessun testo nel payload


def test_team_solo_dati_fattuali_in_ordine_alfabetico(portfolio_snapshot):
    team = portfolio_snapshot.payload["team"]
    assert team["note"] == "Carico e presidio: dati fattuali, non una valutazione delle persone."
    names = [m["name"] for m in team["members"]]
    assert names == sorted(names) and len(names) == 2
    assert all(set(m) == {"id", "name", "sessions", "projects", "owned"} for m in team["members"])  # nessun IAA/punteggio


def test_appendice_a_inclusa_di_default_ed_esclusa_se_richiesto(world, today, portfolio_snapshot):
    apx = portfolio_snapshot.payload["projects"]
    assert [p["code"] for p in apx] == ["SOL-2026-001", "SOL-2026-002", "SOL-2026-003"]
    alfa = apx[0]
    assert alfa["blocking"] == {"total": 2, "non_conformi": 1, "da_revisionare": 1}
    assert {(c["code"], c["outcome"]) for c in alfa["open_controls"]} == {("AA-02", NC), ("PRE-05", DR)}
    assert (alfa["debts_open"], alfa["board_pending"], alfa["ricicli"]) == (1, 1, 2)
    assert [s["iaa"] for s in alfa["series"]] == ["76.92", "84.62"]
    assert alfa["counts"][OK] == 11 and alfa["counts"]["NON_APPLICABILE"] == 2
    ranking = {r["code"]: r for r in portfolio_snapshot.payload["dashboard"]["ranking"]}
    assert alfa["iaa"] == ranking["SOL-2026-001"]["iaa"] == "84.62"  # valore del cruscotto, non ricalcolato
    assert apx[2]["series"] == [] and apx[2]["last_date"] is None
    # la scelta è congelata nello snapshot
    without = reports.create_portfolio_snapshot(as_of=today, date_from=today - D(days=90), include_project_appendix=False)
    assert without.payload["projects"] == [] and without.options == {"include_project_appendix": False}
    assert without.payload["meta"]["options"] == {"include_project_appendix": False}
    assert without.payload["dashboard"] == portfolio_snapshot.payload["dashboard"]


def test_appendice_b_catalogo_congelato(portfolio_snapshot):
    (cat,) = portfolio_snapshot.payload["catalogue"]
    assert cat["version"] == "2026.1" and len(cat["controls"]) == 15
    assert {"code", "title", "full_text", "scope", "priority", "procedure_ref", "evidence_required"} == set(cat["controls"][0])


def test_as_of_storico_porta_l_avvertenza_il_038(world, today):
    snap = reports.create_portfolio_snapshot(as_of=today - D(days=30), date_from=today - D(days=120))
    meta = snap.payload["meta"]
    assert meta["historical"] is True and meta["state_at_generation"] == ["next_verification", "board"]
    assert snap.payload["dashboard"]["as_of"] == (today - D(days=30)).isoformat()
    # a quella data Beta (sessione di oggi) non esiste ancora per il KPI
    assert {p["code"]: p["last_date"] for p in snap.payload["projects"]}["SOL-2026-002"] is None


def test_periodo_non_valido_e_rifiutato(world, today):
    with pytest.raises(RuleViolation) as future:
        reports.create_portfolio_snapshot(as_of=today + D(days=1))
    assert future.value.error_code == "regola-r1"
    with pytest.raises(RuleViolation):
        reports.create_portfolio_snapshot(as_of=today, date_from=today + D(days=1))
    with pytest.raises(RuleViolation):
        reports.create_project_snapshot(world["alfa"], as_of=today + D(days=1))
    assert ReportSnapshot.objects.count() == 0


# ── Struttura e contenuto: scheda progetto ─────────────────────────────────


def test_scheda_progetto_struttura_e_anagrafica(project_snapshot, world, today):
    snap, payload = project_snapshot, project_snapshot.payload
    assert set(payload) == PROJECT_KEYS
    assert (snap.kind, snap.project_id, snap.project_code) == ("PROJECT", world["alfa"].pk, "SOL-2026-001")
    assert snap.is_intact() and payload["meta"]["kind"] == "PROJECT"
    info = payload["project"]
    assert (info["code"], info["name"], info["status"], info["golive_planned_date"], info["catalog_version"]) == ("SOL-2026-001", "Alfa", "ATTIVO", None, "2026.1")
    assert info["suppliers"] == ["Fornitore Prova"] and info["links"][0]["label"] == "RFC-1"
    controls = {c["code"]: c for c in payload["controls"]}
    assert len(controls) == 15 and controls["RES-01"]["applicable"] is False and controls["RES-01"]["na_reason"] == "Nessun nuovo carico"
    assert controls["AA-02"]["priority"] == "BLOCCANTE"
    # il cruscotto del progetto è il motore M3 ristretto al progetto
    (row,) = payload["dashboard"]["ranking"]
    assert (row["code"], row["iaa"], row["blocking_open"]) == ("SOL-2026-001", "84.62", 2)


def test_scheda_progetto_matrice_sessioni_e_bozza(project_snapshot, today):
    sessions = project_snapshot.payload["sessions"]
    assert [(s["seq"], s["status"], s["draft"]) for s in sessions] == [(1, "ESEGUITA", False), (2, "ESEGUITA", False), (3, "PIANIFICATA", True)]
    assert [s["iaa"] for s in sessions] == ["76.92", "84.62", None]  # R1: la bozza non produce KPI
    assert sessions[0]["date"] == (today - D(days=60)).isoformat() == sessions[0]["executed_date"]
    assert sessions[2]["date"] == sessions[2]["planned_date"] and sessions[2]["executed_date"] is None
    assert sessions[1]["copied_from_seq"] == 1 and sessions[0]["architect"] == "u_solution_architect"
    changed = {a["code"] for a in sessions[1]["assessments"] if a["changed"]}
    assert changed == {"AA-03", "DOC-01", "PRE-05"}  # R2: differenze rispetto alla sessione di partenza
    assert not any(a["changed"] for a in sessions[0]["assessments"]) and not any(a["changed"] for a in sessions[2]["assessments"])
    assert len(sessions[1]["assessments"]) == 15 and sessions[1]["blocking"] == {"total": 2, "non_conformi": 1, "da_revisionare": 1}
    cell = next(a for a in sessions[0]["assessments"] if a["code"] == "DOC-01")
    assert (cell["outcome"], cell["due_date"]) == (NC, (today + D(days=20)).isoformat())
    assert next(a for a in sessions[1]["assessments"] if a["code"] == "AA-02")["board"] == "IN_ATTESA"


def test_scheda_progetto_punti_aperti_debiti_board_aging_evidenze(project_snapshot, today):
    p = project_snapshot.payload
    assert [(o["code"], o["outcome"], o["priority"]) for o in p["open_points"]] == [("AA-02", NC, "BLOCCANTE"), ("PRE-05", DR, "BLOCCANTE")]
    aa02 = p["open_points"][0]
    assert aa02["aging_days"] == 60 and aa02["board"] == "IN_ATTESA" and p["open_points"][1]["aging_days"] is None  # aging solo da NC
    (debt,) = p["debts_open"]
    assert (debt["external_id"], debt["overdue"], debt["owner"]) == ("#900", True, "Owner Debito")
    assert [(b["code"], b["status"]) for b in p["board"]] == [("AA-02", "IN_ATTESA")]
    episodes = {e["control"]: e for e in p["aging"]}
    assert (episodes["AA-02"]["open"], episodes["AA-02"]["days"]) == (True, 60)
    assert (episodes["DOC-01"]["open"], episodes["DOC-01"]["days"]) == (False, 40)
    (ev,) = p["evidences"]
    assert (ev["session_seq"], ev["code"], ev["kind"], ev["title"], ev["file_name"]) == (2, "AA-03", "LINK", "Verbale di verifica", "")
    assert p["closure"]["record"] is None and p["closure"]["checklist"]["can_close"] is False
    assert p["sessions_after_as_of"] == 0


def test_scheda_progetto_as_of_storico(world, today):
    snap = reports.create_project_snapshot(world["alfa"], as_of=today - D(days=30), date_from=today - D(days=120))
    p = snap.payload
    assert [(s["seq"], s["draft"]) for s in p["sessions"]] == [(1, False), (3, True)]  # S2 (−20 gg) è dopo as_of
    assert p["sessions_after_as_of"] == 1 and p["evidences"] == []  # evidenza caricata dopo as_of
    assert p["meta"]["historical"] is True and p["meta"]["state_at_generation"] == ["next_verification", "board"]
    assert p["dashboard"]["ranking"][0]["iaa"] == "76.92"
    assert [o["code"] for o in p["open_points"]] == ["AA-02", "AA-03", "DOC-01"]


def test_scheda_progetto_senza_sessioni_eseguite_e_chiuso(world, today):
    gamma = reports.create_project_snapshot(world["gamma"], as_of=today).payload
    assert [(s["seq"], s["draft"], s["iaa"]) for s in gamma["sessions"]] == [(1, True, None)]  # solo bozza, nessun KPI
    assert gamma["open_points"] == [] and gamma["aging"] == [] and gamma["dashboard"]["ranking"][0]["iaa"] is None
    Project.objects.filter(pk=world["gamma"].pk).update(status=Project.Status.CHIUSO)
    closed = reports.create_project_snapshot(world["gamma"], as_of=today)  # un progetto chiuso ha comunque la scheda
    assert closed.payload["project"]["status"] == "CHIUSO"


# ── Riconciliazione con l'API M3 ───────────────────────────────────────────


def api_body(client, **params):
    response = client.get("/api/v1/kpi/dashboard", params)
    assert response.status_code == 200, response.content
    return response.json()


@pytest.mark.parametrize("variant", ["default", "ufficio", "ambito_priorita", "stati", "pesi"])
def test_payload_dashboard_coincide_con_l_api(api_as, world, today, lead, variant):
    office = world["office2"]
    if variant == "pesi":
        settings_row = KpiSettings.get_solo()
        settings_row.weight_blocking, settings_row.readiness_days = 3, 15
        settings_row.save()
    query = {"as_of": today.isoformat(), "from": (today - D(days=90)).isoformat()}
    filters = kpi.Filters()
    if variant == "ufficio":
        query["office"], filters = str(office.pk), kpi.Filters(offices=frozenset({office.pk}))
    if variant == "ambito_priorita":
        query["scope"], query["priority"] = "ADERENZA,DOCUMENTALE", "BLOCCANTE"
        filters = kpi.Filters(scopes=frozenset({"ADERENZA", "DOCUMENTALE"}), priorities=frozenset({"BLOCCANTE"}))
    if variant == "stati":
        query["status"], filters = "ATTIVO,SOSPESO", kpi.Filters(statuses=frozenset({"ATTIVO", "SOSPESO"}))
    body = api_body(api_as(roles.MONITORAGGIO), **query)
    snap = reports.create_portfolio_snapshot(
        as_of=today, date_from=today - D(days=90), preset="custom", filters=filters, user=lead
    )
    applied, _options = body.pop("applied"), body.pop("options")
    assert snap.payload["dashboard"] == body  # stessa fonte: nessun ricalcolo né arrotondamento diverso
    assert snap.payload["meta"]["filters"] == applied == snap.filters


def test_dashboard_della_scheda_progetto_coincide_con_l_api_filtrata(api_as, world, today):
    snap = reports.create_project_snapshot(world["alfa"], as_of=today, date_from=today - D(days=90))
    body = api_body(
        api_as(roles.LEAD_SOLUTION), as_of=today.isoformat(), **{"from": (today - D(days=90)).isoformat()},
        office=str(world["alfa"].change_office_id), architect=str(world["alfa"].owner_id),
    )  # fmt: skip
    ours = snap.payload["dashboard"]["ranking"][0]
    api_row = next(r for r in body["ranking"] if r["code"] == "SOL-2026-001")
    assert ours == api_row  # la riga del progetto è identica a quella del cruscotto di portafoglio


# ── Immutabilità ───────────────────────────────────────────────────────────


def test_trigger_installato():
    with connection.cursor() as cursor:
        cursor.execute("SELECT tgname FROM pg_trigger WHERE tgrelid = 'reports_reportsnapshot'::regclass AND NOT tgisinternal")
        assert [r[0] for r in cursor.fetchall()] == ["reports_reportsnapshot_immutable"]


def test_immutabile_a_livello_applicativo(portfolio_snapshot):
    snap = ReportSnapshot.objects.get(pk=portfolio_snapshot.pk)
    snap.project_code = "X"
    with pytest.raises(ImmutableRecordError):
        snap.save()
    with pytest.raises(ImmutableRecordError):
        snap.delete()
    with pytest.raises(ImmutableRecordError):
        ReportSnapshot.objects.filter(pk=snap.pk).update(project_code="X")
    with pytest.raises(ImmutableRecordError):
        ReportSnapshot.objects.all().delete()
    with pytest.raises(ImmutableRecordError):
        ReportSnapshot.objects.bulk_update([snap], ["project_code"])
    assert ReportSnapshot.objects.get(pk=snap.pk).project_code == ""


def test_immutabile_nel_database_anche_da_sql_grezzo(portfolio_snapshot):
    pk = portfolio_snapshot.pk
    attempts = [
        ("UPDATE reports_reportsnapshot SET project_code = 'X' WHERE id = %s", [pk]),
        ("UPDATE reports_reportsnapshot SET payload = '{}'::jsonb WHERE id = %s", [pk]),
        ("DELETE FROM reports_reportsnapshot WHERE id = %s", [pk]),
        ("UPDATE reports_reportsnapshot SET project_code = 'X'", []),
        ("DELETE FROM reports_reportsnapshot", []),
    ]
    for sql, args in attempts:
        with pytest.raises(IntegrityError, match="immutabile"), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, args)
    # aggirando l'override del queryset applicativo si arriva al trigger
    with pytest.raises(IntegrityError, match="immutabile"), transaction.atomic():
        ReportSnapshot._base_manager.filter(pk=pk).update(project_code="X")
    with pytest.raises(IntegrityError, match="immutabile"), transaction.atomic():
        ReportSnapshot._base_manager.filter(pk=pk)._raw_delete(using="default")
    assert ReportSnapshot.objects.get(pk=pk).is_intact()


def test_insert_resta_possibile_e_gli_snapshot_si_accumulano(world, today):
    first = reports.create_portfolio_snapshot(as_of=today)
    second = reports.create_portfolio_snapshot(as_of=today)
    assert first.pk != second.pk and first.payload_sha256 != second.payload_sha256  # generated_at nel meta
    assert ReportSnapshot.objects.count() == 2


def test_hash_errato_alla_creazione_e_rifiutato(world, today):
    snap = reports.create_portfolio_snapshot(as_of=today)
    clone = ReportSnapshot(
        kind="PORTFOLIO", as_of=today, date_from=today, generated_at=snap.generated_at, schema_version="1",
        generator_version="x", payload=snap.payload, payload_sha256="0" * 64,
    )  # fmt: skip
    with pytest.raises(ImmutableRecordError):
        clone.save()


def test_vincoli_di_tipo_e_formato(world, today, portfolio_snapshot):
    payload = {"a": "1"}
    common = {"as_of": today, "date_from": today, "generated_at": portfolio_snapshot.generated_at, "schema_version": "1", "generator_version": "x"}
    with pytest.raises(IntegrityError), transaction.atomic():  # progetto obbligatorio per la scheda
        ReportSnapshot(kind="PROJECT", payload=payload, payload_sha256=payload_sha256(payload), **common).save()
    with pytest.raises(IntegrityError), transaction.atomic():  # il portafoglio non ha progetto
        ReportSnapshot(kind="PORTFOLIO", project=world["alfa"], payload=payload, payload_sha256=payload_sha256(payload), **common).save()


def test_manomissione_del_payload_e_rilevata_dall_hash(portfolio_snapshot):
    pk = portfolio_snapshot.pk
    with transaction.atomic():
        with connection.cursor() as cursor:  # solo un amministratore del DB può disattivare il trigger (DDL transazionale)
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")  # esaurisce gli eventi FK differiti dell'INSERT di test
            cursor.execute("ALTER TABLE reports_reportsnapshot DISABLE TRIGGER reports_reportsnapshot_immutable")
            cursor.execute(
                "UPDATE reports_reportsnapshot SET payload = jsonb_set(payload, '{dashboard,cards,iaa_banca,value}', '\"99.99\"') WHERE id = %s",
                [pk],
            )
        check = reports.snapshot_integrity(portfolio_snapshot)
        assert check["intact"] is False and check["stored"] != check["computed"]
        transaction.set_rollback(True)
    assert reports.snapshot_integrity(portfolio_snapshot)["intact"] is True


def test_snapshot_invariato_dopo_modifiche_a_parametri_dati_e_anagrafiche(world, today, portfolio_snapshot, project_snapshot):
    before = {s.pk: (s.payload, s.payload_sha256) for s in (portfolio_snapshot, project_snapshot)}
    # parametri KPI, sessioni, debiti, Board, anagrafiche, progetto
    row = KpiSettings.get_solo()
    row.weight_blocking, row.coverage_days = 5, 10
    row.save()
    run(world["beta"], 2, {"PRE-04": NC, "AA-02": NC}, executed=today, today=today)
    governance.close_debt(TechnicalDebt.objects.get(pk=world["debt"].pk), "chiuso")
    decision = BoardDecision.objects.get(project=world["alfa"], control_key__code="AA-02")
    governance.decide_board(decision, "APPROVATA_DEROGA", reference="Verbale 7", on=today)
    ChangeOffice.objects.filter(pk=world["office2"].pk).update(name="Ufficio Rinominato")
    Project.objects.filter(pk=world["alfa"].pk).update(name="Alfa rinominato", golive_planned_date=today + D(days=5))
    Person.objects.filter(full_name="Owner Debito").update(full_name="Altro Nome")
    for pk, (payload, sha) in before.items():
        fresh = ReportSnapshot.objects.get(pk=pk)
        assert (fresh.payload, fresh.payload_sha256) == (payload, sha) and fresh.is_intact()
        assert fresh.payload["meta"]["kpi_params"]["weight_blocking"] == 2
    # un nuovo snapshot invece riflette lo stato attuale
    now = reports.create_portfolio_snapshot(as_of=today)
    assert now.payload["meta"]["kpi_params"]["weight_blocking"] == 5
    assert now.payload["dashboard"]["cards"]["debts"] == {"open": 0, "overdue": 0}
    assert {b["project"] for b in now.payload["board_pending"]} == {"SOL-2026-002"}  # la deroga di Alfa non è più «in attesa»
    assert now.payload_sha256 != before[portfolio_snapshot.pk][1]


def test_audit_generazione_e_nessuna_fk_utente(make_user, world, today):
    temp = make_user("tmp_architect", roles.SOLUTION_ARCHITECT)
    snap = reports.create_project_snapshot(world["alfa"], as_of=today, user=temp)
    event = AdminAuditEvent.objects.get(action="report.generated", target_id=str(snap.pk))
    assert (event.actor_username, event.target_type) == ("tmp_architect", "ReportSnapshot")
    assert event.details["payload_sha256"] == snap.payload_sha256 and event.details["project"] == "SOL-2026-001"
    temp.delete()  # l'utente può sparire: lo snapshot (e il trigger) non ne risentono
    fresh = ReportSnapshot.objects.get(pk=snap.pk)
    assert fresh.generated_by_username == "tmp_architect" and fresh.is_intact()


def test_il_progetto_con_snapshot_non_si_cancella(world, today, project_snapshot):
    with pytest.raises(ProtectedError):
        world["alfa"].delete()


# ── ReportFile ─────────────────────────────────────────────────────────────


def test_report_file_ready_immutabile_e_rerender_crea_nuova_riga(media, portfolio_snapshot, lead):
    first = reports.store_report_file(portfolio_snapshot, b"%PDF-1.4 uno", pages=3, renderer="reportlab", renderer_version="9.9", user=lead)
    second = reports.store_report_file(portfolio_snapshot, b"%PDF-1.4 due", pages=4, renderer="reportlab", renderer_version="9.9", user=lead)
    assert first.pk != second.pk and first.file.name != second.file.name
    assert (first.status, first.bytes, first.pages, first.created_by_username) == ("READY", 12, 3, lead.username)
    assert len(first.sha256) == 64 and reports.verify_report_file(first) and reports.verify_report_file(second)
    assert portfolio_snapshot.files.count() == 2
    with pytest.raises(ImmutableRecordError):
        first.pages = 99
        first.save()
    with pytest.raises(ImmutableRecordError):
        first.delete()
    with pytest.raises(ImmutableRecordError):
        ReportFile.objects.filter(pk=first.pk).update(pages=1)
    # il file su disco alterato non supera la verifica dell'hash
    with first.file.open("rb") as handle:
        assert handle.read() == b"%PDF-1.4 uno"
    (media / first.file.name).write_bytes(b"%PDF-1.4 manomesso")
    assert reports.verify_report_file(ReportFile.objects.get(pk=first.pk)) is False
    assert reports.verify_report_file(second) is True


def test_render_fallito_conserva_lo_snapshot_e_audita(media, portfolio_snapshot, lead):
    failed = reports.store_report_failure(portfolio_snapshot, "  font mancante ", renderer="reportlab", renderer_version="9.9", user=lead)
    assert (failed.status, failed.error, failed.file.name, failed.sha256) == ("FAILED", "font mancante", "", "")
    assert reports.verify_report_file(failed) is False
    assert AdminAuditEvent.objects.filter(action="report.failed", target_id=str(portfolio_snapshot.pk)).count() == 1
    retry = reports.store_report_file(portfolio_snapshot, b"%PDF-ok", renderer="reportlab", renderer_version="9.9")
    assert [f.status for f in portfolio_snapshot.files.order_by("created_at")] == ["FAILED", "READY"]
    assert retry.pages is None and portfolio_snapshot.is_intact()


def test_vincoli_report_file(media, portfolio_snapshot):
    with pytest.raises(IntegrityError), transaction.atomic():  # READY senza artefatto
        ReportFile.objects.create(snapshot=portfolio_snapshot, status="READY")
    with pytest.raises(IntegrityError), transaction.atomic():  # FAILED senza errore
        ReportFile.objects.create(snapshot=portfolio_snapshot, status="FAILED")
    reports.store_report_file(portfolio_snapshot, b"x", renderer="r", renderer_version="1")
    with pytest.raises(ProtectedError):  # lo snapshot con artefatti non si cancella nemmeno aggirando il livello applicativo
        ReportSnapshot._base_manager.filter(pk=portfolio_snapshot.pk).delete()


# ── Determinismo e costo ───────────────────────────────────────────────────


def test_assemblaggio_deterministico_a_parita_di_input(world, today, lead):
    now = dt.datetime(2026, 11, 26, 12, 0, tzinfo=dt.UTC)
    a = reports.create_portfolio_snapshot(as_of=today, date_from=today - D(days=90), user=lead, now=now)
    b = reports.create_portfolio_snapshot(as_of=today, date_from=today - D(days=90), user=lead, now=now)
    assert a.pk != b.pk and a.payload == b.payload and a.payload_sha256 == b.payload_sha256
    pa = reports.create_project_snapshot(world["alfa"], as_of=today, user=lead, now=now)
    pb = reports.create_project_snapshot(world["alfa"], as_of=today, user=lead, now=now)
    assert pa.payload_sha256 == pb.payload_sha256 and pa.generated_at == now


def test_query_fisse_rispetto_al_numero_di_progetti(world, census_data, today):
    def count() -> int:
        with CaptureQueriesContext(connection) as ctx:
            reports.create_portfolio_snapshot(as_of=today, date_from=today - D(days=90))
        return len(ctx)

    before = count()
    for i in range(4):
        census.create_project(census_data(name=f"Extra {i}"))
    assert count() == before  # nessun N+1 con il doppio dei progetti (Appendice A inclusa)
