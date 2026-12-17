"""Renderer PDF dei report (ReportLab): `render(snapshot) -> RenderResult`.

Legge **esclusivamente** `snapshot.payload` (e id/hash dello snapshot): nessuna query, nessun import dalle API,
nessun ricalcolo di KPI. È sostituibile con un altro renderer che rispetti la stessa interfaccia.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import reportlab

from reports.render import styles as st
from reports.render.document import RenderContext, build_pdf

RENDERER = "reportlab"
RENDERER_VERSION = f"ctrl-pdf-2.0+reportlab-{reportlab.Version}"


@dataclass(frozen=True)
class RenderResult:
    bytes: bytes
    pages: int
    renderer: str
    version: str


def _context(kind: str, snapshot_id: str, payload_sha256: str, payload: dict[str, Any]) -> RenderContext:
    meta = payload["meta"]
    as_of = f"{meta['as_of'][8:10]}/{meta['as_of'][5:7]}/{meta['as_of'][0:4]}"
    if kind == "PORTFOLIO":
        title, header = f"Report di portafoglio al {as_of}", f"Report di portafoglio · situazione al {as_of}"
        subject = "Controlli di Aderenza Architetturale - report di portafoglio"
    else:
        pr = payload["project"]
        title = f"Scheda progetto {pr['code']} {pr['name']} al {as_of}"
        header = f"Scheda progetto · {pr['code']} · {pr['name']} · al {as_of}"
        subject = "Controlli di Aderenza Architetturale - scheda progetto"
    keywords = ["CTRL Solution", "IAA", "controlli", kind.lower(), f"snapshot:{snapshot_id}", f"sha256:{payload_sha256}"]
    return RenderContext(kind, snapshot_id, payload_sha256, payload, st.build_styles(), header, title, subject, keywords)


def render_payload(kind: str, payload: dict[str, Any], *, snapshot_id: str, payload_sha256: str) -> RenderResult:
    """Rendering da un payload già in memoria (usato anche dai test senza database)."""
    from reports.render import portfolio, project

    ctx = _context(kind, snapshot_id, payload_sha256, payload)
    story = portfolio.build_story(ctx) if kind == "PORTFOLIO" else project.build_story(ctx)
    data, pages = build_pdf(ctx, story)
    return RenderResult(data, pages, RENDERER, RENDERER_VERSION)


def render(snapshot: Any) -> RenderResult:
    """Genera il PDF di uno `ReportSnapshot`. Non accede al database (usa solo campi propri dello snapshot)."""
    return render_payload(snapshot.kind, snapshot.payload, snapshot_id=str(snapshot.pk), payload_sha256=snapshot.payload_sha256)
