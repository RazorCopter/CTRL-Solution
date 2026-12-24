r"""Blinda l'Excel dei controlli (layout v2) prima della pubblicazione su SharePoint.

    cd backend; python scripts\blinda_excel.py ..\excel\ControlliSolution_2026_ok.xlsx ^
        ..\excel\ControlliSolution_2026_protetto.xlsx --password "<password>"

Cosa fa (il file di origine non viene modificato):

1. allinea gli sheet al foglio «Controlli Template» (testo, scopo, priorità di ogni controllo)
   e normalizza gli spazi superflui di B1/B2 e delle priorità;
2. predispone in ogni sheet almeno N coppie di colonne sessione (Esito + Data del Controllo &
   Note) con intestazioni e formato, così non servono inserimenti di colonne;
3. ricrea i menu a tendina (Esito da Dati!A1:A4, Ufficio Change da Dati!C) e un controllo
   sulla data della sessione;
4. protegge ogni sheet lasciando modificabili solo le celle da compilare (sessioni, PM e
   Ufficio di progetto) e protegge la struttura della cartella (niente fogli aggiunti, rinominati,
   spostati o eliminati);
5. aggiunge i fogli «Istruzioni» e «Modello progetto» (ignorati dall'import).

La protezione di Excel evita le modifiche accidentali, non è un controllo di sicurezza.
"""

from __future__ import annotations

import argparse
import sys
import warnings
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, Protection
from openpyxl.utils import get_column_letter
from openpyxl.workbook.protection import WorkbookProtection
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from importers.controlli_parser import (
    INSTRUCTIONS_SHEET,
    MODEL_SHEET,
    SKIP_SHEETS,
    TEMPLATE_SHEET,
    clean_text,
)

FIRST_CTL_ROW = 8
FIRST_SESSION_COL = 4
ESITO = "Esito"
NOTE = "Data del Controllo & Note"
UNLOCKED = Protection(locked=False)
LOCKED = Protection(locked=True)


def template_controls(ws) -> list[tuple[str, str, str, str]]:
    rows = []
    row = 6
    while clean_text(ws.cell(row, 1).value) or clean_text(ws.cell(row, 2).value):
        rows.append(tuple(clean_text(ws.cell(row, c).value) or "" for c in range(1, 5)))
        row += 1
    return rows


def session_pairs(ws) -> list[int]:
    """Colonne «Esito» (riga 3) seguite da una colonna note."""
    cols = []
    col = FIRST_SESSION_COL
    max_col = ws.max_column  # ws.cell() crea celle: il limite va fissato prima del ciclo
    while col <= max_col:
        head = (clean_text(ws.cell(3, col).value) or "").casefold()
        nxt = (clean_text(ws.cell(3, col + 1).value) or "").casefold()
        if head == "esito" and ("note" in nxt or nxt.startswith("esito &")):
            cols.append(col)
            col += 2
        else:
            col += 1
    return cols


def copy_column_style(ws, src: int, dst: int, last_row: int) -> None:
    for row in range(1, last_row + 1):
        a, b = ws.cell(row, src), ws.cell(row, dst)
        if a.has_style:
            b.font, b.border, b.fill = copy(a.font), copy(a.border), copy(a.fill)
            b.number_format, b.alignment = a.number_format, copy(a.alignment)
    width = ws.column_dimensions[get_column_letter(src)].width
    if width:
        ws.column_dimensions[get_column_letter(dst)].width = width


def harden_project_sheet(ws, controls, min_pairs: int, password: str, log: list[str]) -> None:
    name = ws.title
    last_row = FIRST_CTL_ROW + len(controls) - 1
    # 1. allineamento al template e normalizzazione
    for cell in ("B1", "B2"):
        raw = ws[cell].value
        if isinstance(raw, str) and raw != (clean_text(raw) or ""):
            ws[cell].value = clean_text(raw)
            log.append(f"{name}!{cell}: spazi superflui rimossi")
    for offset, (code, text, scope, prio) in enumerate(controls):
        row = FIRST_CTL_ROW + offset
        for col, expected in ((1, text), (2, scope), (3, prio)):
            cell = ws.cell(row, col)
            if clean_text(cell.value) != expected:
                log.append(f"{name}!{cell.coordinate} ({code}): «{clean_text(cell.value)}» → «{expected}»")
            if cell.value != expected:
                cell.value = expected

    # 2. coppie sessione: completa l'orfana finale e aggiunge colonne fino a min_pairs
    pairs = session_pairs(ws)
    style_src = pairs[0] if pairs else FIRST_SESSION_COL
    col = (pairs[-1] + 2) if pairs else FIRST_SESSION_COL
    while len(pairs) < min_pairs:
        if (clean_text(ws.cell(3, col).value) or "").casefold() not in ("", "esito"):
            col += 1
            continue
        ws.cell(3, col).value = ESITO
        ws.cell(3, col + 1).value = NOTE
        copy_column_style(ws, style_src, col, last_row)
        copy_column_style(ws, style_src + 1, col + 1, last_row)
        pairs.append(col)
        col += 2
    last_col = pairs[-1] + 1

    # 3. convalide (le precedenti x14 non sono conservate da openpyxl: si ricreano)
    ws.data_validations.dataValidation = []
    esito = DataValidation(
        type="list", formula1="Dati!$A$1:$A$4", allow_blank=True, showErrorMessage=True,
        errorTitle="Esito non valido", error="Scegli un valore dall'elenco: Conforme, Non conforme, "
        "Da revisionare, Non applicabile.", promptTitle="Esito", prompt="Scegli dall'elenco.",
    )  # fmt: skip
    office = DataValidation(
        type="list", formula1="Dati!$C:$C", allow_blank=True, showErrorMessage=True,
        errorTitle="Ufficio non in anagrafica", error="Scegli un ufficio dall'elenco (foglio Dati).",
    )  # fmt: skip
    ws.add_data_validation(esito)
    ws.add_data_validation(office)
    office.add("B7")
    for c in pairs:
        esito.add(f"{get_column_letter(c)}{FIRST_CTL_ROW}:{get_column_letter(c)}{last_row}")
        note = get_column_letter(c + 1)
        office.add(f"{note}7")
        date = DataValidation(
            type="custom", formula1=f"OR(ISBLANK({note}4),ISNUMBER({note}4),ISNUMBER(DATEVALUE(LEFT({note}4,10))))",
            allow_blank=True, showErrorMessage=True, errorStyle="warning", errorTitle="Data sessione",
            error="Inserisci la data come gg/mm/aaaa (eventuale nota dopo, es. «01/12/2026 [PRODUZIONE]»).",
            promptTitle="Data della sessione", prompt="gg/mm/aaaa",
        )  # fmt: skip
        ws.add_data_validation(date)
        date.add(f"{note}4")

    # 4. protezione: tutto bloccato tranne le celle da compilare
    for row in ws.iter_rows(
        min_row=1, max_row=max(ws.max_row, last_row), max_col=max(ws.max_column, last_col)
    ):
        for cell in row:
            cell.protection = LOCKED
    editable = ["B6", "B7"]
    for c in pairs:
        for cc in (c, c + 1):
            letter = get_column_letter(cc)
            editable += [
                f"{letter}{r}" for r in range(4, last_row + 1) if not (cc == c and r < FIRST_CTL_ROW)
            ]
    for ref in editable:
        ws[ref].protection = UNLOCKED
    ws.protection.sheet = True
    ws.protection.password = password
    # consentiti: selezione e ridimensionamento righe/colonne; vietati inserimenti, eliminazioni, ordinamenti
    ws.protection.formatColumns = False
    ws.protection.formatRows = False
    ws.protection.selectLockedCells = False
    ws.protection.selectUnlockedCells = False


def lock_whole_sheet(ws, password: str) -> None:
    ws.protection.sheet = True
    ws.protection.password = password
    ws.protection.formatColumns = False
    ws.protection.formatRows = False


def build_instructions(wb, password: str) -> None:
    ws = wb.create_sheet(INSTRUCTIONS_SHEET, 0)
    lines = [
        ("Excel Controlli Solution — istruzioni", True),
        ("", False),
        (
            "Ogni foglio progetto è protetto: si compilano solo le celle delle sessioni e PM/Ufficio di progetto.",
            False,
        ),
        (
            "• Riga 4 (colonne Note): data della sessione gg/mm/aaaa, es. 01/12/2026 o «01/12/2026 [PRODUZIONE]».",
            False,
        ),
        (
            "• Righe 5-7 (colonne Note): Architetto, PM, Ufficio Change della sessione (Ufficio dall'elenco).",
            False,
        ),
        (
            "• Righe 8-20: colonna «Esito» dall'elenco (Conforme, Non conforme, Da revisionare, Non applicabile) e nota.",
            False,
        ),
        ("• B6 / B7: PM e Ufficio Change di progetto.", False),
        (
            "• Una sessione si compila in una coppia di colonne libera (Esito + Data del Controllo & Note), a destra.",
            False,
        ),
        ("", False),
        (
            "Non modificabili (li gestisce IT Architecture): Progetto DISTINTA (B1), SOTTO-PROGETTO (B2),",
            False,
        ),
        (
            "testi, scopo e priorità dei controlli (dal foglio «Controlli Template»), fogli Dati e Controlli Template.",
            False,
        ),
        ("Non si possono aggiungere, rinominare o eliminare fogli.", False),
        ("", False),
        (
            "Nuovo progetto (solo amministratore del file): Revisione → Proteggi cartella di lavoro (rimuovere),",
            False,
        ),
        (
            "duplicare «Modello progetto», rinominarlo, compilare B1 «<ID SD> <nome Solution Design>» e B2,",
            False,
        ),
        ("poi riattivare «Proteggi cartella di lavoro». Il foglio duplicato resta protetto.", False),
        ("", False),
        ("Password di protezione: chiedere all'amministratore del file (IT Architecture).", False),
    ]
    for row, (text, bold) in enumerate(lines, start=1):
        cell = ws.cell(row, 1, text)
        cell.font = Font(bold=bold, size=14 if row == 1 else 11)
        cell.alignment = Alignment(wrap_text=False)
    ws.column_dimensions["A"].width = 120
    lock_whole_sheet(ws, password)


def build_model(wb, source_ws, controls, min_pairs: int, password: str) -> None:
    """Foglio vuoto da duplicare per un nuovo progetto (ignorato dall'import)."""
    ws = wb.copy_worksheet(source_ws)
    ws.title = MODEL_SHEET
    wb.move_sheet(ws, offset=wb.sheetnames.index(TEMPLATE_SHEET) + 1 - wb.sheetnames.index(MODEL_SHEET))
    ws["B1"].value = "<ID SD> <nome Solution Design>"
    ws["B2"].value = None
    for row in range(4, FIRST_CTL_ROW + len(controls)):
        start = 2 if row in (6, 7) else FIRST_SESSION_COL  # B6/B7 = PM e Ufficio di progetto
        for col in range(start, ws.max_column + 1):
            ws.cell(row, col).value = None
    harden_project_sheet(ws, controls, min_pairs, password, [])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--password", required=True)
    parser.add_argument("--sessions", type=int, default=12, help="coppie di colonne sessione per sheet")
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows cp1252
    sys.stderr.reconfigure(encoding="utf-8")
    args = parser.parse_args()
    if args.source.resolve() == args.target.resolve():
        parser.error("il file di destinazione deve essere diverso dall'origine")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(args.source)
    if (
        TEMPLATE_SHEET not in wb.sheetnames
        or clean_text(wb[TEMPLATE_SHEET]["A5"].value) != "Codice controllo"
    ):
        sys.exit("Foglio «Controlli Template» v2 assente (A5 = «Codice controllo»).")
    tpl = wb[TEMPLATE_SHEET]
    controls = template_controls(tpl)
    for offset in range(len(controls)):  # priorità del template senza spazi superflui
        cell = tpl.cell(6 + offset, 4)
        if cell.value != controls[offset][3]:
            cell.value = controls[offset][3]

    log: list[str] = []
    projects = [ws for ws in wb.worksheets if ws.title not in SKIP_SHEETS]
    for ws in projects:
        if not (clean_text(ws["A1"].value) or "").casefold().startswith("progetto distinta"):
            sys.exit(f"Sheet «{ws.title}» non in layout v2 (A1 ≠ «Progetto DISTINTA»).")
        harden_project_sheet(ws, controls, args.sessions, args.password, log)
    for name in ("Dati", TEMPLATE_SHEET):
        lock_whole_sheet(wb[name], args.password)

    build_instructions(wb, args.password)
    build_model(wb, projects[-1], controls, args.sessions, args.password)

    wb.security = WorkbookProtection(workbookPassword=args.password, lockStructure=True)
    wb.active = 0
    args.target.parent.mkdir(parents=True, exist_ok=True)
    wb.save(args.target)
    print(f"Salvato {args.target} — {len(projects)} sheet progetto, {len(controls)} controlli.")
    for line in log:
        print("  ·", line)


if __name__ == "__main__":
    main()
