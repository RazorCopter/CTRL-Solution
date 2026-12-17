"""Layout della scheda progetto (A4 orizzontale). Legge solo `payload`: nessun calcolo di KPI.

Le sessioni pianificate (`draft`) sono sempre indicate come BOZZA e non mostrano alcun KPI: nello snapshot
`iaa`, `iaa_weighted`, `completeness` e `blocking` sono null e qui restano «—»; si stampano solo i conteggi.
"""

from __future__ import annotations

import re
from typing import Any

from reportlab.platypus import CondPageBreak, PageBreak, Paragraph, Table

from reports.render import components as c
from reports.render import styles as st
from reports.render.charts import outcome_bar, trend_chart
from reports.render.components import ND, P, data_table, empty_state, esc, fmt_pct, ts
from reports.render.document import RenderContext

DASH = "—"
CONTROL_W = 215.0
SESSION_W = 68.0


def _h1(S: dict[str, Any], text: str) -> c.Heading:
    return c.Heading(text, S["h1"], level=0, toc=False, outline=True)


def _sheet_title(ctx: RenderContext) -> list[Any]:
    S, meta, pr = ctx.styles, ctx.meta, ctx.payload["project"]
    phase_part = (
        f" · fase {c.label(c.LIFECYCLE_PHASE, pr['lifecycle_phase'])}"
        if pr.get("lifecycle_phase")
        else ""
    )
    return [
        c.Heading(f"{pr['code']} · {pr['name']}", S["h1"], level=0, toc=False, outline=True),
        P(
            f"Scheda progetto al {c.fmt_date(meta['as_of'])} · stato {c.label(c.PROJECT_STATUS, pr['status'])}{phase_part} · catalogo controlli {pr['catalog_version']}",
            S["lead"],
        ),
        c.gap(6),
    ]


def _kv_grid(S: dict[str, Any], pairs: list[tuple[str, str]], cols: int = 2) -> Table:
    rows, widths = [], []
    per = st.USABLE_W / cols
    for _ in range(cols):
        widths += [per * 0.28, per * 0.72]
    for i in range(0, len(pairs), cols):
        chunk = pairs[i : i + cols]
        row: list[Any] = []
        for k, v in chunk:
            row += [P(k.upper(), S["kpi_label"]), P(v, S["cell_b"])]
        row += [""] * (cols * 2 - len(row))
        rows.append(row)
    t = Table(rows, colWidths=widths)
    t.setStyle(
        ts(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, st.GRID),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return t


def _executed(payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in payload["sessions"] if not s["draft"]]


# ── 1. Anagrafica e KPI ────────────────────────────────────────────────────


def overview(ctx: RenderContext) -> list[Any]:
    S, meta, p = ctx.styles, ctx.meta, ctx.payload
    pr, d = p["project"], p["dashboard"]
    row = d["ranking"][0] if d["ranking"] else None
    story = _sheet_title(ctx)
    banner = c.historical_banner(S, meta)
    if banner:
        story += [banner, c.gap(8)]
    pairs = [
        ("Stato", c.label(c.PROJECT_STATUS, pr["status"])), ("Ufficio Change", pr["office"] or ND),
        ("Architetto (owner)", pr["owner"] or ND), ("PM", pr["pm"] or ND),
        ("Co-architetti", ", ".join(pr["co_architects"]) or "nessuno"), ("Fornitori", ", ".join(pr["suppliers"]) or "nessuno"),
        ("Go-live pianificato", c.fmt_date(pr["golive_planned_date"], "non pianificato")), ("Inizio / fine prevista", f"{c.fmt_date(pr['start_date'])} / {c.fmt_date(pr['end_planned_date'])}"),
        ("Tipo", pr["type"] or ND), ("ID demand", pr["demand_id"] or ND),
    ]
    if pr.get("lifecycle_phase"):
        pairs.append(("Fase ciclo di vita", c.label(c.LIFECYCLE_PHASE, pr["lifecycle_phase"])))
    if pr.get("sponsor"):
        pairs.append(("Sponsor", pr["sponsor"]))
    story.append(_kv_grid(S, pairs, cols=3))
    extra = []
    if pr["description"]:
        extra.append(("Descrizione", pr["description"]))
    if pr["links"]:
        extra.append(("Collegamenti", "\n".join(f"{x['label']} ({x['kind']}): {x['url']}" for x in pr["links"])))
    if extra:
        story += [c.gap(2), _kv_grid(S, extra, cols=1)]
    story.append(c.gap(6))

    if row is None:
        return [*story, empty_state(S, "KPI non disponibili per il progetto alla data di riferimento.")]
    b = {"total": row["blocking_open"], "nc": row["blocking_non_conformi"]}
    last = _executed(p)[-1] if _executed(p) else None
    tiles = [
        {"label": "IAA", "value": fmt_pct(row["iaa"]), "note": "Ultima sessione eseguita" + (f" (S{last['seq']}, {c.fmt_date(last['date'])})" if last else ": nessuna")},
        {"label": "IAA ponderato", "value": fmt_pct(row["iaa_weighted"]), "note": f"Pesi bloccante {meta['kpi_params']['weight_blocking']} / non bloccante {meta['kpi_params']['weight_non_blocking']}"},
        {"label": "Completezza valutazione", "value": fmt_pct(row["completeness"]), "note": "Quota di esiti diversi da «Da revisionare»"},
        {"label": "Bloccanti aperti", "value": str(b["total"]), "accent": st.NC_INK if b["total"] else st.OK_INK, "note": f"✗ {b['nc']} NC + ○ {b['total'] - b['nc']} DR"},
    ]
    nxt = c.label(c.NEXT_STATE, row["next_state"]) + (f" · {c.fmt_date(row['next_date'])}" if row["next_date"] else "")
    debts, board = len(p["debts_open"]), sum(1 for x in p["board"] if x["status"] == "IN_ATTESA")
    tiles2 = [
        {"label": "Prossima verifica", "value": c.fmt_date(row["next_date"], "—"), "note": c.label(c.NEXT_STATE, row["next_state"])},
        {"label": "Sessioni eseguite", "value": str(row["ricicli"]), "note": f"{sum(1 for s in p['sessions'] if s['draft'])} in bozza (pianificate)"},
        {"label": "Debiti tecnici aperti", "value": str(debts), "note": f"{sum(1 for x in p['debts_open'] if x['overdue'])} scaduti"},
        {"label": "Board in attesa", "value": str(board), "note": f"{len(p['board'])} decisioni registrate (stato corrente)"},
    ]
    story += [c.kpi_tiles(S, tiles, 4, compact=True), c.kpi_tiles(S, tiles2, 4, compact=True)]
    story.append(P(f"Readiness go-live: {c.readiness_markup(row['readiness']['state'])} — " + esc("; ".join(row["readiness"]["reasons"]) or "nessun motivo di attenzione") + f". Prossima verifica: {esc(nxt)}.", S["body"], raw=True))
    story.append(c.gap(6))

    series = [{"date": s["date"], "iaa": s["iaa"]} for s in _executed(p)]
    side: list[Any] = [P("Esiti dell'ultima sessione eseguita", S["h3"])]
    if last:
        side += [outcome_bar(last["counts"], 330, 16), c.gap(4), c.legend_outcomes(S)]
    else:
        side.append(empty_state(S, "Nessuna sessione eseguita: gli esiti non sono ancora disponibili.", 330))
    layout = Table(
        [[[P("Andamento dell'IAA per sessione eseguita", S["h3"]), trend_chart(series, 410, 104, legend=False)], side]],
        colWidths=[430, 340],
    )
    layout.setStyle(ts([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [layout, PageBreak()]
    return story


# ── 2. Matrice controlli × sessioni ────────────────────────────────────────


def matrix(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    sessions, controls = p["sessions"], p["controls"]
    story: list[Any] = [_h1(S, "Matrice controlli × sessioni")]
    if not sessions:
        return [*story, empty_state(S, "Nessuna sessione registrata per il progetto."), PageBreak()]
    story += [
        c.legend_outcomes(S, changed=True),
    ]
    if any(s["draft"] for s in sessions):
        story.append(P("Le colonne «BOZZA» sono sessioni pianificate: gli esiti sono la copia in avanti dell'ultima sessione eseguita (tra parentesi), non producono KPI e non contano (R1).", S["caption"]))
    story.append(c.gap(5))
    per_block = max(int((st.USABLE_W - CONTROL_W) // SESSION_W), 1)
    blocks = [sessions[i : i + per_block] for i in range(0, len(sessions), per_block)]
    for bi, block in enumerate(blocks):
        if len(blocks) > 1:
            story.append(P(f"Sessioni {block[0]['seq']}–{block[-1]['seq']} (blocco {bi + 1} di {len(blocks)})", S["h3"]))
        head = [P("Controllo", S["head"])]
        dates = [P("Data", S["head"])]
        kpis = [P("IAA", S["head"])]
        for s in block:
            head.append(P(f"S{s['seq']}" + (" · BOZZA" if s["draft"] else ""), S["head_c"]))
            dates.append(P(c.fmt_date(s["date"], "da fissare") + (" (prev.)" if s["draft"] else ""), S["head_c"]))
            kpis.append(P(DASH if s["draft"] else fmt_pct(s["iaa"]), S["head_c"]))
        data: list[list[Any]] = [head, dates, kpis]
        cmds: list[tuple] = [
            ("BACKGROUND", (0, 0), (-1, 2), st.NAVY),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 3), (-1, -1), 0.4, st.WHITE),
            ("BOX", (0, 0), (-1, -1), 0.5, st.GRID),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        for col, s in enumerate(block, start=1):
            if s["draft"]:
                cmds += [("BACKGROUND", (col, 0), (col, 2), st.MUTED), ("LINEBEFORE", (col, 0), (col, -1), 0.9, st.MUTED, 1, (3, 2))]
        for r, ctl in enumerate(controls, start=3):
            tag = "B" if ctl["priority"] == "BLOCCANTE" else "nb"
            na = "" if ctl["applicable"] else "  (non applicabile nel progetto)"
            row: list[Any] = [P(f"<b>{esc(ctl['code'])}</b> {esc(ctl['title'])} <font color='{st.hexs(st.MUTED)}'>[{tag}]{esc(na)}</font>", S["cell"], raw=True)]
            for col, s in enumerate(block, start=1):
                cell = next((a for a in s["assessments"] if a["code"] == ctl["code"]), None)
                if cell is None:
                    row.append(P(DASH, S["cell_c"]))
                    continue
                symbol, _n, short, fill, ink = st.OUTCOMES[cell["outcome"]]
                mark = f"{symbol} {short}" + (" Δ" if cell["changed"] else "")
                if s["draft"]:
                    row.append(P(f'<font color="{st.hexs(st.MUTED)}">({esc(mark)})</font>', S["cell_c"], raw=True))
                    cmds.append(("BACKGROUND", (col, r), (col, r), st.ZEBRA))
                else:
                    row.append(P(f'<font color="{st.hexs(ink)}"><b>{esc(mark)}</b></font>', S["cell_c"], raw=True))
                    cmds.append(("BACKGROUND", (col, r), (col, r), fill))
            data.append(row)
        table = Table(data, colWidths=[CONTROL_W] + [SESSION_W] * len(block), repeatRows=3, splitByRow=1)
        table.setStyle(ts(cmds))
        table.hAlign = "LEFT"
        story += [table, c.gap(8)]
    reasons = [x for x in controls if not x["applicable"]]
    if reasons:
        story.append(P("Controlli non applicabili (R7)", S["h3"]))
        story += [Paragraph(f"•&nbsp;&nbsp;<b>{esc(x['code'])}</b> — {esc(x['na_reason'] or 'motivo non indicato')}", S["small"]) for x in reasons]
    story.append(PageBreak())
    return story


# ── 3. Punti aperti, debiti, Board, aging ──────────────────────────────────


def open_items(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    story: list[Any] = [_h1(S, "Punti aperti, debiti, Board e aging"), P("Punti aperti dell'ultima sessione eseguita", S["h2"])]
    if p["open_points"]:
        rows = []
        for o in p["open_points"]:
            debt = o["debt"]["external_id"] or "registrato" if o["debt"] else ND
            rows.append(
                [
                    P(f"<b>{esc(o['code'])}</b> {esc(o['title'])}", S["cell"], raw=True), c.label(c.PRIORITY, o["priority"]), P(c.outcome_markup(o["outcome"], long=True), S["cell"], raw=True),
                    ND if o["aging_days"] is None else f"{o['aging_days']} gg", c.fmt_date(o["due_date"]), o["action_owner"] or ND, debt,
                    c.label(c.BOARD_STATUS, o["board"]) if o["board"] else ND, o["note"] or DASH,
                ]
            )
        story.append(
            data_table(
                S, ["Controllo", "Priorità", "Esito", "Aging", "Rientro", "Responsabile", "Debito", "Board", "Note"], rows, [11, 4.2, 5.4, 2.2, 2.8, 3.5, 2.8, 3.2, 9],
                aligns=["l", "l", "l", "r", "l", "l", "l", "l", "l"],
            )
        )
        story.append(P("Aging = giorni dell'episodio di non conformità ancora aperto; i controlli «Da revisionare» senza episodio non hanno anzianità (n.d.).", S["caption"]))
    else:
        story.append(empty_state(S, "Nessun punto aperto: tutti i controlli applicabili dell'ultima sessione sono conformi (o nessuna sessione è stata eseguita)."))

    story += [CondPageBreak(110), P("Debiti tecnici aperti", S["h2"])]
    if p["debts_open"]:
        rows = [
            [x["external_id"] or ND, x["control"], x["owner"] or ND, c.fmt_date(x["due_date"]), "▲ Scaduto" if x["overdue"] else ("◆ Senza scadenza" if not x["due_date"] else "● In corso"), x["description"] or DASH]
            for x in p["debts_open"]
        ]
        story.append(data_table(S, ["ID", "Controllo", "Responsabile", "Scadenza", "Stato", "Descrizione"], rows, [3, 2.4, 4, 3, 3.6, 18]))
    else:
        story.append(empty_state(S, "Nessun debito tecnico aperto alla data di riferimento."))

    story += [CondPageBreak(110), P("Decisioni del Board (stato corrente alla generazione)", S["h2"])]
    if p["board"]:
        rows = [[x["code"], c.label(c.BOARD_STATUS, x["status"]), c.fmt_date(x["requested"]), c.fmt_date(x["decision_date"], DASH), x["reference"] or DASH, x["notes"] or DASH] for x in p["board"]]
        story.append(data_table(S, ["Controllo", "Stato", "Richiesta il", "Decisione del", "Riferimento", "Note"], rows, [2.6, 3.6, 3, 3, 5, 16]))
    else:
        story.append(empty_state(S, "Nessuna escalation al Board registrata per il progetto."))

    story += [CondPageBreak(110), P("Aging degli episodi di non conformità", S["h2"])]
    if p["aging"]:
        rows = [[e["control"], c.fmt_date(e["start"]), c.fmt_date(e["end"], DASH), str(e["days"]), "▲ Aperto" if e["open"] else "✓ Chiuso"] for e in p["aging"]]
        story.append(data_table(S, ["Controllo", "Inizio", "Fine", "Giorni", "Stato"], rows, [3, 3, 3, 2, 3], aligns=["l", "l", "l", "r", "l"], total=470))
        story.append(P("Un episodio nasce da un esito «Non conforme» e si chiude alla prima sessione successiva «Conforme» o «Non applicabile».", S["caption"]))
    else:
        story.append(empty_state(S, "Nessun episodio di non conformità nel periodo."))
    story.append(PageBreak())
    return story


# ── 4. Storico sessioni ed evidenze ────────────────────────────────────────


def history(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    story: list[Any] = [_h1(S, "Storico sessioni ed evidenze"), P("Sessioni", S["h2"])]
    if p["sessions"]:
        rows, extra = [], []
        for i, s in enumerate(p["sessions"], start=1):
            counts = s["counts"]
            blocking = DASH if s["blocking"] is None else f"{s['blocking']['total']} (✗ {s['blocking']['non_conformi']} · ○ {s['blocking']['da_revisionare']})"
            rows.append(
                [
                    f"S{s['seq']}", "BOZZA" if s["draft"] else c.label(c.SESSION_STATUS, s["status"]), c.fmt_date(s["date"], "da fissare"), s["architect"] or ND, s["office"] or ND,
                    c.fmt_date(s["next_verification_date"], DASH), DASH if s["draft"] else fmt_pct(s["iaa"]), DASH if s["draft"] else fmt_pct(s["iaa_weighted"]),
                    DASH if s["draft"] else fmt_pct(s["completeness"]), str(counts["CONFORME"]), str(counts["NON_CONFORME"]), str(counts["DA_REVISIONARE"]), str(counts["NON_APPLICABILE"]), blocking,
                    s["summary"] or DASH,
                ]
            )
            if s["draft"]:
                extra.append(("BACKGROUND", (0, i), (-1, i), st.WARN_FILL))
        story.append(
            data_table(
                S, ["Sess.", "Stato", "Data", "Architetto", "Ufficio", "Prossima verifica", "IAA", "IAA pond.", "Compl.", "✓", "✗", "○", "–", "Bloccanti aperti", "Riepilogo"], rows,
                [1.5, 2.2, 2.6, 3.4, 3.4, 2.8, 2, 2, 2, 0.9, 0.9, 0.9, 0.9, 3.2, 9], zebra=False, extra=extra,
                aligns=["l", "l", "l", "l", "l", "l", "r", "r", "r", "r", "r", "r", "r", "l", "l"],
            )
        )
        story.append(P("✓ conformi · ✗ non conformi · ○ da revisionare · – non applicabili. Le righe BOZZA sono sessioni pianificate: nessun KPI, solo i conteggi degli esiti copiati.", S["caption"]))
        if p["sessions_after_as_of"]:
            story.append(P(f"{p['sessions_after_as_of']} sessioni eseguite dopo la data di riferimento non sono incluse.", S["caption"]))
    else:
        story.append(empty_state(S, "Nessuna sessione registrata per il progetto."))
    story += [CondPageBreak(120), c.gap(6), P("Evidenze (solo metadati)", S["h2"])]
    if p["evidences"]:
        rows = [[f"S{e['session_seq']}", e["code"], c.label(c.EVIDENCE_KIND, e["kind"]), e["title"], e["url"] or e["file_name"] or DASH, e["uploaded_by"] or ND, c.fmt_date(e["created"])] for e in p["evidences"]]
        story.append(data_table(S, ["Sess.", "Controllo", "Tipo", "Titolo", "Riferimento", "Caricata da", "Data"], rows, [1.6, 2.4, 2.4, 10, 12, 4, 2.8]))
    else:
        story.append(empty_state(S, "Nessuna evidenza registrata per le sessioni incluse. Il report riporta solo i metadati delle evidenze, mai i contenuti."))
    story.append(PageBreak())
    return story


# ── 5. Checklist di chiusura (R5) ──────────────────────────────────────────


def closure(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    cl = p["closure"]
    check, record = cl["checklist"], cl["record"]
    story: list[Any] = [_h1(S, "Checklist di chiusura (R5)")]
    story.append(P("Verifica calcolata sullo stato disponibile alla generazione del report.", S["caption"]))
    rows = [[P(f"{'✓ Soddisfatta' if i['ok'] else '✗ Non soddisfatta'}", S["cell_b"]), i["label"], _detail(i["detail"])] for i in check["items"]]
    story += [
        c.gap(3),
        data_table(
            S, ["Esito", "Verifica", "Dettaglio"], rows, [3.4, 11, 14],
            extra=[("TEXTCOLOR", (0, r), (0, r), st.OK_INK if i["ok"] else st.NC_INK) for r, i in enumerate(check["items"], start=1)],
        ),
        c.gap(6),
    ]
    proposed = c.label(c.CLOSURE_OUTCOME, check["proposed_outcome"])
    story.append(P(f"<b>Esito proposto:</b> {esc(proposed)} · <b>Chiusura possibile ora:</b> {'si' if check['can_close'] else 'no'}", S["body"], raw=True))
    for w in check["warnings"]:
        story.append(Paragraph(f"◆&nbsp;&nbsp;{esc(w)}", S["small"]))
    if check["proposed_debts"]:
        story.append(P("Debiti proposti per documentazione incompleta: " + ", ".join(x["control"] for x in check["proposed_debts"]), S["small"]))
    if record:
        story += [c.gap(8), P("Richiesta di chiusura registrata", S["h2"])]
        story.append(
            data_table(
                S, ["Stato", "Esito", "Richiesta da", "Richiesta il", "Approvata/respinta da", "Il", "Note"],
                [[c.label(c.CLOSURE_STATUS, record["status"]), c.label(c.CLOSURE_OUTCOME, record["outcome"]), record["requested_by"] or ND, c.fmt_datetime(record["requested_at"]),
                  record["approved_by"] or ND, c.fmt_datetime(record["approved_at"]), "\n".join(x for x in (record["notes"], record["decision_notes"]) if x) or DASH]],
                [2.6, 3.6, 3, 3, 3.4, 3, 9], zebra=False,
            )
        )
    if not record or record["status"] != "APPROVATA":
        story += [c.gap(18), P("Approvazione", S["h3"]), _signatures(S)]
    return story


def _detail(text: str) -> str:
    """Il dominio restituisce alcune date in ISO nel dettaglio della checklist: le si mostra in formato italiano."""
    return c.fmt_date(text) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text or "") else (text or DASH)


def _signatures(S: dict[str, Any]) -> Table:
    labels = ["Architetto di progetto", "Lead Solution", "Data"]
    t = Table([[P(x.upper(), S["kpi_label"]) for x in labels], ["", "", ""]], colWidths=[st.USABLE_W / 3] * 3, rowHeights=[14, 46])
    t.setStyle(ts([("BOX", (0, 0), (0, -1), 0.6, st.GRID), ("BOX", (1, 0), (1, -1), 0.6, st.GRID), ("BOX", (2, 0), (2, -1), 0.6, st.GRID), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


# ── Sezioni E2E v2 (M9.B1: opzionali per retrocompatibilità v1) ────────────


def lifecycle_and_context(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    lc = p.get("lifecycle") or {}
    stakeholders = p.get("stakeholders") or []
    applications = p.get("applications") or []
    story: list[Any] = [_h1(S, "Ciclo di vita, stage gate e contesto")]
    if lc:
        story.append(
            P(
                f"<b>Fase corrente:</b> {esc(c.label(c.LIFECYCLE_PHASE, lc.get('phase')))} · "
                f"<b>Triage:</b> {esc(c.label(c.TRIAGE_STATUS, lc.get('triage_status')))}",
                S["body"],
                raw=True,
            )
        )
        story.append(c.gap(4))
        gates = lc.get("gates") or []
        story.append(P("Stage gate valutati", S["h2"]))
        if gates:
            rows = [
                [
                    c.label(c.GATE_CODE, g["gate_code"]),
                    c.label(c.GATE_STATUS, g["status"]),
                    c.fmt_date(g.get("date"), DASH),
                    g.get("by") or ND,
                    g.get("notes") or DASH,
                ]
                for g in gates
            ]
            story.append(data_table(S, ["Gate", "Stato", "Data", "Valutato da", "Note"], rows, [6.5, 4.5, 3, 4.5, 13]))
        else:
            story.append(empty_state(S, "Nessuna valutazione di stage gate registrata."))

        transitions = lc.get("transitions") or []
        story += [CondPageBreak(100), P("Storico transizioni di fase", S["h2"])]
        if transitions:
            rows = [
                [
                    c.fmt_date(t.get("date"), DASH),
                    c.label(c.LIFECYCLE_PHASE, t["from_phase"]) if t.get("from_phase") else "Iniziale",
                    c.label(c.LIFECYCLE_PHASE, t["to_phase"]),
                    c.label(c.GATE_OUTCOME, t.get("gate_outcome")),
                    t.get("by") or ND,
                    t.get("notes") or DASH,
                ]
                for t in transitions
            ]
            story.append(data_table(S, ["Data", "Da fase", "A fase", "Esito gate", "Autore", "Note"], rows, [3, 4.5, 4.5, 4.5, 4.5, 11]))
        else:
            story.append(empty_state(S, "Nessuna transizione di fase registrata alla data di riferimento."))

    story += [CondPageBreak(110), P("Stakeholder di progetto", S["h2"])]
    if stakeholders:
        rows = [[s["person"], c.label(c.STAKEHOLDER_ROLE, s["role"]), s.get("notes") or DASH] for s in stakeholders]
        story.append(data_table(S, ["Persona", "Ruolo", "Note"], rows, [7, 5, 18]))
    else:
        story.append(empty_state(S, "Nessuno stakeholder aggiuntivo registrato."))

    story += [CondPageBreak(110), P("Applicazioni / CI impattati", S["h2"])]
    if applications:
        rows = [[a["code"], a["name"], a.get("domain_area") or ND, c.label(c.CRITICALITY, a.get("criticality"))] for a in applications]
        story.append(data_table(S, ["Codice CI", "Applicazione", "Dominio", "Criticità"], rows, [4.5, 11, 8, 4]))
    else:
        story.append(empty_state(S, "Nessuna applicazione / CI associata al progetto."))

    story.append(PageBreak())
    return story


def deliverables_section(ctx: RenderContext) -> list[Any]:
    S, d = ctx.styles, ctx.payload.get("deliverables") or {}
    story: list[Any] = [_h1(S, "Deliverable architetturali, ADR e deroghe")]

    designs = d.get("designs") or []
    story.append(P("Solution Design", S["h2"]))
    if designs:
        rows = [
            [x["version_label"], x["title"], c.label(c.DESIGN_STATUS, x["status"]), x.get("approved_by") or ND, c.fmt_datetime(x.get("approved_at"), DASH)]
            for x in designs
        ]
        story.append(data_table(S, ["Versione", "Titolo", "Stato", "Approvato da", "Approvato il"], rows, [3.2, 12, 4, 5, 4.5]))
    else:
        story.append(empty_state(S, "Nessun documento di Solution Design registrato."))

    adrs = d.get("adrs") or []
    story += [CondPageBreak(100), P("Registro Decisioni Architetturali (ADR)", S["h2"])]
    if adrs:
        rows = [
            [x["code"], x["title"], c.label(c.ADR_STATUS, x["status"]), c.fmt_date(x.get("decided_at"), DASH), x.get("decision") or DASH]
            for x in adrs
        ]
        story.append(data_table(S, ["Codice", "Titolo", "Stato", "Data", "Decisione"], rows, [3.2, 8.5, 3.6, 3, 12]))
    else:
        story.append(empty_state(S, "Nessuna decisione architetturale (ADR) registrata."))

    integrations = d.get("integrations") or []
    story += [CondPageBreak(100), P("Integrazioni / API", S["h2"])]
    if integrations:
        rows = [
            [x["source_system"], x["target_system"], x["protocol"], x["direction"], c.label(c.INTEGRATION_STATUS, x["status"])]
            for x in integrations
        ]
        story.append(data_table(S, ["Sistema sorgente", "Sistema destinazione", "Protocollo", "Direzione", "Stato"], rows, [8, 8, 3.5, 4.5, 4.5]))
    else:
        story.append(empty_state(S, "Nessuna integrazione registrata."))

    derogations = d.get("derogations") or []
    story += [CondPageBreak(100), P("Deroghe agli standard", S["h2"])]
    if derogations:
        rows = [
            [x["standard_ref"], x["title"], c.label(c.DEROGATION_STATUS, x["status"]), c.fmt_date(x.get("expiry_date"), DASH)]
            for x in derogations
        ]
        story.append(data_table(S, ["Standard", "Titolo", "Stato", "Scadenza"], rows, [6, 12, 4.5, 3.5]))
    else:
        story.append(empty_state(S, "Nessuna deroga agli standard registrata."))

    story.append(PageBreak())
    return story


def raid_and_effort(ctx: RenderContext) -> list[Any]:
    S, p = ctx.styles, ctx.payload
    raid = p.get("raid_open") or []
    debts_ext = p.get("debts_extended") or []
    eff = p.get("effort_summary")
    story: list[Any] = [_h1(S, "RAID log, debiti estesi ed effort")]

    story.append(P("RAID log aperti / in corso", S["h2"]))
    if raid:
        rows = [
            [
                c.label(c.RAID_KIND, r["kind"]),
                r["code"],
                r["title"],
                c.label(c.SEVERITY, r["severity"]),
                c.label(c.RAID_STATUS, r["status"]),
                r.get("owner") or ND,
                ("▲ " if r.get("overdue") else "") + c.fmt_date(r.get("due_date"), DASH),
            ]
            for r in raid
        ]
        story.append(data_table(S, ["Tipo", "Codice", "Titolo", "Severità", "Stato", "Owner", "Scadenza"], rows, [3.2, 2.8, 11, 3, 3.2, 4.5, 3.6]))
    else:
        story.append(empty_state(S, "Nessun elemento RAID aperto o in corso."))

    story += [CondPageBreak(100), P("Debiti tecnici extra-controllo (ADR / Deroghe / Manuali)", S["h2"])]
    if debts_ext:
        rows = [
            [
                c.label(c.DEBT_ORIGIN, x["origin_kind"]),
                x["origin_label"],
                x.get("external_id") or ND,
                c.label(c.SEVERITY, x.get("severity")),
                x.get("owner") or ND,
                ("▲ " if x.get("overdue") else "") + c.fmt_date(x.get("due_date"), DASH),
                x.get("description") or DASH,
            ]
            for x in debts_ext
        ]
        story.append(data_table(S, ["Origine", "Riferimento", "ID", "Severità", "Owner", "Scadenza", "Descrizione"], rows, [3, 4.2, 2.8, 3, 4, 3.5, 11]))
    else:
        story.append(empty_state(S, "Nessun debito tecnico aperto da ADR, deroga o apertura manuale."))

    if eff:
        story += [CondPageBreak(120), P("Riepilogo Effort del Solution per attività (aggregato)", S["h2"])]
        if eff.get("note"):
            story.append(P(eff["note"], S["caption"]))
        rows = [
            [
                row["label"],
                c.fmt_dec(row["planned_hours"]) + " h",
                c.fmt_dec(row["actual_hours"]) + " h",
                c.fmt_pp(row["delta_hours"]) + " h",
            ]
            for row in eff.get("by_activity") or []
        ]
        rows.append(
            [
                P("<b>Totale</b>", S["cell_b"], raw=True),
                P(f"<b>{esc(c.fmt_dec(eff.get('planned_hours_total')))} h</b>", S["cell_r"], raw=True),
                P(f"<b>{esc(c.fmt_dec(eff.get('actual_hours_total')))} h</b>", S["cell_r"], raw=True),
                P(f"<b>{esc(c.fmt_pp(eff.get('delta_hours_total')))} h</b>", S["cell_r"], raw=True),
            ]
        )
        story.append(
            data_table(
                S,
                ["Attività", "Pianificato", "Consuntivo", "Delta"],
                rows,
                [10, 4.5, 4.5, 4.5],
                aligns=["l", "r", "r", "r"],
                total=520,
            )
        )
    story.append(PageBreak())
    return story


def build_story(ctx: RenderContext) -> list[Any]:
    p = ctx.payload
    story = [*overview(ctx)]
    if "lifecycle" in p or "stakeholders" in p or "applications" in p:
        story += lifecycle_and_context(ctx)
    story += [*matrix(ctx), *open_items(ctx)]
    if "deliverables" in p:
        story += deliverables_section(ctx)
    if "raid_open" in p or "debts_extended" in p or "effort_summary" in p:
        story += raid_and_effort(ctx)
    story += [*history(ctx), *closure(ctx)]
    return story

