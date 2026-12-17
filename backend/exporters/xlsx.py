"""Export Excel del singolo progetto e del portafoglio (Discovery §5.5-F, `exports.run`).

Solo lettura: gli indici (IAA) arrivano da `domain.kpi`, mai ricalcolati qui. Gli esiti non sono
affidati al solo colore (etichetta testuale + fondo), le date sono vere date Excel e ogni testo
inserito da un utente viene scritto come *stringa* (mai come formula: niente injection).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from assessments.models import (
    BoardDecision,
    ControlAssessment,
    Evidence,
    Outcome,
    TechnicalDebt,
    VerificationSession,
)
from domain import governance
from domain import kpi as kpi_domain
from domain import sessions as sd
from projects.models import Project

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATE_FORMAT = "DD/MM/YYYY"
HEADER_FILL = PatternFill("solid", fgColor="0B1F4D")
HEADER_FONT = Font(bold=True, color="FFFFFF")
THIN = Side(style="thin", color="D0D5DD")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

OUTCOME_LABEL = {
    Outcome.CONFORME: "✓ Conforme",
    Outcome.NON_CONFORME: "✕ Non conforme",
    Outcome.DA_REVISIONARE: "! Da revisionare",
    Outcome.NON_APPLICABILE: "– Non applicabile",
}
OUTCOME_FILL = {
    Outcome.CONFORME: "C6EFCE",
    Outcome.NON_CONFORME: "FFC7CE",
    Outcome.DA_REVISIONARE: "FFEB9C",
    Outcome.NON_APPLICABILE: "E7E6E6",
}
PRIORITY_LABEL = {"BLOCCANTE": "Bloccante", "NON_BLOCCANTE": "Non bloccante"}
SCOPE_LABEL = {
    "ADERENZA": "Aderenza architetturale", "DOCUMENTALE": "Documentale",
    "PRESIDIO": "Presidio", "RESILIENZA": "Resilienza",
}  # fmt: skip


def put(ws: Worksheet, row: int, col: int, value: Any) -> Any:
    """Scrive un valore; le stringhe restano stringhe anche se iniziano con `=`, `+`, `-`, `@`."""
    cell = ws.cell(row=row, column=col)
    if isinstance(value, Decimal):
        value = float(value)
    elif isinstance(value, dt.datetime):
        value = timezone.localtime(value).replace(tzinfo=None) if timezone.is_aware(value) else value
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    elif isinstance(value, dt.date):
        cell.number_format = DATE_FORMAT
        cell.alignment = Alignment(horizontal="left", vertical="top")
    return cell


def header(ws: Worksheet, row: int, labels: Sequence[str]) -> None:
    for col, label in enumerate(labels, start=1):
        cell = put(ws, row, col, label)
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BORDER
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def table(ws: Worksheet, labels: Sequence[str], rows: Iterable[Sequence[Any]], widths: Sequence[int]) -> int:
    """Intestazione + righe, filtro, riga bloccata e larghezze. Restituisce il numero di righe dati."""
    header(ws, 1, labels)
    count = 0
    for r, values in enumerate(rows, start=2):
        for c, value in enumerate(values, start=1):
            put(ws, r, c, value).border = BORDER
        count += 1
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(labels))}{max(count + 1, 2)}"
    return count


def outcome_cell(ws: Worksheet, row: int, col: int, outcome: str, *, changed: bool = False, note: str = "") -> None:
    cell = put(ws, row, col, OUTCOME_LABEL[outcome] + (" ●" if changed else ""))
    cell.fill = PatternFill("solid", fgColor=OUTCOME_FILL[outcome])
    cell.border = BORDER
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if note:
        cell.comment = Comment(note[:1000], "CTRL Solution")


def to_bytes(wb: Workbook) -> bytes:
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _name(user: Any) -> str:
    return (user.get_full_name() or user.username) if user else ""


def _iaa(session: VerificationSession | None) -> Decimal | None:
    return kpi_domain.pct(kpi_domain.session_iaa(session))


def _outcomes(session: VerificationSession) -> dict[str, int]:
    counts = dict.fromkeys(Outcome.values, 0)
    for outcome in session.assessments.values_list("outcome", flat=True):
        counts[outcome] += 1
    return counts


# ── Progetto ───────────────────────────────────────────────────────────────


def project_workbook(project: Project, on: dt.date | None = None) -> bytes:
    on = on or sd.today()
    wb = Workbook()
    sessions = list(
        project.sessions.exclude(status=VerificationSession.Status.ANNULLATA)
        .select_related("architect", "pm_snapshot", "change_office_snapshot")
        .order_by("seq")
    )
    executed = [s for s in sessions if s.status == VerificationSession.Status.ESEGUITA]
    last = max(executed, key=lambda s: (s.executed_date, s.seq), default=None)
    nxt = sd.next_verification(project, on)
    closure = getattr(project, "closure", None)

    # 1 · Progetto
    ws = wb.active
    ws.title = "Progetto"
    info: list[tuple[str, Any]] = [
        ("Codice", project.code), ("Nome", project.name), ("Descrizione", project.description),
        ("ID demand", project.demand_id), ("Tipologia", project.get_type_display() if project.type else ""),
        ("Stato", project.get_status_display()),
        ("Ufficio Change", project.change_office.name if project.change_office else ""),
        ("Project Manager", project.pm.full_name if project.pm else "da completare"),
        ("Architetto", _name(project.owner)),
        ("Co-architetti", ", ".join(_name(u) for u in project.co_architects.all())),
        ("Fornitori", ", ".join(s.name for s in project.suppliers.all())),
        ("Avvio", project.start_date), ("Go-live previsto", project.golive_planned_date),
        ("Fine prevista", project.end_planned_date),
        ("Catalogo", project.catalog_version.code),
        ("Origine", f"Excel · {project.legacy_sheet_name}" if project.legacy_sheet_name else "Censito in app"),
        ("Gestito in app", "Sì" if project.managed_in_app else "No"),
        ("Sessioni eseguite", len(executed)),
        ("Ultima verifica", last.executed_date if last else None),
        ("Prossima verifica", nxt.date), ("Stato prossima verifica", nxt.state),
        ("IAA ultima sessione (%)", _iaa(last)),
        ("Chiusura", f"{closure.get_outcome_display()} ({closure.get_status_display()})" if closure else ""),
        ("Esportato il", on),
    ]  # fmt: skip
    for r, (label, value) in enumerate(info, start=1):
        put(ws, r, 1, label).font = Font(bold=True)
        put(ws, r, 2, value)
    row = len(info) + 2
    put(ws, row, 1, "Riferimenti").font = Font(bold=True)
    for link in project.links.all():
        row += 1
        put(ws, row, 1, link.get_kind_display())
        put(ws, row, 2, f"{link.label} — {link.url}")
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 80

    # 2 · Matrice (controlli × sessioni)
    ws = wb.create_sheet("Matrice")
    controls = list(project.controls.select_related("definition__key").order_by("definition__sort_order"))
    labels = ["Codice", "Controllo", "Ambito", "Priorità", "Applicabile"] + [
        f"#{s.seq} · {(s.executed_date or s.planned_date).strftime('%d/%m/%Y')} ({s.get_status_display()})"
        for s in sessions
    ]
    header(ws, 1, labels)
    cells = {
        (a.session_id, a.project_control_id): a
        for a in ControlAssessment.objects.filter(session__in=sessions)
    }
    for r, pc in enumerate(controls, start=2):
        d = pc.definition
        for c, value in enumerate(
            [d.key.code, d.title, SCOPE_LABEL.get(d.scope, d.scope), PRIORITY_LABEL.get(d.priority, d.priority),
             "Sì" if pc.applicable else f"No — {pc.na_reason}"], start=1,
        ):  # fmt: skip
            put(ws, r, c, value).border = BORDER
        for c, s in enumerate(sessions, start=6):
            a = cells.get((s.pk, pc.pk))
            if a is not None:
                outcome_cell(ws, r, c, a.outcome, changed=a.changed_vs_previous, note=a.note)
    r = len(controls) + 2
    put(ws, r, 1, "IAA della sessione (%)").font = Font(bold=True)
    for c, s in enumerate(sessions, start=6):
        if s.status == VerificationSession.Status.ESEGUITA:
            put(ws, r, c, _iaa(s)).alignment = Alignment(horizontal="center")
    put(ws, r + 2, 1, "● = esito cambiato rispetto alla sessione precedente; la nota è nel commento della cella.")
    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 44
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 14
    ws.column_dimensions["E"].width = 24
    for c in range(6, 6 + len(sessions)):
        ws.column_dimensions[get_column_letter(c)].width = 22
    ws.freeze_panes = "C2"

    # 3 · Sessioni
    ws = wb.create_sheet("Sessioni")
    table(
        ws,
        ["#", "Stato", "Pianificata", "Eseguita", "Architetto", "PM", "Ufficio Change", "Prossima verifica",
         "IAA (%)", "Conformi", "Non conformi", "Da revisionare", "Non applicabili", "Cambiati", "Riepilogo"],
        [
            [
                s.seq, s.get_status_display(), s.planned_date, s.executed_date, _name(s.architect),
                s.pm_snapshot.full_name if s.pm_snapshot else "",
                s.change_office_snapshot.name if s.change_office_snapshot else "", s.next_verification_date,
                _iaa(s) if s.status == VerificationSession.Status.ESEGUITA else None,
                *(_outcomes(s)[o] for o in Outcome.values),
                s.assessments.filter(changed_vs_previous=True).count(), s.summary,
            ]
            for s in sessions
        ],
        [5, 12, 13, 13, 22, 22, 28, 15, 9, 10, 12, 14, 14, 10, 50],
    )  # fmt: skip

    # 4 · Esiti (formato lungo)
    ws = wb.create_sheet("Esiti")
    rows = []
    for a in (
        ControlAssessment.objects.filter(session__in=sessions)
        .select_related(
            "session", "project_control__definition__key", "action_owner", "technical_debt", "board_escalation"
        )
        .order_by("session__seq", "project_control__definition__sort_order")
    ):
        d = a.project_control.definition
        rows.append([
            a.session.seq, a.session.executed_date or a.session.planned_date, a.session.get_status_display(),
            d.key.code, d.title, PRIORITY_LABEL.get(d.priority, d.priority), OUTCOME_LABEL[a.outcome],
            "Sì" if a.changed_vs_previous else "", a.note, a.action_owner.full_name if a.action_owner else "",
            a.due_date, a.technical_debt.external_id if a.technical_debt else "",
            a.board_escalation.get_status_display() if a.board_escalation else "",
        ])  # fmt: skip
    table(
        ws,
        ["Sessione", "Data", "Stato", "Codice", "Controllo", "Priorità", "Esito", "Cambiato", "Nota",
         "Owner azione", "Rientro", "Debito", "Board"],
        rows,
        [9, 13, 12, 9, 40, 14, 20, 10, 50, 22, 13, 12, 16],
    )  # fmt: skip

    # 5 · Debiti, 6 · Board, 7 · Evidenze
    ws = wb.create_sheet("Debiti")
    table(
        ws,
        ["Debito", "Controllo", "Descrizione", "Owner", "Scadenza", "Stato", "Chiuso il"],
        [
            [d.external_id, d.control_key.code if d.control_key_id else d.origin_label, d.description,
             d.owner.full_name if d.owner else "", d.due_date, d.get_status_display(), d.closed_at]
            for d in project.debts.select_related("control_key", "origin_adr", "origin_derogation", "owner")
        ],
        [14, 10, 50, 22, 13, 10, 18],
    )  # fmt: skip
    ws = wb.create_sheet("Board")
    table(
        ws,
        ["Controllo", "Stato", "Data decisione", "Riferimento", "Note"],
        [
            [b.control_key.code, b.get_status_display(), b.decision_date, b.reference, b.notes]
            for b in project.board_decisions.select_related("control_key")
        ],
        [10, 18, 15, 28, 60],
    )
    ws = wb.create_sheet("Evidenze")
    table(
        ws,
        ["Sessione", "Controllo", "Tipo", "Titolo", "Link / file", "Caricata da", "Il"],
        [
            [e.assessment.session.seq, e.assessment.project_control.definition.key.code, e.get_kind_display(),
             e.title, e.url or (e.file.name.rsplit("/", 1)[-1] if e.file else ""), _name(e.uploaded_by), e.created_at]
            for e in Evidence.objects.filter(assessment__session__project=project)
            .select_related("assessment__session", "assessment__project_control__definition__key", "uploaded_by")
            .order_by("assessment__session__seq")
        ],
        [9, 10, 8, 36, 60, 22, 18],
    )  # fmt: skip

    # 8 · Chiusura
    if closure is not None:
        ws = wb.create_sheet("Chiusura")
        put(ws, 1, 1, "Esito").font = Font(bold=True)
        put(ws, 1, 2, f"{closure.get_outcome_display()} — {closure.get_status_display()}")
        put(ws, 2, 1, "Richiesta").font = Font(bold=True)
        put(ws, 2, 2, f"{_name(closure.requested_by)} · {closure.requested_at:%d/%m/%Y}" if closure.requested_at else "")
        put(ws, 3, 1, "Decisione").font = Font(bold=True)
        put(ws, 3, 2, f"{_name(closure.approved_by)} · {closure.approved_at:%d/%m/%Y}" if closure.approved_at else "")
        put(ws, 4, 1, "Note").font = Font(bold=True)
        put(ws, 4, 2, " | ".join(x for x in (closure.notes, closure.decision_notes) if x))
        header(ws, 6, ["Voce di checklist", "Soddisfatta", "Dettaglio"])
        for r, item in enumerate(closure.checklist.get("items", []), start=7):
            put(ws, r, 1, item["label"])
            put(ws, r, 2, "Sì" if item["ok"] else "No")
            put(ws, r, 3, item["detail"])
        ws.column_dimensions["A"].width = 60
        ws.column_dimensions["B"].width = 14
        ws.column_dimensions["C"].width = 70
    return to_bytes(wb)


# ── Portafoglio ────────────────────────────────────────────────────────────


def portfolio_workbook(projects: Sequence[Project], on: dt.date | None = None) -> bytes:
    on = on or sd.today()
    wb = Workbook()
    ws = wb.active
    ws.title = "Portafoglio"
    rows = []
    last_sessions: dict[Any, VerificationSession | None] = {}
    for p in projects:
        sessions = list(p.sessions.all())
        executed = [s for s in sessions if s.status == VerificationSession.Status.ESEGUITA]
        last = max(executed, key=lambda s: (s.executed_date, s.seq), default=None)
        last_sessions[p.pk] = last
        nxt = sd.compute_next_verification(p, sessions, on)
        counts = _outcomes(last) if last else dict.fromkeys(Outcome.values, 0)
        rows.append([
            p.code, p.name, p.get_status_display(), p.change_office.name if p.change_office else "",
            p.pm.full_name if p.pm else "da completare", _name(p.owner),
            last.executed_date if last else None, nxt.date, nxt.state, len(executed), _iaa(last),
            counts[Outcome.NON_CONFORME], counts[Outcome.DA_REVISIONARE], p.golive_planned_date,
            "Sì" if p.managed_in_app else "No",
        ])  # fmt: skip
    table(
        ws,
        ["Codice", "Progetto", "Stato", "Ufficio Change", "PM", "Architetto", "Ultima verifica",
         "Prossima verifica", "Stato prossima", "Ricicli", "IAA (%)", "Non conformi", "Da revisionare",
         "Go-live", "Gestito in app"],
        rows,
        [14, 40, 12, 30, 22, 22, 14, 14, 14, 8, 9, 12, 14, 13, 12],
    )  # fmt: skip

    # Heatmap controlli × progetti (ultimo esito)
    ws = wb.create_sheet("Heatmap")
    header(ws, 1, ["Codice", "Controllo", "Priorità", *(p.code for p in projects)])
    codes: dict[str, tuple[str, str]] = {}
    cell_of: dict[tuple[Any, str], str] = {}
    for p in projects:
        last = last_sessions.get(p.pk)
        if last is None:
            continue
        for a in last.assessments.select_related("project_control__definition__key"):
            d = a.project_control.definition
            codes.setdefault(d.key.code, (d.title, PRIORITY_LABEL.get(d.priority, d.priority)))
            cell_of[(p.pk, d.key.code)] = a.outcome
    for r, code in enumerate(sorted(codes), start=2):
        title, priority = codes[code]
        for c, value in enumerate((code, title, priority), start=1):
            put(ws, r, c, value).border = BORDER
        for c, p in enumerate(projects, start=4):
            outcome = cell_of.get((p.pk, code))
            if outcome:
                outcome_cell(ws, r, c, outcome)
    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 44
    ws.column_dimensions["C"].width = 14
    for c in range(4, 4 + len(projects)):
        ws.column_dimensions[get_column_letter(c)].width = 18
    ws.freeze_panes = "D2"

    ids = [p.pk for p in projects]
    ws = wb.create_sheet("Debiti")
    table(
        ws,
        ["Progetto", "Debito", "Controllo", "Descrizione", "Owner", "Scadenza", "Stato"],
        [
            [d.project.code, d.external_id, d.control_key.code if d.control_key_id else d.origin_label,
             d.description, d.owner.full_name if d.owner else "", d.due_date, d.get_status_display()]
            for d in TechnicalDebt.objects.filter(project__in=ids).select_related(
                "project", "control_key", "origin_adr", "origin_derogation", "owner"
            )
            .order_by("due_date")
        ],
        [14, 12, 10, 50, 22, 13, 10],
    )  # fmt: skip
    ws = wb.create_sheet("Board")
    table(
        ws,
        ["Progetto", "Controllo", "Stato", "Data decisione", "Riferimento"],
        [
            [b.project.code, b.control_key.code, b.get_status_display(), b.decision_date, b.reference]
            for b in BoardDecision.objects.filter(project__in=ids).select_related("project", "control_key")
        ],
        [14, 10, 18, 15, 30],
    )
    ws = wb.create_sheet("Scadenzario")
    table(
        ws,
        ["Scadenza", "Progetto", "Controllo", "Tipo", "Owner", "Giorni", "Fascia"],
        [
            [r["due_date"], r["project_code"], r["control_code"],
             f"Debito {r['external_id']}".strip() if r["kind"] == "DEBITO" else "Rientro su esito",
             r["owner_name"] or "", r["days_to_due"], r["bucket"]]
            for r in governance.schedule_rows(list(projects), on)
        ],
        [13, 14, 10, 22, 22, 8, 18],
    )  # fmt: skip
    return to_bytes(wb)
