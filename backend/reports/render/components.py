"""Formattazione (it-IT) e mattoni di layout: paragrafi sicuri, tabelle con intestazione ripetuta, tile KPI, avvertenze.

Nessun accesso a database o API: tutto arriva dal payload dello snapshot.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.platypus import Flowable, KeepTogether, Paragraph, Spacer, Table, TableStyle

from reports.render import styles as st

ND = "n.d."
try:
    LOCAL_TZ = ZoneInfo("Europe/Rome")
except Exception:  # pragma: no cover - tzdata assente
    LOCAL_TZ = dt.UTC

# ── Etichette in italiano ──────────────────────────────────────────────────

PRIORITY = {"BLOCCANTE": "Bloccante", "NON_BLOCCANTE": "Non bloccante"}
SCOPE = {"ADERENZA": "Aderenza", "DOCUMENTALE": "Documentale", "PRESIDIO": "Presidio", "RESILIENZA": "Resilienza"}
PROJECT_STATUS = {
    "BOZZA": "Bozza", "ATTIVO": "Attivo", "SOSPESO": "Sospeso", "IN_CHIUSURA": "In chiusura", "CHIUSO": "Chiuso",
}
SESSION_STATUS = {"PIANIFICATA": "Pianificata (BOZZA)", "ESEGUITA": "Eseguita", "ANNULLATA": "Annullata"}
NEXT_STATE = {"OK": "Pianificata", "SCADUTA": "Scaduta", "MANCANTE": "Mancante", "NON_RICHIESTA": "Non richiesta"}
BOARD_STATUS = {"IN_ATTESA": "In attesa", "APPROVATA_DEROGA": "Deroga approvata", "RESPINTA": "Respinta"}
EVIDENCE_KIND = {"VERBALE": "Verbale", "MINUTA": "Minuta", "MAIL": "Mail", "LINK": "Link", "FILE": "File"}
CLOSURE_OUTCOME = {
    "CERTIFICATO": "Certificato", "CHIUSO_CON_DEBITI": "Chiuso con debiti", "CHIUSO_CON_DEROGA": "Chiuso con deroga Board",
}
CLOSURE_STATUS = {"RICHIESTA": "Richiesta", "APPROVATA": "Approvata", "RESPINTA": "Respinta"}
LIFECYCLE_PHASE = {
    "INTAKE": "Intake",
    "ANALISI": "Analisi",
    "SOLUTION_DESIGN": "Solution Design",
    "REALIZZAZIONE": "Realizzazione",
    "TEST": "Test",
    "GO_LIVE": "Go-live",
    "CHIUSURA": "Chiusura",
}
TRIAGE_STATUS = {
    "DA_VALUTARE": "Da valutare",
    "ACCETTATA": "Accettata",
    "RIFIUTATA": "Rifiutata",
    "IN_ATTESA": "In attesa",
}
GATE_CODE = {
    "G1_INTAKE": "G1 · Triage & Assegnazione",
    "G2_ANALISI": "G2 · Scope & Stima",
    "G3_DESIGN": "G3 · Design Approvato",
    "G4_BUILD": "G4 · Build & Controlli",
    "G5_TEST": "G5 · Readiness Go-Live",
    "G6_CHIUSURA": "G6 · Chiusura R5",
}
GATE_STATUS = {
    "NON_AVVIATO": "Non avviato",
    "IN_VALUTAZIONE": "In valutazione",
    "APPROVATO": "Approvato",
    "APPROVATO_CON_RISERVA": "Approvato con riserva",
    "RESPINTO": "Respinto",
}
GATE_OUTCOME = {
    "PASSATO": "Passato",
    "PASSATO_CON_RISERVA": "Passato con riserva",
    "FORZATO_LEAD": "Forzato da Lead",
    "NA": "N/A",
}
STAKEHOLDER_ROLE = {
    "SPONSOR": "Sponsor",
    "PM": "Project Manager",
    "EA": "Enterprise Architect",
    "TA": "Technical Architect",
    "SECURITY": "Security",
    "BUSINESS": "Business",
    "FORNITORE": "Fornitore",
    "ALTRO": "Altro",
}
CRITICALITY = {"ALTA": "Alta", "MEDIA": "Media", "BASSA": "Bassa"}
DESIGN_STATUS = {"BOZZA": "Bozza", "IN_REVIEW": "In review", "APPROVATO": "Approvato", "SUPERATO": "Superato"}
ADR_STATUS = {"PROPOSTA": "Proposta", "ACCETTATA": "Accettata", "SUPERATA": "Superata", "RESPINTA": "Respinta"}
INTEGRATION_STATUS = {
    "IDENTIFICATA": "Identificata",
    "IN_DESIGN": "In design",
    "CONFERMATA": "Confermata",
    "DEPRECATA": "Deprecata",
}
DEROGATION_STATUS = {
    "RICHIESTA": "Richiesta",
    "APPROVATA": "Approvata",
    "RESPINTA": "Respinta",
    "SCADUTA": "Scaduta",
    "RIENTRATA": "Rientrata",
}
RAID_KIND = {"RISK": "Rischio", "ACTION": "Azione", "ISSUE": "Issue", "DEPENDENCY": "Dipendenza"}
RAID_STATUS = {"APERTO": "Aperto", "IN_CORSO": "In corso", "MITIGATO": "Mitigato", "CHIUSO": "Chiuso"}
SEVERITY = {"CRITICA": "Critica", "ALTA": "Alta", "MEDIA": "Media", "BASSA": "Bassa"}
DEBT_ORIGIN = {"CONTROL": "Controllo", "ADR": "ADR", "DEROGATION": "Deroga", "MANUAL": "Manuale"}


def ts(commands: Sequence[tuple]) -> TableStyle:
    """TableStyle con Inter come font predefinito (anche per le celle vuote: nessun riferimento a Helvetica)."""
    return TableStyle([("FONTNAME", (0, 0), (-1, -1), st.FONT), *commands])


def label(mapping: dict[str, str], key: Any) -> str:
    return ND if key in (None, "") else mapping.get(key, str(key))


# ── Formattazione ──────────────────────────────────────────────────────────


def esc(value: Any) -> str:
    return escape("" if value is None else str(value))


def fmt_dec(value: Any, default: str = ND) -> str:
    """'86.2' -> '86,2' (virgola decimale italiana)."""
    return default if value in (None, "") else str(value).replace(".", ",")


def fmt_pct(value: Any, default: str = ND) -> str:
    return default if value in (None, "") else f"{fmt_dec(value)}%"


def fmt_pp(value: Any) -> str:
    if value in (None, ""):
        return ND
    text = fmt_dec(value)
    return text if text.startswith("-") else f"+{text}"


def fmt_date(value: Any, default: str = ND) -> str:
    if not value:
        return default
    d = value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value)[:10])
    return d.strftime("%d/%m/%Y")


def fmt_datetime(value: Any, default: str = ND) -> str:
    if not value:
        return default
    moment = dt.datetime.fromisoformat(str(value))
    if moment.tzinfo:
        moment = moment.astimezone(LOCAL_TZ)
    return moment.strftime("%d/%m/%Y %H:%M")


def text_or_nd(value: Any) -> str:
    return ND if value in (None, "") else str(value)


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# ── Paragrafi ──────────────────────────────────────────────────────────────


def P(text: Any, style: Any, *, raw: bool = False) -> Paragraph:
    """Paragrafo con escape XML (i dati non devono mai rompere il markup) e a capo sui '\\n'."""
    body = str(text) if raw else esc(text).replace("\n", "<br/>")
    return Paragraph(body or "&nbsp;", style)


class Heading(Paragraph):
    """Titolo con voce di indice e segnalibro (outline PDF); `toc=False` lo esclude dall'indice."""

    def __init__(self, text: str, style: Any, *, level: int = 0, toc: bool = True, outline: bool = True) -> None:
        super().__init__(esc(text), style)
        self.toc_text, self.toc_level, self.in_toc, self.in_outline = text, level, toc, outline


def outcome_markup(outcome: str, *, long: bool = False) -> str:
    symbol, name, code, _fill, ink = st.OUTCOMES[outcome]
    return f'<font color="{st.hexs(ink)}">{symbol} {esc(name if long else code)}</font>'


def readiness_markup(state: str | None) -> str:
    if state not in st.READINESS:
        return ND
    symbol, name, _fill, ink = st.READINESS[state]
    return f'<font color="{st.hexs(ink)}"><b>{symbol} {name}</b></font>'


# ── Tabelle ────────────────────────────────────────────────────────────────

Cell = Any  # str | Flowable | (contenuto, colore di sfondo)


def scaled(weights: Sequence[float], total: float = st.USABLE_W) -> list[float]:
    s = float(sum(weights))
    return [total * w / s for w in weights]


def data_table(
    styles: dict[str, Any],
    header: Sequence[str],
    rows: Sequence[Sequence[Cell]],
    weights: Sequence[float],
    *,
    aligns: Sequence[str] | None = None,
    total: float = st.USABLE_W,
    zebra: bool = True,
    extra: Sequence[tuple] = (),
    repeat: int = 1,
    bold_first: bool = False,
) -> Table:
    """Tabella con intestazione ripetuta a ogni pagina; le stringhe vanno a capo e non vengono mai troncate.

    `aligns` per colonna: 'l', 'r', 'c'. Una cella può essere `(contenuto, colore_sfondo)`.
    """
    aligns = list(aligns or ["l"] * len(header))
    body_style = {"l": styles["cell"], "r": styles["cell_r"], "c": styles["cell_c"]}
    head_style = {"l": styles["head"], "r": styles["head_r"], "c": styles["head_c"]}
    data: list[list[Any]] = [[P(h, head_style[a]) for h, a in zip(header, aligns, strict=True)]]
    fills: list[tuple[int, int, colors.Color]] = []
    for r, row in enumerate(rows, start=1):
        out = []
        for c, cell in enumerate(row):
            fill = None
            if isinstance(cell, tuple):
                cell, fill = cell
                fills.append((c, r, fill))
            if isinstance(cell, str):
                style = styles["cell_b"] if (bold_first and c == 0) else body_style[aligns[c]]
                cell = P(cell, style)
            out.append(cell)
        data.append(out)
    table = Table(data, colWidths=scaled(weights, total), repeatRows=repeat, splitByRow=1)
    commands: list[tuple] = [
        ("BACKGROUND", (0, 0), (-1, repeat - 1), st.NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, repeat), (-1, -1), 0.4, st.GRID),
        ("BOX", (0, 0), (-1, -1), 0.5, st.GRID),
    ]
    if zebra:
        commands += [("ROWBACKGROUNDS", (0, repeat), (-1, -1), [st.WHITE, st.ZEBRA])]
    commands += [("BACKGROUND", (c, r), (c, r), fill) for c, r, fill in fills]
    table.setStyle(ts(commands + list(extra)))
    return table


def empty_state(styles: dict[str, Any], text: str, width: float = st.USABLE_W) -> Table:
    """Riquadro per le sezioni senza dati: il vuoto è dichiarato, mai una pagina bianca."""
    box = Table([[P(text, styles["caption"])]], colWidths=[width])
    box.setStyle(
        ts(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, st.GRID),
                ("BACKGROUND", (0, 0), (-1, -1), st.ZEBRA),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return box


def banner(styles: dict[str, Any], text: str, *, title: str | None = None) -> Table:
    """Avvertenza ben visibile (barra laterale + sfondo caldo + testo), non affidata al solo colore."""
    inner = [P(f"<b>{esc(title)}</b>", styles["banner"], raw=True)] if title else []
    inner.append(P(text, styles["banner"]))
    box = Table([[inner]], colWidths=[st.USABLE_W])
    box.setStyle(
        ts(
            [
                ("BACKGROUND", (0, 0), (-1, -1), st.WARN_FILL),
                ("LINEBEFORE", (0, 0), (0, -1), 3, st.WARN_EDGE),
                ("BOX", (0, 0), (-1, -1), 0.5, st.WARN_EDGE),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return box


def historical_banner(styles: dict[str, Any], meta: dict[str, Any]) -> Flowable | None:
    """IL-045: avvertenza obbligatoria quando `as_of` precede la data di generazione."""
    if not meta.get("historical"):
        return None
    return banner(
        styles,
        f"Il report è riferito al {fmt_date(meta['as_of'])} ma è stato generato il {fmt_datetime(meta['generated_at'])}. "
        "La prossima verifica, le decisioni del Board e la checklist di chiusura riflettono lo stato disponibile al momento "
        "della generazione e non necessariamente quello storico alla data di riferimento. Gli esiti, i KPI, i debiti e le "
        "sessioni eseguite sono invece calcolati alla data di riferimento.",
        title="Report storico: stato di prossima verifica e Board alla generazione",
    )


def kpi_tiles(
    styles: dict[str, Any], tiles: Sequence[dict[str, Any]], cols: int = 4, *, total: float = st.USABLE_W, compact: bool = False
) -> Table:
    """Griglia di tile: etichetta, valore grande, nota. Il valore è sempre testo (anche n.d.)."""
    gap = 8.0
    width = (total - gap * (cols - 1)) / cols
    cells: list[list[Any]] = []
    row: list[Any] = []
    for i, tile in enumerate(tiles):
        inner = Table(
            [
                [P(tile["label"].upper(), styles["kpi_label"])],
                [P(tile["value"], styles["kpi_value_s" if compact else "kpi_value"], raw=tile.get("raw", False))],
                [P(tile.get("note", ""), styles["kpi_note"], raw=tile.get("note_raw", False))],
            ],
            colWidths=[width],
            rowHeights=[16, 23, 22] if compact else [18, 31, 26],
        )
        inner.setStyle(
            ts(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, st.GRID),
                    ("LINEABOVE", (0, 0), (-1, 0), 2.2, tile.get("accent", st.BLUE)),
                    ("BACKGROUND", (0, 0), (-1, -1), st.PANEL),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                    ("TOPPADDING", (0, 0), (-1, 0), 6),
                    ("BOTTOMPADDING", (0, -1), (-1, -1), 6),
                ]
            )
        )
        row.append(inner)
        if len(row) == cols or i == len(tiles) - 1:
            row += [""] * (cols - len(row))
            cells.append(row)
            row = []
    flat: list[list[Any]] = []
    for r in cells:
        line: list[Any] = []
        for j, c in enumerate(r):
            line.append(c)
            if j < cols - 1:
                line.append("")
        flat.append(line)
    widths = []
    for j in range(cols):
        widths.append(width)
        if j < cols - 1:
            widths.append(gap)
    grid = Table(flat, colWidths=widths)
    grid.setStyle(
        ts(
            [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]
            + [("BOTTOMPADDING", (0, i), (-1, i), 8) for i in range(len(flat))]
        )
    )
    return grid


def section(styles: dict[str, Any], title: str, *, level: int = 0, toc: bool = True) -> Heading:
    return Heading(title, styles["h1"] if level == 0 else styles["h2"], level=level, toc=toc)


def keep(*flowables: Flowable) -> KeepTogether:
    return KeepTogether(list(flowables))


def gap(h: float = 6) -> Spacer:
    return Spacer(1, h)


def legend_outcomes(styles: dict[str, Any], *, changed: bool = False) -> Paragraph:
    parts = [outcome_markup(o, long=True) for o in st.OUTCOMES]
    text = "  ·  ".join(parts)
    if changed:
        text += "  ·  Δ esito cambiato rispetto alla sessione precedente"
    return P(f"Legenda: {text}", styles["caption"], raw=True)
