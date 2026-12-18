"""Parser puro (senza DB) di `ControlliSolution_2026.xlsx` con rilevazione anomalie IMP-01..17.

Il parser legge e normalizza ma **non corregge mai gli esiti**: dove la nota è incoerente con
l'esito (IMP-09) produce un'anomalia con la correzione proposta, che l'architetto accetta o
rifiuta (Discovery §5.7). Tutta la scrittura su DB è in `controlli_apply.py`.

Layout atteso di ogni sheet progetto (Discovery §2.1):

* riga 1: intestazioni; le coppie (Esito, Data del Controllo & Note) partono dalla colonna D;
* righe 2..5 nella colonna Note: Data, Architetto, PM, Ufficio Change della sessione;
* righe 6..20: i 15 controlli (colonna A = testo, B = scopo, C = priorità).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter

from catalog.seed import SCOPE_LABEL_TO_CODE, SEED_2026_1

SKIP_SHEETS = ("Dati", "Controlli Template")
FIRST_CONTROL_ROW = 6
LAST_CONTROL_ROW = FIRST_CONTROL_ROW + len(SEED_2026_1) - 1
FIRST_SESSION_COL = 4

OUTCOME_BY_LABEL = {
    "conforme": "CONFORME",
    "non conforme": "NON_CONFORME",
    "da revisionare": "DA_REVISIONARE",
    "non applicabile": "NON_APPLICABILE",
}
OUTCOME_LABEL = {v: k.capitalize() for k, v in OUTCOME_BY_LABEL.items()}
PREFIX_OUTCOME = {
    "conforme": "CONFORME",
    "non conforme": "NON_CONFORME",
    "parziale": "DA_REVISIONARE",
}

# Valori copiati dal template Excel: una sessione che li contiene è un segnaposto (IMP-01).
PLACEHOLDER_PM = "pippo pasticio"
PLACEHOLDER_OFFICE = "it architecture"

# Nomi abbreviati -> persona completa (Q1: "Di Salvo" = Salvatore Angelo Di Salvo).
ARCHITECT_ALIASES = {"di salvo": "Salvatore Angelo Di Salvo"}

# Rumore nell'anagrafica `Dati!C` (IMP-15).
REGISTRY_NOISE = {"da valorizzare sempre", "external"}
REGISTRY_NOISE_PREFIXES = ("test_",)
# Quasi-duplicati noti (Discovery §2.1): proposti per merge, mai uniti automaticamente.
NEAR_DUPLICATES = (
    (
        "SACDI – Servizi Applicativi Comuni & Data Integration",
        "Servizi Applicativi Comuni & Data Integration",
    ),
    ("Gestione Core Banking & Regulatory", "Core Banking e Regulatory"),
    ("Gestione Fabbriche Fondi, Vita e Danni", "Fabbriche Fondi, Vita e Danni"),
)

MONTHS_IT = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}  # fmt: skip

RE_PREFIX = re.compile(r"^\s*(non conforme|conforme|parziale)\s*:\s*", re.IGNORECASE)
RE_DEBT = re.compile(r"#\s?(\d{4,})")
RE_DUE = re.compile(r"rientro\s+entro\s+(?:il\s+)?(\d{1,2})/(\d{1,2})/(\d{2,4})", re.IGNORECASE)
RE_GOLIVE_MONTH = re.compile(
    r"produzione\s+(?:a|al|entro)?\s*(" + "|".join(MONTHS_IT) + r")\s+(\d{2,4})", re.IGNORECASE
)
RE_GOLIVE_DAY = re.compile(r"in\s+produzione\s+al\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", re.IGNORECASE)
RE_VERIFY = re.compile(r"verifica\s+(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", re.IGNORECASE)
# Note che dichiarano di fatto la non applicabilità, pur con esito "Conforme" (IMP-09).
RE_NA_LIKE = re.compile(
    r"\bnon\s+(?:si\s+applica|serve|c['’]è\s+nulla|è\s+stat[oa]\s+(?:esportat|richiest|previst|indicat)"
    r"|è\s+quest[oi]?\s+progetto|è\s+queto\s+progetto|verr[àa]\s+implem|è\s+in\s*scope)"
    r"|non\s+i\s*n\s*scope|non\s+in\s+scope",
    re.IGNORECASE,
)
RE_UNINFORMATIVE = re.compile(r"^\s*da\s+verificare\s*$", re.IGNORECASE)


# ── Strutture dati ─────────────────────────────────────────────────────────


@dataclass
class ParsedAnomaly:
    sheet: str
    rule: str
    severity: str
    message: str
    cell: str = ""
    proposed_fix: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        raw = f"{self.sheet}|{self.rule}|{self.cell}|{self.message}"
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass
class ParsedAssessment:
    control_code: str
    outcome: str
    note: str  # già ripulita dal prefisso ripetuto (IMP-11)
    raw_note: str
    due_date: dt.date | None = None
    debt_external_id: str = ""


@dataclass
class ParsedSession:
    legacy_column: int
    status: str  # ESEGUITA | PIANIFICATA
    date: dt.date
    architect: str | None
    pm: str | None
    office: str | None
    assessments: list[ParsedAssessment]
    note_cell: str = ""

    @property
    def outcomes(self) -> tuple[str, ...]:
        return tuple(a.outcome for a in self.assessments)


@dataclass(frozen=True)
class TemplateControl:
    code: str
    title: str
    scope: str
    priority: str
    offset: int  # 0-based rispetto alla prima riga controllo dello sheet


@dataclass
class ParsedSheet:
    name: str
    index: int
    number: int
    project_name: str
    content_hash: str
    header_pm: str | None
    header_office: str | None
    sessions: list[ParsedSession] = field(default_factory=list)
    discarded: int = 0
    golive_suggestion: dt.date | None = None
    distinta_sd_id: int | None = None
    distinta_sd_name: str = ""
    subproject_name: str = ""
    control_codes: list[str] = field(default_factory=list)
    is_v2_layout: bool = False


@dataclass
class ParsedRegistryEntry:
    label: str  # voce originale (Dati!C)
    name: str
    kind: str  # INTERNO | FORNITORE
    supplier: str | None
    row: int


@dataclass
class ParsedWorkbook:
    sheets: list[ParsedSheet]
    registry: list[ParsedRegistryEntry]
    anomalies: list[ParsedAnomaly]
    content_hash: str


# ── Normalizzazioni ────────────────────────────────────────────────────────


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value).replace("\xa0", " ")).strip()
    return text or None


def title_case_name(value: str) -> str:
    """Title Case prudente: normalizza solo parole tutte maiuscole o tutte minuscole."""
    words = []
    for word in value.split(" "):
        words.append(word[:1].upper() + word[1:].lower() if word.isupper() or word.islower() else word)
    return " ".join(words)


def normalize_person(raw: Any) -> str | None:
    text = clean_text(raw)
    if text is None:
        return None
    text = title_case_name(text)
    return ARCHITECT_ALIASES.get(text.casefold(), text)


def project_name_from_sheet(title: str) -> str:
    """'10.PAF(Piano Accumulo Familiare' -> 'PAF (Piano Accumulo Familiare)'.

    Excel tronca i titoli a 31 caratteri: si ricompone la parentesi lasciata aperta.
    """
    name = re.sub(r"^\s*\d+\s*\.\s*", "", title).strip()
    name = re.sub(r"(?<=\w)\(", " (", name)
    if name.count("(") > name.count(")"):
        name += ")"
    return name


def sheet_number(title: str) -> int:
    match = re.match(r"\s*(\d+)", title)
    return int(match.group(1)) if match else 10_000


def to_date(value: Any) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = clean_text(value)
    if text:
        # Supporta anche annotazioni dopo la data, es. "01/12/2026 [PRODUZIONE]"
        head = re.sub(r"\s*\[.*$", "", text).strip()
        for candidate in (text, head):
            for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y"):
                try:
                    return dt.datetime.strptime(candidate, fmt).date()  # noqa: DTZ007
                except ValueError:
                    continue
    return None


def parse_distinta_header(raw: Any) -> tuple[int | None, str]:
    """'1308 Adeguamento BCBS239: RISK' -> (1308, 'Adeguamento BCBS239: RISK')."""
    text = clean_text(raw)
    if not text:
        return None, ""
    match = re.match(r"^(\d+)\s+(.+)$", text)
    if match:
        return int(match.group(1)), match.group(2).strip()
    return None, text


def _year(value: str | None, default: int) -> int:
    if not value:
        return default
    year = int(value)
    return 2000 + year if year < 100 else year


def _safe_date(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _end_of_month(year: int, month: int) -> dt.date:
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    return nxt - dt.timedelta(days=1)


def _infer_future(day: int, month: int, explicit_year: str | None, ref: dt.date) -> dt.date | None:
    """Data 'dd/mm' senza anno: stesso anno della sessione, o il successivo se già passata."""
    if explicit_year:
        return _safe_date(_year(explicit_year, ref.year), month, day)
    candidate = _safe_date(ref.year, month, day)
    if candidate and candidate < ref - dt.timedelta(days=1):
        candidate = _safe_date(ref.year + 1, month, day)
    return candidate


def normalize_registry_label(raw: Any) -> str | None:
    return clean_text(raw)


def is_registry_noise(label: str) -> bool:
    low = label.casefold()
    return low in REGISTRY_NOISE or low.startswith(REGISTRY_NOISE_PREFIXES)


# ── Parsing ────────────────────────────────────────────────────────────────


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sheet_hash(ws, max_row: int = LAST_CONTROL_ROW) -> str:
    rows = []
    for row in ws.iter_rows(min_row=1, max_row=max_row, values_only=True):
        rows.append([v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v for v in row])
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, default=str).encode()).hexdigest()


def _is_note_header(value: Any) -> bool:
    text = (clean_text(value) or "").casefold()
    return bool(text) and ("note" in text or text.startswith("esito &"))


class _Anomalies:
    """Raccoglitore con aggregazione per (sheet, regola, chiave)."""

    def __init__(self) -> None:
        self.items: list[ParsedAnomaly] = []
        self._agg: dict[tuple[str, str, str], ParsedAnomaly] = {}

    def add(self, *args: Any, **kwargs: Any) -> None:
        self.items.append(ParsedAnomaly(*args, **kwargs))

    def aggregate(
        self, sheet: str, rule: str, key: str, severity: str, message: str, cell: str, **kwargs: Any
    ) -> None:
        """Una sola anomalia per (sheet, regola, chiave); le celle si accumulano."""
        existing = self._agg.get((sheet, rule, key))
        if existing is None:
            anomaly = ParsedAnomaly(sheet, rule, severity, message, cell=cell, **kwargs)
            self._agg[(sheet, rule, key)] = anomaly
            self.items.append(anomaly)
        else:
            cells = existing.cell.split(", ")
            if cell not in cells:
                existing.cell = ", ".join([*cells, cell])


def _read_template_controls(wb, anomalies: _Anomalies) -> tuple[list[TemplateControl], bool]:
    """Legge i controlli dal foglio 'Controlli Template'.

    - Layout v2 (nuovo): A5 == 'Codice controllo', righe 6..N con A=codice, B=testo, C=scopo, D=priorità.
    - Layout v1 (legacy): righe 6..20 verificate rispetto a SEED_2026_1 (A=testo, B=scopo, C=priorità).
    """
    legacy = [
        TemplateControl(
            code=item.code,
            title=item.title,
            scope=item.scope,
            priority=item.priority,
            offset=item.sheet_row - FIRST_CONTROL_ROW,
        )
        for item in SEED_2026_1
    ]
    if "Controlli Template" not in wb.sheetnames:
        anomalies.add("Controlli Template", "IMP-17", "WARNING", "Sheet 'Controlli Template' assente.")
        return legacy, False

    ws = wb["Controlli Template"]
    a5 = (clean_text(ws.cell(5, 1).value) or "").casefold()
    if a5.startswith("codice controllo"):
        controls: list[TemplateControl] = []
        row = 6
        while row <= ws.max_row:
            code = clean_text(ws.cell(row, 1).value)
            title = clean_text(ws.cell(row, 2).value)
            if not code and not title:
                break
            scope = SCOPE_LABEL_TO_CODE.get((clean_text(ws.cell(row, 3).value) or "").casefold(), "")
            priority = (clean_text(ws.cell(row, 4).value) or "").replace(" ", "_").upper()
            if code:
                controls.append(
                    TemplateControl(
                        code=code.upper(),
                        title=title or code,
                        scope=scope,
                        priority=priority,
                        offset=len(controls),
                    )
                )
            row += 1
        if controls:
            return controls, True

    # Layout v1 legacy: verifica esatta contro SEED_2026_1
    for item in SEED_2026_1:
        row = item.sheet_row
        scope = SCOPE_LABEL_TO_CODE.get((clean_text(ws.cell(row, 2).value) or "").casefold())
        priority = (clean_text(ws.cell(row, 3).value) or "").replace(" ", "_").upper()
        if scope != item.scope or priority != item.priority:
            anomalies.add(
                "Controlli Template",
                "IMP-17",
                "ERROR",
                f"Riga {row}: scopo/priorità del template diversi dal catalogo {item.code}.",
                cell=f"B{row}:C{row}",
            )
    return legacy, False


def _parse_registry(wb, anomalies: _Anomalies) -> list[ParsedRegistryEntry]:
    """Anagrafica Uffici Change da `Dati!C` (IMP-15)."""
    entries: dict[tuple[str, str], ParsedRegistryEntry] = {}
    if "Dati" not in wb.sheetnames:
        return []
    ws = wb["Dati"]
    noise: list[str] = []
    cleaned: list[str] = []
    duplicates: list[str] = []
    for row in range(1, ws.max_row + 1):
        raw = ws.cell(row, 3).value
        if raw is None:
            continue
        label = normalize_registry_label(raw)
        if not label:
            continue
        if label != str(raw):
            cleaned.append(f"C{row}")
        if is_registry_noise(label):
            noise.append(f"C{row} «{label}»")
            continue
        match = re.match(r"^Fornitore\b\s*-?\s*(.+)$", label, re.IGNORECASE)
        if match:
            rest = match.group(1).strip()
            supplier = rest.split(" - ", 1)[0].strip()
            entry = ParsedRegistryEntry(str(raw), rest, "FORNITORE", supplier, row)
        else:
            entry = ParsedRegistryEntry(str(raw), label, "INTERNO", None, row)
        key = (entry.name.casefold(), entry.kind)
        if key in entries:
            duplicates.append(f"C{row} «{entry.name}»")
            continue
        entries[key] = entry
    if noise:
        anomalies.add(
            "Dati", "IMP-15", "INFO",
            f"{len(noise)} voci di rumore escluse dall'anagrafica: " + "; ".join(noise),
            cell=", ".join(n.split(" ")[0] for n in noise),
        )  # fmt: skip
    if cleaned:
        anomalies.add(
            "Dati", "IMP-15", "INFO",
            f"{len(cleaned)} voci normalizzate (spazi/tabulazioni multipli o finali).",
            cell=", ".join(cleaned),
        )  # fmt: skip
    if duplicates:
        anomalies.add(
            "Dati", "IMP-15", "INFO",
            "Voci duplicate dopo la normalizzazione, unite: " + "; ".join(duplicates),
            cell=", ".join(d.split(" ")[0] for d in duplicates),
        )  # fmt: skip
    names = {e.name.casefold(): e for e in entries.values() if e.kind == "INTERNO"}
    for keep, other in NEAR_DUPLICATES:
        if keep.casefold() in names and other.casefold() in names:
            anomalies.add(
                "Dati", "IMP-15", "WARNING",
                f"Quasi-duplicati in anagrafica: «{keep}» / «{other}».",
                cell=f"C{names[keep.casefold()].row}, C{names[other.casefold()].row}",
                proposed_fix=f"Unire «{keep}» in «{other}» (da concordare con IT EA, IL-002).",
            )  # fmt: skip
    return list(entries.values())


def _classify_note(
    sheet: str,
    cell: str,
    code: str,
    outcome: str,
    raw_note: str | None,
    session_date: dt.date,
    anomalies: _Anomalies,
) -> ParsedAssessment:
    note = (raw_note or "").strip()
    cleaned = note
    due: dt.date | None = None
    debt = ""
    if note:
        prefix = RE_PREFIX.match(note)
        if prefix:
            label = prefix.group(1).casefold()
            stated = PREFIX_OUTCOME[label]
            if label == "parziale":
                anomalies.aggregate(
                    sheet, "IMP-10", "parziale", "INFO",
                    "Note con prefisso «Parziale:»: già mappate su «Da revisionare», nessuna azione.",
                    cell,
                )  # fmt: skip
            else:
                cleaned = note[prefix.end() :].strip()
                anomalies.aggregate(
                    sheet, "IMP-11", "prefisso", "INFO",
                    "Prefisso dell'esito ripetuto nella nota («Conforme:» / «Non conforme:») rimosso.",
                    cell,
                )  # fmt: skip
            if stated != outcome and label != "parziale":
                severity = "INFO" if outcome == "DA_REVISIONARE" and stated == "NON_CONFORME" else "WARNING"
                anomalies.add(
                    sheet, "IMP-09", severity,
                    f"Esito «{OUTCOME_LABEL[outcome]}» ma la nota dichiara «{prefix.group(1)}».",
                    cell=cell,
                    proposed_fix=f"Valutare esito {stated} (l'esito originale è conservato).",
                    context={"control": code, "outcome": outcome, "stated": stated},
                )  # fmt: skip
        if outcome == "CONFORME" and RE_NA_LIKE.search(cleaned):
            anomalies.add(
                sheet, "IMP-09", "WARNING",
                f"Esito «Conforme» ma la nota indica che il controllo non si applica: «{cleaned[:120]}».",
                cell=cell,
                proposed_fix="Valutare esito «Non applicabile» con nota motivata (l'esito originale è conservato).",
                context={"control": code, "outcome": outcome, "stated": "NON_APPLICABILE"},
            )  # fmt: skip
        if outcome == "NON_CONFORME" and RE_UNINFORMATIVE.match(cleaned):
            anomalies.add(
                sheet, "IMP-13", "INFO",
                "Esito «Non conforme» con nota non informativa («da verificare»).",
                cell=cell,
                context={"control": code},
            )  # fmt: skip
        # IMP-12: riferimenti strutturabili
        debt_match = RE_DEBT.search(note)
        if debt_match:
            debt = f"#{debt_match.group(1)}"
            anomalies.aggregate(
                sheet, "IMP-12", f"debt:{debt}", "INFO",
                f"Debito tecnico {debt} citato in nota: creato come TechnicalDebt.",
                cell,
                proposed_fix=f"TechnicalDebt.external_id={debt} (control {code})",
                context={"control": code, "external_id": debt},
            )  # fmt: skip
        due_match = RE_DUE.search(note)
        if due_match:
            due = _safe_date(
                _year(due_match.group(3), session_date.year),
                int(due_match.group(2)),
                int(due_match.group(1)),
            )
            if due:
                anomalies.aggregate(
                    sheet, "IMP-12", f"due:{due}:{code}", "INFO",
                    f"Data di rientro citata in nota: {due.isoformat()}.",
                    cell,
                    proposed_fix=f"ControlAssessment.due_date={due.isoformat()} ({code})",
                    context={"control": code, "due_date": due.isoformat()},
                )  # fmt: skip
        verify = RE_VERIFY.search(note)
        if verify:
            # la data di verifica citata è di norma nell'anno della sessione (anche se già passata)
            when = _safe_date(
                _year(verify.group(3), session_date.year), int(verify.group(2)), int(verify.group(1))
            )
            if when:
                anomalies.aggregate(
                    sheet, "IMP-12", f"verify:{when}", "INFO",
                    f"Data di verifica citata in nota: {when.isoformat()}.",
                    cell,
                    proposed_fix=f"Pianificare una verifica il {when.isoformat()}.",
                    context={"verification_date": when.isoformat()},
                )  # fmt: skip
    return ParsedAssessment(code, outcome, cleaned, note, due_date=due, debt_external_id=debt)


def _golive_from_notes(sheet: ParsedSheet, anomalies: _Anomalies) -> None:
    """Go-live suggerito dalle note ("Produzione a Gennaio 27", "in produzione al 31/12")."""
    candidates: dict[dt.date, list[str]] = defaultdict(list)
    for session in sheet.sessions:
        for assessment in session.assessments:
            note = assessment.raw_note
            month_match = RE_GOLIVE_MONTH.search(note)
            if month_match:
                year = _year(month_match.group(2), session.date.year)
                month = MONTHS_IT[month_match.group(1).casefold()]
                candidates[_end_of_month(year, month)].append(session.note_cell)
            day_match = RE_GOLIVE_DAY.search(note)
            if day_match:
                when = _infer_future(
                    int(day_match.group(1)), int(day_match.group(2)), day_match.group(3), session.date
                )
                if when:
                    candidates[when].append(session.note_cell)
    if not candidates:
        return
    latest = max(candidates)
    sheet.golive_suggestion = latest
    anomalies.add(
        sheet.name, "IMP-12", "INFO",
        "Go-live suggerito dalle note: " + ", ".join(d.isoformat() for d in sorted(candidates)),
        cell=", ".join(sorted({c for cells in candidates.values() for c in cells})),
        proposed_fix=f"Project.golive_planned_date={latest.isoformat()}",
        context={"golive": latest.isoformat()},
    )  # fmt: skip


def _parse_sheet(
    ws,
    index: int,
    as_of: dt.date,
    anomalies: _Anomalies,
    template_controls: list[TemplateControl],
    template_texts: dict[int, str | None],
) -> ParsedSheet:
    name = ws.title
    is_v2 = (clean_text(ws.cell(1, 1).value) or "").casefold().startswith("progetto distinta")
    header_row = 3 if is_v2 else 1
    date_row = 4 if is_v2 else 2
    arch_row = 5 if is_v2 else 3
    pm_row = 6 if is_v2 else 4
    office_row = 7 if is_v2 else 5
    first_ctl_row = 8 if is_v2 else FIRST_CONTROL_ROW
    last_ctl_row = first_ctl_row + len(template_controls) - 1

    distinta_sd_id: int | None = None
    distinta_sd_name = ""
    subproject_name = ""
    if is_v2:
        distinta_sd_id, distinta_sd_name = parse_distinta_header(ws.cell(1, 2).value)
        subproject_name = clean_text(ws.cell(2, 2).value) or ""
        if distinta_sd_name and subproject_name:
            project_name = f"{distinta_sd_name} — {subproject_name}"
        elif distinta_sd_name:
            project_name = distinta_sd_name
        else:
            project_name = project_name_from_sheet(name)
    else:
        project_name = project_name_from_sheet(name)

    sheet = ParsedSheet(
        name=name,
        index=index,
        number=sheet_number(name),
        project_name=project_name,
        content_hash=_sheet_hash(ws, max_row=last_ctl_row),
        header_pm=normalize_person(ws.cell(pm_row, 2).value),
        header_office=clean_text(ws.cell(office_row, 2).value),
        distinta_sd_id=distinta_sd_id,
        distinta_sd_name=distinta_sd_name,
        subproject_name=subproject_name,
        control_codes=[c.code for c in template_controls],
        is_v2_layout=is_v2,
    )
    # IMP-17: verifica scopo/priorità e testo rispetto al template.
    for item in template_controls:
        row = first_ctl_row + item.offset
        scope = SCOPE_LABEL_TO_CODE.get((clean_text(ws.cell(row, 2).value) or "").casefold())
        priority = (clean_text(ws.cell(row, 3).value) or "").replace(" ", "_").upper()
        if scope != item.scope or priority != item.priority:
            anomalies.add(
                name, "IMP-17", "WARNING" if is_v2 else "ERROR",
                f"Riga {row}: scopo/priorità diversi dal catalogo ({item.code}).",
                cell=f"B{row}:C{row}",
            )  # fmt: skip
        expected_text = template_texts.get(item.offset)
        if expected_text and clean_text(ws.cell(row, 1).value) != expected_text:
            anomalies.add(
                name, "IMP-17", "WARNING",
                f"Riga {row}: testo del controllo diverso dal template ({item.code}).",
                cell=f"A{row}",
                proposed_fix="Verificare che il controllo corrisponda al catalogo.",
            )  # fmt: skip

    empty_placeholder: list[str] = []
    empty_past: list[str] = []
    empty_other: list[str] = []
    max_col = ws.max_column
    col = FIRST_SESSION_COL
    while col <= max_col:
        header = (clean_text(ws.cell(header_row, col).value) or "").casefold()
        if header != "esito":
            col += 1
            continue
        if col + 1 > max_col or not _is_note_header(ws.cell(header_row, col + 1).value):
            # IMP-16: colonna Esito orfana (senza colonna Note).
            has_values = any(
                ws.cell(r, col).value is not None for r in range(first_ctl_row, last_ctl_row + 1)
            )
            anomalies.add(
                name, "IMP-16", "WARNING" if has_values else "INFO",
                "Colonna «Esito» orfana, senza colonna Note: ignorata"
                + (" (contiene valori!)." if has_values else "."),
                cell=f"{get_column_letter(col)}{header_row}",
            )  # fmt: skip
            col += 1
            continue

        note_col = col + 1
        letter = get_column_letter(note_col)
        session_cell = f"{letter}{date_row}"
        raw_outcomes: list[str | None] = []
        notes: list[str | None] = []
        for row in range(first_ctl_row, last_ctl_row + 1):
            value = clean_text(ws.cell(row, col).value)
            outcome = OUTCOME_BY_LABEL.get(value.casefold()) if value else None
            if value and outcome is None:
                anomalies.add(
                    name, "IMP-13", "ERROR",
                    f"Esito non riconosciuto «{value}» (cella {get_column_letter(col)}{row}).",
                    cell=f"{get_column_letter(col)}{row}",
                )  # fmt: skip
            raw_outcomes.append(outcome)
            raw_note = ws.cell(row, note_col).value
            notes.append(str(raw_note).strip() if raw_note not in (None, "") else None)

        date = to_date(ws.cell(date_row, note_col).value)
        architect = normalize_person(ws.cell(arch_row, note_col).value)
        pm_raw = clean_text(ws.cell(pm_row, note_col).value)
        pm = normalize_person(pm_raw)
        office = clean_text(ws.cell(office_row, note_col).value)
        n_outcomes = sum(o is not None for o in raw_outcomes)
        is_placeholder = (pm or "").casefold() == PLACEHOLDER_PM or (office or "").casefold() == PLACEHOLDER_OFFICE

        if n_outcomes == 0:
            sheet.discarded += 1
            if any(notes):
                anomalies.add(
                    name, "IMP-13", "WARNING",
                    "Nota senza esito in una sessione vuota: sessione scartata, note non importate.",
                    cell=session_cell,
                )  # fmt: skip
            if is_placeholder:
                empty_placeholder.append(session_cell)
            elif date is not None and date <= as_of:
                empty_past.append(session_cell)
            else:
                empty_other.append(session_cell)
            col += 2
            continue

        if date is None:
            anomalies.add(
                name, "IMP-04", "ERROR",
                "Sessione con esiti ma senza data valida: non importata.",
                cell=session_cell,
                proposed_fix="Indicare la data della sessione nell'Excel e reimportare.",
            )  # fmt: skip
            sheet.discarded += 1
            col += 2
            continue

        if is_placeholder:
            anomalies.add(
                name, "IMP-01", "WARNING",
                "Sessione con esiti ma con PM/ufficio del template (segnaposto): valori ignorati.",
                cell=session_cell,
            )  # fmt: skip
            if (pm or "").casefold() == PLACEHOLDER_PM:
                pm = None
            if (office or "").casefold() == PLACEHOLDER_OFFICE:
                office = None

        assessments: list[ParsedAssessment] = []
        for item, outcome, raw_note in zip(template_controls, raw_outcomes, notes, strict=True):
            row = first_ctl_row + item.offset
            cell = f"{letter}{row}"
            if outcome is None:
                if raw_note:
                    anomalies.add(
                        name, "IMP-13", "WARNING",
                        f"Nota senza esito per {item.code}: esito assunto «Da revisionare».",
                        cell=cell,
                        proposed_fix="Valorizzare l'esito nell'Excel.",
                    )  # fmt: skip
                else:
                    anomalies.add(
                        name, "IMP-13", "WARNING",
                        f"Esito mancante per {item.code} in sessione con esiti: assunto «Da revisionare».",
                        cell=cell,
                    )  # fmt: skip
                outcome = "DA_REVISIONARE"
            assessments.append(_classify_note(name, cell, item.code, outcome, raw_note, date, anomalies))

        status = "PIANIFICATA" if date > as_of else "ESEGUITA"
        sheet.sessions.append(
            ParsedSession(
                legacy_column=col,
                status=status,
                date=date,
                architect=architect,
                pm=pm,
                office=office,
                assessments=assessments,
                note_cell=session_cell,
            )
        )
        col += 2

    # Sessioni scartate (IMP-01 / IMP-02), aggregate per sheet.
    if empty_placeholder:
        anomalies.add(
            name, "IMP-01", "INFO",
            f"{len(empty_placeholder)} sessioni vuote con intestazione del template (segnaposto): scartate.",
            cell=", ".join(empty_placeholder),
        )  # fmt: skip
    if empty_past:
        anomalies.add(
            name, "IMP-02", "WARNING",
            f"{len(empty_past)} sessioni vuote con data passata: scartate. Verifica non registrata?",
            cell=", ".join(empty_past),
            proposed_fix="Registrare gli esiti nell'Excel se la verifica è stata eseguita.",
        )  # fmt: skip
    if empty_other:
        anomalies.add(
            name, "IMP-02", "INFO",
            f"{len(empty_other)} sessioni vuote senza data o con data futura: scartate.",
            cell=", ".join(empty_other),
        )  # fmt: skip

    _check_sessions(sheet, as_of, anomalies)
    _golive_from_notes(sheet, anomalies)
    return sheet


def _check_sessions(sheet: ParsedSheet, as_of: dt.date, anomalies: _Anomalies) -> None:
    name = sheet.name
    previous: ParsedSession | None = None
    for session in sheet.sessions:
        cell = session.note_cell
        # IMP-03 / Q3: esiti con data futura -> PIANIFICATA (bozza precompilata).
        if session.status == "PIANIFICATA":
            anomalies.add(
                name, "IMP-03", "WARNING",
                f"Sessione con esiti e data futura ({session.date:%d/%m/%Y}): importata come "
                "PIANIFICATA, esiti come bozza precompilata; non entra in IAA/ricicli.",
                cell=cell,
                context={"date": session.date.isoformat()},
            )  # fmt: skip
        if previous is not None:
            gap = (session.date - previous.date).days
            if gap < 0:
                anomalies.add(
                    name, "IMP-04", "WARNING",
                    f"Date non cronologiche: {session.date:%d/%m/%Y} dopo {previous.date:%d/%m/%Y}.",
                    cell=cell,
                )  # fmt: skip
            elif gap == 0:
                anomalies.add(
                    name, "IMP-04", "INFO",
                    f"Data duplicata ({session.date:%d/%m/%Y}) con la sessione precedente.",
                    cell=cell,
                )  # fmt: skip
            elif gap > 183:
                fixed = _safe_date(session.date.year - 1, session.date.month, session.date.day)
                anomalies.add(
                    name, "IMP-04", "WARNING",
                    f"Data {session.date:%d/%m/%Y} a {gap} giorni dalla sessione precedente: "
                    "probabile refuso dell'anno.",
                    cell=cell,
                    proposed_fix=f"Correggere la data in {fixed:%d/%m/%Y}" if fixed else "",
                    context={"date": session.date.isoformat(), "suggested": fixed.isoformat() if fixed else ""},
                )  # fmt: skip
            # IMP-05: sessione copia-incolla (stessi esiti della precedente).
            if session.outcomes == previous.outcomes:
                anomalies.add(
                    name, "IMP-05", "INFO",
                    "Sessione con esiti identici alla precedente (copia): flag «nessuna variazione».",
                    cell=cell,
                )  # fmt: skip
        # IMP-14: "Da revisionare" usato come "non ancora valutato" (Q4).
        dr = session.outcomes.count("DA_REVISIONARE")
        if dr >= len(session.outcomes) - 1 and len(session.outcomes) > 1:
            anomalies.add(
                name, "IMP-14", "INFO",
                f"{dr}/{len(session.outcomes)} controlli «Da revisionare»: probabile progetto non "
                "ancora valutato (IAA invariato; vedi KPI «completezza valutazione»).",
                cell=cell,
            )  # fmt: skip
        previous = session

    # IMP-06/07: coerenza intestazione di progetto <-> sessioni.
    if not sheet.sessions:
        return
    executed = [s for s in sheet.sessions if s.status == "ESEGUITA"] or sheet.sessions
    last = max(executed, key=lambda s: (s.date, s.legacy_column))
    if sheet.header_office and last.office and sheet.header_office.casefold() != last.office.casefold():
        anomalies.add(
            name, "IMP-06", "WARNING",
            f"Ufficio di progetto «{sheet.header_office}» ≠ ufficio dell'ultima sessione «{last.office}».",
            cell="B5",
            proposed_fix=f"Vale l'ufficio dell'ultima sessione eseguita: «{last.office}».",
        )  # fmt: skip
    if sheet.header_pm and last.pm and sheet.header_pm.casefold() != last.pm.casefold():
        anomalies.add(
            name, "IMP-07", "WARNING",
            f"PM di progetto «{sheet.header_pm}» ≠ PM dell'ultima sessione «{last.pm}».",
            cell="B4",
            proposed_fix=f"Vale il PM dell'ultima sessione eseguita: «{last.pm}».",
        )  # fmt: skip
    if not (last.pm or sheet.header_pm):
        anomalies.add(
            name, "IMP-07", "WARNING",
            "PM mancante in tutte le sessioni e nell'intestazione.",
            cell="B4",
            proposed_fix="Completare il PM in anagrafica progetto.",
        )  # fmt: skip


def _name_anomalies(ws, raw_cells: dict[str, str], sheet: str, anomalies: _Anomalies) -> None:
    """IMP-07/08: normalizzazione maiuscole dei PM e abbreviazioni degli architetti."""
    for cell, raw in raw_cells.items():
        text = clean_text(raw)
        if not text:
            continue
        normalized = normalize_person(text)
        if text.casefold() in ARCHITECT_ALIASES:
            anomalies.aggregate(
                sheet, "IMP-08", text.casefold(), "WARNING",
                f"Architetto abbreviato «{text}»: mappato su «{normalized}».",
                cell,
                proposed_fix=f"Utente «{normalized}» (Q1).",
            )  # fmt: skip
        elif normalized != text:
            anomalies.aggregate(
                sheet, "IMP-07", f"case:{text}", "INFO",
                f"Nome «{text}» normalizzato in Title Case: «{normalized}».",
                cell,
            )  # fmt: skip


def parse_workbook(path: str | Path, as_of: dt.date) -> ParsedWorkbook:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # le convalide dati x14 non sono supportate da openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
    anomalies = _Anomalies()
    template_controls, is_v2_template = _read_template_controls(wb, anomalies)
    registry = _parse_registry(wb, anomalies)

    template_texts: dict[int, str | None] = {}
    if "Controlli Template" in wb.sheetnames:
        template = wb["Controlli Template"]
        title_col = 2 if is_v2_template else 1
        template_texts = {
            item.offset: clean_text(template.cell(FIRST_CONTROL_ROW + item.offset, title_col).value)
            for item in template_controls
        }

    sheets: list[ParsedSheet] = []
    for index, ws in enumerate(wb.worksheets):
        if ws.title in SKIP_SHEETS:
            continue
        parsed = _parse_sheet(ws, index, as_of, anomalies, template_controls, template_texts)
        arch_r = 5 if parsed.is_v2_layout else 3
        pm_r = 6 if parsed.is_v2_layout else 4
        raw_cells = {f"B{pm_r}": ws.cell(pm_r, 2).value}
        for session in parsed.sessions:
            letter = re.sub(r"\d+$", "", session.note_cell)
            raw_cells[f"{letter}{arch_r}"] = ws.cell(arch_r, session.legacy_column + 1).value
            raw_cells[f"{letter}{pm_r}"] = ws.cell(pm_r, session.legacy_column + 1).value
        _name_anomalies(ws, raw_cells, parsed.name, anomalies)
        sheets.append(parsed)
    sheets.sort(key=lambda s: (s.number, s.index))
    return ParsedWorkbook(
        sheets=sheets,
        registry=registry,
        anomalies=anomalies.items,
        content_hash=file_sha256(path),
    )
