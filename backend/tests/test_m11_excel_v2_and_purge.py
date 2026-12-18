"""M11 · Test import Excel v2 (Codice controllo, Progetto DISTINTA, SOTTO-PROGETTO) e Admin purge-projects."""

from __future__ import annotations

import datetime as dt

import openpyxl
import pytest
from rest_framework.test import APIClient

from core import roles
from domain import census, reports
from importers.controlli_apply import run_import
from projects.models import Project

pytestmark = pytest.mark.django_db


def _build_excel_v2(path):
    wb = openpyxl.Workbook()
    ws_dati = wb.active
    ws_dati.title = "Dati"
    ws_dati["A1"] = "Conforme"
    ws_dati["C1"] = "Data & BI"

    ws_tpl = wb.create_sheet("Controlli Template")
    ws_tpl["B1"] = "Attività di controllo"
    ws_tpl["C1"] = "Scopo"
    ws_tpl["D1"] = "Priorità"
    ws_tpl["A5"] = "Codice controllo"
    controls_v2 = [
        ("AA-02", "Aderenza pattern", "Aderenza architetturale", "BLOCCANTE"),
        ("AA-03", "Aderenza ADR", "Aderenza architetturale", "BLOCCANTE"),
        ("DOC-01", "Check TE210", "Documentale", "NON BLOCCANTE"),
        ("RES-01", "Sostenibilità carico", "Resilienza", "BLOCCANTE"),
    ]
    for idx, (code, title, scope, prio) in enumerate(controls_v2, start=6):
        ws_tpl.cell(idx, 1, code)
        ws_tpl.cell(idx, 2, title)
        ws_tpl.cell(idx, 3, scope)
        ws_tpl.cell(idx, 4, prio)

    def add_subproject_sheet(sheet_title: str, sd_header: str, sub: str, date_val: str, first_outcome: str):
        ws = wb.create_sheet(sheet_title)
        ws["A1"] = "Progetto DISTINTA"
        ws["B1"] = sd_header
        ws["A2"] = "SOTTO-PROGETTO"
        ws["B2"] = sub
        ws["A3"] = "Attività di controllo"
        ws["B3"] = "Scopo"
        ws["C3"] = "Priorità"
        ws["D3"] = "Esito"
        ws["E3"] = "Data del Controllo & Note"
        ws["A4"] = "Data"
        ws["E4"] = date_val
        ws["A5"] = "Architetto"
        ws["E5"] = "Fabio Borsotti"
        ws["A6"] = "PM"
        ws["E6"] = "Giovanna Inserra"
        ws["A7"] = "Ufficio Change"
        ws["B7"] = "Data & BI"
        ws["E7"] = "Data & BI"
        for idx, (_code, title, scope, prio) in enumerate(controls_v2, start=8):
            ws.cell(idx, 1, title)
            ws.cell(idx, 2, scope)
            ws.cell(idx, 3, prio)
            ws.cell(idx, 4, first_outcome if idx == 8 else "Conforme")
            ws.cell(idx, 5, "Nota test")

    add_subproject_sheet(
        "BCBS239 RISK",
        "1308 Adeguamento ai principi della normativa BCBS239: RISK",
        "WAVE-1",
        "01/12/2026 [PRODUZIONE]",
        "Non conforme",
    )
    add_subproject_sheet(
        "4. BCBS239 Operational Risk",
        "1308 Adeguamento ai principi della normativa BCBS239: RISK",
        "Operational Risk",
        "10/12/2026",
        "Conforme",
    )
    wb.save(path)


def test_import_excel_v2_distinta_e_sottoprogetti(tmp_path, users):
    xlsx_path = tmp_path / "controlli_v2.xlsx"
    _build_excel_v2(xlsx_path)

    res = run_import(xlsx_path, as_of=dt.date(2026, 12, 18), dry_run=False, user=users[roles.ADMIN])
    assert res.report["counters"]["projects_created"] == 2

    p1 = Project.objects.get(legacy_sheet_name="BCBS239 RISK")
    p2 = Project.objects.get(legacy_sheet_name="4. BCBS239 Operational Risk")

    assert p1.distinta_sd_id == 1308
    assert p2.distinta_sd_id == 1308
    assert p1.subproject_name == "WAVE-1"
    assert p2.subproject_name == "Operational Risk"
    assert "WAVE-1" in p1.name
    assert "Operational Risk" in p2.name
    # Ogni sottoprogetto ha i propri controlli duplicati (solo i 4 del template applicabili)
    assert p1.controls.filter(applicable=True).count() == 4
    assert p2.controls.filter(applicable=True).count() == 4
    assert p1.sessions.count() == 1 and p1.sessions.get().executed_date == dt.date(2026, 12, 1)
    assert p2.sessions.count() == 1 and p2.sessions.get().executed_date == dt.date(2026, 12, 10)


def test_admin_purge_all_projects(census_data, today, users):
    admin = users[roles.ADMIN]
    arch = users[roles.SOLUTION_ARCHITECT]

    p_free = census.create_project(census_data(name="Progetto Eliminabile", owner=arch))
    p_with_report = census.create_project(census_data(name="Progetto Con Report", owner=arch))
    reports.create_project_snapshot(p_with_report, as_of=today, user=admin)

    # Non admin vietato
    c_arch = APIClient()
    c_arch.force_authenticate(arch)
    assert (
        c_arch.post(
            "/api/v1/system/purge-projects",
            {"confirm": "ELIMINA TUTTI I PROGETTI", "reason": "Test non autorizzato"},
            format="json",
        ).status_code
        == 403
    )

    # Admin senza conferma esatta -> 400
    c_admin = APIClient()
    c_admin.force_authenticate(admin)
    assert (
        c_admin.post(
            "/api/v1/system/purge-projects",
            {"confirm": "SI", "reason": "Pulizia completa test"},
            format="json",
        ).status_code
        == 400
    )

    # Admin con conferma esatta -> elimina p_free, archivia p_with_report
    r = c_admin.post(
        "/api/v1/system/purge-projects",
        {"confirm": "ELIMINA TUTTI I PROGETTI", "reason": "Pulizia per nuovo import Distinta"},
        format="json",
    )
    assert r.status_code == 200
    assert r.data["deleted_count"] == 1
    assert r.data["archived_count"] == 1
    assert not Project.objects.filter(pk=p_free.pk).exists()
    p_with_report.refresh_from_db()
    assert p_with_report.archived is True
