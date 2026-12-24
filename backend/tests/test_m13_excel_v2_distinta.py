"""M13 · Excel v2: catalogo guidato dal template, aggancio per Distinta + sotto-progetto, consistenza."""

from __future__ import annotations

import datetime as dt

import openpyxl
import pytest

from catalog.models import CatalogVersion
from core import roles
from importers.controlli_apply import rollback_batch, run_import
from importers.controlli_parser import parse_workbook
from projects.models import Project

pytestmark = pytest.mark.django_db

AS_OF = dt.date(2026, 12, 18)

# 13 controlli del template v2 reale: AA-05/AA-06 BLOCCANTE (nel catalogo 2026.1 sono NON BLOCCANTE).
TEMPLATE = [
    ("AA-02", "Verifica aderenza della progettazione", "Aderenza architetturale", "BLOCCANTE"),
    ("AA-03", "Verifica aderenza della implementazione con ADR", "Aderenza architetturale", "BLOCCANTE"),
    ("AA-04", "Gestione casistiche di errore", "Aderenza architetturale", "NON BLOCCANTE"),
    ("AA-05", "Effetti indisponibilità", "Aderenza architetturale", "BLOCCANTE"),
    ("AA-06", "Resilienza e fallback", "Aderenza architetturale", "BLOCCANTE"),
    ("DOC-01", "Check completamento TE210.", "Documentale", "NON BLOCCANTE"),
    ("DOC-02", "Check completamento TF100.", "Documentale", "NON BLOCCANTE"),
    ("PRE-01", "Dashboard di monitoraggio", "Presidio", "BLOCCANTE"),
    ("PRE-02", "Gestione operativa ITSO", "Presidio", "BLOCCANTE"),
    ("PRE-03", "Log centralizzati", "Presidio", "NON BLOCCANTE"),
    ("PRE-04", "AM soluzioni cloud", "Presidio", "BLOCCANTE"),
    ("RES-01", "Sostenibilità carico ITTM", "Resilienza", "BLOCCANTE"),
    ("RES-02", "Test di carico", "Resilienza", "BLOCCANTE"),
]


def build(path, sheets, template=TEMPLATE):
    """sheets: lista di dict(title, b1, b2, date, outcome, overrides={row_offset: (text, scope, prio)})."""
    wb = openpyxl.Workbook()
    dati = wb.active
    dati.title = "Dati"
    dati["A1"] = "Conforme"
    dati["C1"] = "Data & BI"
    tpl = wb.create_sheet("Controlli Template")
    tpl["A5"] = "Codice controllo"
    for row, item in enumerate(template, start=6):
        for col, value in enumerate(item, start=1):
            tpl.cell(row, col, value)
    for spec in sheets:
        ws = wb.create_sheet(spec["title"])
        ws["A1"], ws["B1"] = "Progetto DISTINTA", spec.get("b1")
        ws["A2"], ws["B2"] = "SOTTO-PROGETTO", spec.get("b2")
        for col, value in zip(
            "ABCDE",
            ("Attività di controllo", "Scopo", "Priorità", "Esito", "Data del Controllo & Note"),
            strict=True,
        ):
            ws[f"{col}3"] = value
        ws["A4"], ws["E4"] = "Data", spec.get("date", "01/12/2026")
        ws["A5"], ws["E5"] = "Architetto", "Fabio Borsotti"
        ws["A6"], ws["E6"] = "PM", "Giovanna Inserra"
        ws["A7"], ws["B7"], ws["E7"] = "Ufficio Change", "Data & BI", "Data & BI"
        overrides = spec.get("overrides", {})
        for offset, (_code, text, scope, prio) in enumerate(template):
            text, scope, prio = overrides.get(offset, (text, scope, prio))
            row = 8 + offset
            ws.cell(row, 1, text)
            ws.cell(row, 2, scope)
            ws.cell(row, 3, prio)
            ws.cell(row, 4, spec.get("outcome", "Conforme"))
    wb.save(path)
    return path


def sheet(title, sd="1308 Adeguamento BCBS239: RISK", sub="", **extra):
    return {"title": title, "b1": sd, "b2": sub, **extra}


def test_template_genera_e_pubblica_nuova_versione_catalogo(tmp_path, users):
    path = build(tmp_path / "v2.xlsx", [sheet("A", sub="WAVE-1"), sheet("B", sub="Operational Risk")])
    res = run_import(path, as_of=AS_OF, user=users[roles.ADMIN])

    assert res.report["catalog"]["code"] == "2026.2" and res.report["catalog"]["created"] is True
    version = CatalogVersion.objects.get(code="2026.2")
    assert version.status == CatalogVersion.Status.PUBLISHED
    defs = {d.key.code: d for d in version.definitions.select_related("key")}
    assert len(defs) == 13 and "AA-01" not in defs and "PRE-05" not in defs
    assert defs["AA-05"].priority == "BLOCCANTE" and defs["AA-06"].priority == "BLOCCANTE"
    # testi ereditati dal catalogo di base (refusi corretti), non dal template
    assert defs["DOC-01"].procedure_ref == "PIA 02.05"
    assert {c["code"] for c in res.report["catalog"]["changes"]["changed"]} == {"AA-05", "AA-06"}
    assert set(res.report["catalog"]["changes"]["removed"]) == {"AA-01", "PRE-05"}
    for project in Project.objects.all():
        assert project.catalog_version == version
        assert project.controls.count() == 13

    # Re-import identico: stessa versione, nessuna nuova pubblicazione, progetti invariati.
    again = run_import(path, as_of=AS_OF, user=users[roles.ADMIN])
    assert again.report["catalog"] == {**again.report["catalog"], "code": "2026.2", "created": False}
    assert CatalogVersion.objects.count() == 2
    assert again.report["counters"]["projects_unchanged"] == 2


def test_dry_run_non_crea_il_catalogo(tmp_path, users):
    path = build(tmp_path / "v2.xlsx", [sheet("A", sub="WAVE-1")])
    res = run_import(path, as_of=AS_OF, dry_run=True, user=users[roles.ADMIN])
    assert res.report["catalog"]["created"] is True
    assert not CatalogVersion.objects.filter(code="2026.2").exists()


def test_rollback_elimina_la_versione_catalogo_creata(tmp_path, users):
    path = build(tmp_path / "v2.xlsx", [sheet("A", sub="WAVE-1")])
    res = run_import(path, as_of=AS_OF, user=users[roles.ADMIN])
    rollback_batch(res.batch, user=users[roles.ADMIN], reason="Prova rollback catalogo")
    assert not CatalogVersion.objects.filter(code="2026.2").exists()
    assert Project.objects.count() == 0


def test_aggancio_per_distinta_sopravvive_alla_rinomina_dello_sheet(tmp_path, users):
    run_import(build(tmp_path / "1.xlsx", [sheet("BCBS239 RISK", sub="WAVE-1")]), as_of=AS_OF)
    project = Project.objects.get()
    assert project.distinta_sd_id == 1308 and project.subproject_name == "WAVE-1"

    res = run_import(
        build(tmp_path / "2.xlsx", [sheet("0. BCBS239 Risk", sub="WAVE-1", outcome="Non conforme")]),
        as_of=AS_OF,
    )
    assert Project.objects.count() == 1
    project.refresh_from_db()
    assert project.legacy_sheet_name == "0. BCBS239 Risk"
    assert res.report["sheets"][0]["match"] == "distinta" and res.report["sheets"][0]["action"] == "updated"
    assert any(a.rule == "IMP-19" and "rinominato" in a.message for a in res.anomalies)


def test_progetto_creato_in_app_con_distinta_non_viene_duplicato(tmp_path, users, census_data):
    from domain import census

    project = census.create_project(census_data(name="Da app", owner=users[roles.SOLUTION_ARCHITECT]))
    Project.objects.filter(pk=project.pk).update(distinta_sd_id=1408, subproject_name="", managed_in_app=True)

    res = run_import(
        build(tmp_path / "v2.xlsx", [sheet("8.APP FB AI", sd="1408 Nuova App Family Banker - AI ")]),
        as_of=AS_OF,
    )
    assert Project.objects.count() == 1
    assert res.report["sheets"][0]["action"] == "ignored_managed_in_app"
    assert res.report["sheets"][0]["match"] == "distinta"


def test_chiave_distinta_ripetuta_e_id_mancante(tmp_path):
    path = build(
        tmp_path / "v2.xlsx",
        [
            sheet("X", sd="1565 Gestione Doppio CR"),
            sheet("Y", sd="1565 Gestione Doppio CR"),
            sheet("Z", sd="\tAdeguamento senza id", sub="Profittability"),
        ],
    )
    parsed = parse_workbook(path, AS_OF)
    errors = [a for a in parsed.anomalies if a.rule == "IMP-19" and a.severity == "ERROR"]
    assert len(errors) == 1 and "1565" in errors[0].message
    assert any(a.rule == "IMP-19" and a.sheet == "Z" and "senza ID" in a.message for a in parsed.anomalies)

    res = run_import(path, as_of=AS_OF)
    # chiave ripetuta: si aggancia per nome sheet, nessuna fusione dei due sheet
    assert res.report["counters"]["projects_created"] == 3
    assert {s["match"] for s in res.report["sheets"]} == {"new"}


def test_domande_non_omogenee_tra_sheet(tmp_path):
    diff = {3: ("Effetti indisponibilità", "Aderenza architetturale", "NON BLOCCANTE"),
            5: ("Testo diverso TE210", "Documentale", "NON BLOCCANTE")}  # fmt: skip
    path = build(tmp_path / "v2.xlsx", [sheet("A", sub="1"), sheet("B", sub="2", overrides=diff)])
    parsed = parse_workbook(path, AS_OF)
    summary = [a for a in parsed.anomalies if a.rule == "IMP-17" and a.sheet == "(tutti gli sheet)"]
    assert {(a.context["control"], a.context["aspect"]) for a in summary} == {
        ("AA-05", "priorità"),
        ("DOC-01", "testo"),
    }
    assert all(a.context["sheets"] == ["B"] for a in summary)
    cells = {a.cell for a in parsed.anomalies if a.sheet == "B" and a.rule == "IMP-17"}
    assert {"B11:C11", "A13"} <= cells


def test_struttura_v2_righe_extra_e_celle_intestazione(tmp_path):
    path = build(tmp_path / "v2.xlsx", [sheet("A", sub="1")])
    wb = openpyxl.load_workbook(path)
    ws = wb["A"]
    ws["A21"] = "Controllo aggiunto a mano"
    ws["B6"] = "Paolo Altro"  # PM di intestazione diverso dalla sessione
    wb.save(path)
    parsed = parse_workbook(path, AS_OF)
    assert any(a.rule == "IMP-20" and "A21" in a.cell for a in parsed.anomalies)
    assert any(a.rule == "IMP-07" and a.cell == "B6" for a in parsed.anomalies)


def test_progetto_importato_v1_migra_al_catalogo_del_template(tmp_path, users):
    """Un progetto già importato (catalogo 2026.1) agganciato per nome passa al 2026.2 senza perdere esiti."""
    path1 = build(tmp_path / "1.xlsx", [sheet("A", sub="WAVE-1")], template=[(*TEMPLATE[0][:3], "BLOCCANTE")])
    run_import(path1, as_of=AS_OF)
    project = Project.objects.get()
    assert project.catalog_version.code == "2026.1"  # sottoinsieme coerente: riuso del 2026.1

    run_import(build(tmp_path / "2.xlsx", [sheet("A", sub="WAVE-1", outcome="Non conforme")]), as_of=AS_OF)
    project.refresh_from_db()
    assert project.catalog_version.code == "2026.2"
    applicable = project.controls.filter(applicable=True)
    assert applicable.count() == 13
    assert all(c.definition.catalog_version.code == "2026.2" for c in applicable)
    assert project.sessions.get().assessments.filter(outcome="NON_CONFORME").count() == 13


def test_anomalie_informative_non_richiedono_decisione(tmp_path, api_as):
    """INFO senza correzione proposta = solo informativa; WARNING/ERROR o INFO con proposta = da decidere."""
    from imports.models import ImportAnomaly

    path = build(tmp_path / "v2.xlsx", [sheet("A", sd="1316 Sviluppi SCT Instant ", sub="1")])
    run_import(path, as_of=AS_OF)
    rows = api_as(roles.ADMIN).get("/api/v1/imports/anomalies?page_size=500").json()["results"]
    by_id = {str(a.pk): a for a in ImportAnomaly.objects.all()}
    assert rows and all("requires_decision" in r for r in rows)
    for row in rows:
        anomaly = by_id[row["id"]]
        expected = anomaly.severity != "INFO" or bool(anomaly.proposed_fix)
        assert row["requires_decision"] is expected
    assert any(r["requires_decision"] is False for r in rows)  # es. IMP-19 spazi superflui in B1
