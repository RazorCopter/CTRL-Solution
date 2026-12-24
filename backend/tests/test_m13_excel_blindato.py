"""M13 · Excel blindato per SharePoint (scripts/blinda_excel.py): correzioni, protezioni, import invariato."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from importers.controlli_apply import run_import
from importers.controlli_parser import parse_workbook
from tests.test_m13_excel_v2_distinta import AS_OF, build, sheet

pytestmark = pytest.mark.django_db
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "blinda_excel.py"


def blinda(src: Path, dst: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(src), str(dst), "--password", "prova", *extra],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip


@pytest.fixture
def blindato(tmp_path):
    overrides = {3: ("Effetti indisponibilità", "Aderenza architetturale", "NON BLOCCANTE")}
    src = build(tmp_path / "src.xlsx", [sheet("A", sub="WAVE-1"), sheet("B", sub="Op", overrides=overrides)])
    wb = openpyxl.load_workbook(src)
    wb["A"]["B1"] = "1308 Adeguamento BCBS239: RISK  "
    wb.save(src)
    dst = tmp_path / "blindato.xlsx"
    result = blinda(src, dst, "--sessions", "4")
    assert result.returncode == 0, result.stderr
    return src, dst, result.stdout


def test_correzioni_e_protezioni(blindato):
    src, dst, log = blindato
    assert "B!C11 (AA-05)" in log and "A!B1: spazi superflui rimossi" in log
    wb = openpyxl.load_workbook(dst)
    assert wb.sheetnames[:4] == ["Istruzioni", "Dati", "Controlli Template", "Modello progetto"]
    assert wb.security.lockStructure
    ws = wb["B"]
    assert ws["C11"].value == "BLOCCANTE"
    assert ws.protection.sheet and ws.protection.insertRows and ws.protection.insertColumns
    # bloccati: intestazione Distinta, controlli; sbloccati: esiti, note, metadati sessione, PM/ufficio
    assert all(ws[c].protection.locked for c in ("B1", "B2", "A8", "B8", "C8", "D3", "E3", "D4"))
    assert not any(ws[c].protection.locked for c in ("D8", "E8", "E4", "E5", "E6", "E7", "B6", "B7", "J20"))
    assert [ws.cell(3, c).value for c in range(4, 12)] == ["Esito", "Data del Controllo & Note"] * 4
    assert all(
        wb[n].protection.sheet for n in ("Dati", "Controlli Template", "Istruzioni", "Modello progetto")
    )
    formulas = {dv.formula1 for dv in ws.data_validations.dataValidation}
    assert {"Dati!$A$1:$A$4", "Dati!$C:$C"} <= formulas
    assert openpyxl.load_workbook(src)["B"]["C11"].value == "NON BLOCCANTE"  # origine intatta


def test_file_blindato_si_importa_senza_anomalie_di_struttura(blindato):
    _src, dst, _log = blindato
    parsed = parse_workbook(dst, AS_OF)
    assert {s.name for s in parsed.sheets} == {"A", "B"}  # Istruzioni e Modello ignorati
    assert not [
        a for a in parsed.anomalies if a.rule in ("IMP-17", "IMP-19", "IMP-20") and a.severity != "INFO"
    ]
    # le coppie di colonne vuote predisposte non generano anomalie né sessioni scartate
    assert all(s.discarded == 0 for s in parsed.sheets)
    assert not [a for a in parsed.anomalies if a.rule == "IMP-02"]
    res = run_import(dst, as_of=AS_OF)
    assert res.report["counters"]["projects_created"] == 2


def test_rifiuta_file_non_v2_e_sovrascrittura(tmp_path):
    src = build(tmp_path / "src.xlsx", [sheet("A")])
    assert blinda(src, src).returncode != 0
    wb = openpyxl.load_workbook(src)
    wb["A"]["A1"] = "Attività di controllo"
    wb.save(src)
    result = blinda(src, tmp_path / "out.xlsx")
    assert result.returncode != 0 and "layout v2" in result.stderr
