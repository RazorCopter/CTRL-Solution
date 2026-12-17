"""KPI: IAA (Discovery §4, §5.4, R1) e motore del cruscotto M3 (`docs/M3_KPI.md`).

    IAA = #Conforme / (#Controlli - #Non applicabile)

calcolato sull'**ultima sessione ESEGUITA** con data <= as_of (R1: le sessioni pianificate non
contano mai). *Da revisionare* e *Non conforme* valgono come non conformi (continuità con
Power BI). Qui solo il nucleo del calcolo, usato dal gate M1; dashboard e trend sono M3.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from django.utils import timezone

from assessments.models import (
    BoardDecision,
    ControlAssessment,
    Outcome,
    TechnicalDebt,
    VerificationSession,
)
from catalog.models import ControlDefinition
from domain import sessions as session_domain
from projects.models import Project

HUNDRED = Decimal(100)
TWO_PLACES = Decimal("0.01")


def pct(ratio: Decimal | None) -> Decimal | None:
    """Rapporto 0..1 -> percentuale con 2 decimali (arrotondamento commerciale)."""
    if ratio is None:
        return None
    return (ratio * HUNDRED).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def last_executed_session(project: Project, as_of: dt.date | None = None) -> VerificationSession | None:
    as_of = as_of or dt.date.today()
    return (
        VerificationSession.objects.filter(
            project=project,
            status=VerificationSession.Status.ESEGUITA,
            executed_date__lte=as_of,
        )
        .order_by("-executed_date", "-seq")
        .first()
    )


def session_iaa(session: VerificationSession | None) -> Decimal | None:
    """IAA di una sessione come rapporto 0..1 (None se nessun controllo applicabile)."""
    if session is None:
        return None
    outcomes = list(
        ControlAssessment.objects.filter(session=session).values_list("outcome", flat=True)
    )
    applicable = len(outcomes) - outcomes.count(Outcome.NON_APPLICABILE)
    if applicable <= 0:
        return None
    return Decimal(outcomes.count(Outcome.CONFORME)) / Decimal(applicable)


def project_iaa(project: Project, as_of: dt.date | None = None) -> Decimal | None:
    return session_iaa(last_executed_session(project, as_of))


def portfolio_iaa(projects: Iterable[Project], as_of: dt.date | None = None) -> Decimal | None:
    """IAA banca: media semplice degli IAA dei progetti (come Power BI)."""
    values = [v for v in (project_iaa(p, as_of) for p in projects) if v is not None]
    if not values:
        return None
    return sum(values, Decimal(0)) / Decimal(len(values))


def iaa_by_office(
    projects: Iterable[Project], as_of: dt.date | None = None
) -> dict[str, Decimal]:
    """Media degli IAA progetto per Ufficio Change (ufficio dell'ultima sessione eseguita)."""
    buckets: dict[str, list[Decimal]] = defaultdict(list)
    for project in projects:
        session = last_executed_session(project, as_of)
        value = session_iaa(session)
        if session is None or value is None:
            continue
        office = session.change_office_snapshot or project.change_office
        buckets[office.name if office else "(senza ufficio)"].append(value)
    return {
        name: sum(values, Decimal(0)) / Decimal(len(values)) for name, values in buckets.items()
    }


def evaluation_completeness(session: VerificationSession | None) -> Decimal | None:
    """KPI "completezza valutazione" (Q4): quota di controlli con esito diverso da Da revisionare.

    Non modifica l'IAA ufficiale: serve a distinguere i progetti "non ancora valutati"
    (14/15 *Da revisionare*, IAA 6,67%) da quelli davvero non conformi.
    """
    if session is None:
        return None
    outcomes = list(
        ControlAssessment.objects.filter(session=session).values_list("outcome", flat=True)
    )
    if not outcomes:
        return None
    evaluated = len(outcomes) - outcomes.count(Outcome.DA_REVISIONARE)
    return Decimal(evaluated) / Decimal(len(outcomes))

# ══ M3 · motore del cruscotto ═════════════════════════════════════════════
#
# Gli esiti si caricano **una volta** (`load_portfolio`) in strutture semplici; tutte le formule
# sotto sono funzioni pure su quelle strutture, con `as_of` sempre esplicito. Semantica:
#   * «aperto» = esito ≠ Conforme/N.A. = Non conforme (NC) + Da revisionare (DR), tenuti distinti;
#   * «applicabile» = esito ≠ Non applicabile;
#   * le date sono inclusive e solo le sessioni con data ≤ `as_of` esistono per il KPI (R1).

NC = Outcome.NON_CONFORME
DR = Outcome.DA_REVISIONARE
NA = Outcome.NON_APPLICABILE
OK = Outcome.CONFORME
BLOCCANTE = "BLOCCANTE"
DEFAULT_STATUSES = frozenset({Project.Status.ATTIVO, Project.Status.IN_CHIUSURA, Project.Status.SOSPESO})
DOC_CODES = ("DOC-01", "DOC-02")
ROSSO, ARANCIONE, VERDE = "ROSSO", "ARANCIONE", "VERDE"


@dataclass(frozen=True)
class KpiParams:
    """Parametri configurabili (`KpiSettings`)."""

    weight_blocking: Decimal = Decimal(2)
    weight_non_blocking: Decimal = Decimal(1)
    readiness_days: int = 30
    coverage_days: int = 45

    @classmethod
    def from_settings(cls) -> KpiParams:
        from core.models import KpiSettings

        s = KpiSettings.get_solo()
        return cls(
            Decimal(s.weight_blocking), Decimal(s.weight_non_blocking), s.readiness_days, s.coverage_days
        )

    def weight(self, priority: str) -> Decimal:
        return self.weight_blocking if priority == BLOCCANTE else self.weight_non_blocking


@dataclass(frozen=True)
class Filters:
    """Filtri globali del cruscotto; un insieme vuoto = nessuna restrizione."""

    statuses: frozenset[str] = DEFAULT_STATUSES
    offices: frozenset[Any] = frozenset()
    architects: frozenset[Any] = frozenset()
    scopes: frozenset[str] = frozenset()
    priorities: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Row:
    code: str
    scope: str
    priority: str
    outcome: str
    due_date: dt.date | None = None
    title: str = ""


@dataclass(frozen=True)
class SessionData:
    seq: int
    date: dt.date
    architect_id: Any
    architect_name: str
    office_id: Any
    office_name: str
    rows: tuple[Row, ...]
    id: Any = None  # per il drill-down (link alla sessione)


@dataclass(frozen=True)
class DebtData:
    control: str
    created: dt.date
    closed: dt.date | None
    owner_ok: bool
    due_date: dt.date | None
    external_id: str = ""
    owner_name: str = ""
    description: str = ""


@dataclass
class ProjectData:
    id: Any
    code: str
    name: str
    status: str
    office_id: Any
    office_name: str
    owner_id: Any
    owner_name: str
    pm_name: str
    golive: dt.date | None
    sessions: list[SessionData] = field(default_factory=list)  # solo eseguite, per (data, seq)
    debts: list[DebtData] = field(default_factory=list)
    orm: Any = None  # Project e sue sessioni (anche pianificate), per la prossima verifica (R3)
    orm_sessions: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class BoardData:
    project_id: Any
    control: str
    status: str
    created: dt.date | None = None
    decision_date: dt.date | None = None
    reference: str = ""


# ── Caricamento (una sola passata) ─────────────────────────────────────────


def _local_date(value: dt.datetime | None) -> dt.date | None:
    return timezone.localdate(value) if value is not None else None


def load_portfolio(project_ids: Iterable[Any] | None = None) -> list[ProjectData]:
    """Carica progetti, sessioni eseguite con esiti e debiti: query fisse, indipendenti dal numero di progetti.

    `project_ids` restringe il caricamento (es. la scheda di un solo progetto): stesse query, meno righe.
    """
    only = list(project_ids) if project_ids is not None else None
    project_qs = Project.objects.select_related("change_office", "owner", "pm").prefetch_related("sessions")
    if only is None:
        # M5 B2.2: il cruscotto/portafoglio corrente esclude gli archiviati; una scheda richiesta
        # esplicitamente per id (report, §1) resta raggiungibile anche se il progetto è archiviato.
        project_qs = project_qs.filter(archived=False)
    session_qs = VerificationSession.objects.filter(status=VerificationSession.Status.ESEGUITA)
    # M7.B2 (correzione #1): KPI M3 (debts_board, A13, readiness A3) e payload snapshot v1
    # considerano SOLO i debiti da controllo (`origin_kind=CONTROL`). I debiti ADR/DEROGATION/MANUAL
    # confluiscono in `/kpi/lifecycle`, nello scadenzario e in `/debiti`.
    debt_qs = TechnicalDebt.objects.filter(
        origin_kind=TechnicalDebt.OriginKind.CONTROL,
        control_key__isnull=False,
    ).select_related("control_key", "owner")
    if only is not None:
        project_qs, session_qs, debt_qs = (
            project_qs.filter(pk__in=only), session_qs.filter(project_id__in=only), debt_qs.filter(project_id__in=only),
        )  # fmt: skip
    projects = list(project_qs)
    sessions = {
        s.pk: s
        for s in session_qs.select_related("architect", "change_office_snapshot").order_by("executed_date", "seq")
    }
    rows: dict[Any, list[Row]] = defaultdict(list)
    for a in ControlAssessment.objects.filter(session__in=list(sessions)).select_related(
        "project_control__definition__key"
    ):
        d = a.project_control.definition
        rows[a.session_id].append(Row(d.key.code, d.scope, d.priority, a.outcome, a.due_date, d.title))
    by_project: dict[Any, list[SessionData]] = defaultdict(list)
    for s in sessions.values():
        office = s.change_office_snapshot
        by_project[s.project_id].append(
            SessionData(
                s.seq,
                s.executed_date,
                s.architect_id,
                (s.architect.get_full_name() or s.architect.username) if s.architect else "",
                office.pk if office else None,
                office.name if office else "",
                tuple(sorted(rows[s.pk], key=lambda r: r.code)),
                s.pk,
            )
        )
    debts: dict[Any, list[DebtData]] = defaultdict(list)
    for d in debt_qs:
        debts[d.project_id].append(
            DebtData(
                d.control_key.code, _local_date(d.created_at), _local_date(d.closed_at),
                d.owner_id is not None, d.due_date, d.external_id,
                d.owner.full_name if d.owner else "", d.description,
            )
        )  # fmt: skip
    return [
        ProjectData(
            id=p.pk, code=p.code, name=p.name, status=p.status,
            office_id=p.change_office_id, office_name=p.change_office.name if p.change_office else "",
            owner_id=p.owner_id, owner_name=(p.owner.get_full_name() or p.owner.username) if p.owner else "",
            pm_name=p.pm.full_name if p.pm else "", golive=p.golive_planned_date,
            sessions=sorted(by_project.get(p.pk, []), key=lambda s: (s.date, s.seq)),
            debts=debts.get(p.pk, []), orm=p, orm_sessions=list(p.sessions.all()),
        )
        for p in projects
    ]  # fmt: skip


def load_board(project_ids: Iterable[Any] | None = None) -> list[BoardData]:
    qs = BoardDecision.objects.select_related("control_key")
    if project_ids is not None:
        qs = qs.filter(project_id__in=list(project_ids))
    return [
        BoardData(b.project_id, b.control_key.code, b.status, _local_date(b.created_at), b.decision_date, b.reference)
        for b in qs
    ]


# ── Formule pure ───────────────────────────────────────────────────────────


def rows_iaa(rows: Sequence[Row]) -> Decimal | None:
    """IAA = Conformi / (esiti − N.A.) come rapporto 0..1; None senza esiti applicabili."""
    applicable = [r for r in rows if r.outcome != NA]
    if not applicable:
        return None
    return Decimal(sum(r.outcome == OK for r in applicable)) / Decimal(len(applicable))


def rows_iaa_weighted(rows: Sequence[Row], params: KpiParams) -> Decimal | None:
    """IAA ponderato = Σ w·[Conforme] / Σ w sugli applicabili."""
    applicable = [r for r in rows if r.outcome != NA]
    if not applicable:
        return None
    total = sum((params.weight(r.priority) for r in applicable), Decimal(0))
    return sum((params.weight(r.priority) for r in applicable if r.outcome == OK), Decimal(0)) / total


def rows_completeness(rows: Sequence[Row]) -> Decimal | None:
    """Esiti ≠ Da revisionare / esiti (Q4)."""
    return Decimal(sum(r.outcome != DR for r in rows)) / Decimal(len(rows)) if rows else None


def mean(values: Iterable[Decimal | None]) -> Decimal | None:
    present = [v for v in values if v is not None]
    return sum(present, Decimal(0)) / Decimal(len(present)) if present else None


def counts(rows: Sequence[Row]) -> dict[str, int]:
    result = dict.fromkeys(Outcome.values, 0)
    for r in rows:
        result[r.outcome] += 1
    return result


def blocking_open(rows: Sequence[Row]) -> dict[str, Any]:
    """A2: BLOCCANTI con esito ≠ Conforme/N.A. = Non conformi + Da revisionare (distinti)."""
    items = [r for r in rows if r.priority == BLOCCANTE and r.outcome in (NC, DR)]
    return {
        "total": len(items),
        "non_conformi": sum(r.outcome == NC for r in items),
        "da_revisionare": sum(r.outcome == DR for r in items),
        "controls": [{"code": r.code, "outcome": r.outcome} for r in items],
    }


# ── Vista di progetto a una data ───────────────────────────────────────────


@dataclass
class View:
    """Snapshot di un progetto a `as_of`: ultima sessione ≤ as_of, esiti già ristretti da Ambito/Priorità."""

    project: ProjectData
    session: SessionData | None
    rows: tuple[Row, ...]
    office_id: Any
    office_name: str
    architect_id: Any
    architect_name: str

    @property
    def iaa(self) -> Decimal | None:
        return rows_iaa(self.rows)


def last_session_at(project: ProjectData, as_of: dt.date) -> SessionData | None:
    eligible = [s for s in project.sessions if s.date <= as_of]
    return eligible[-1] if eligible else None  # ordinate per (data, seq)


def view_at(project: ProjectData, as_of: dt.date, filters: Filters) -> View | None:
    """Vista del progetto a `as_of`, o None se non passa i filtri Stato/Ufficio/Architetto."""
    if project.status not in filters.statuses:
        return None
    session = last_session_at(project, as_of)
    office_id = session.office_id if session and session.office_id is not None else project.office_id
    office_name = session.office_name if session and session.office_id is not None else project.office_name
    architect_id = session.architect_id if session and session.architect_id is not None else project.owner_id
    architect_name = (
        session.architect_name if session and session.architect_id is not None else project.owner_name
    )
    if filters.offices and office_id not in filters.offices:
        return None
    if filters.architects and architect_id not in filters.architects:
        return None
    rows = tuple(
        r
        for r in (session.rows if session else ())
        if (not filters.scopes or r.scope in filters.scopes)
        and (not filters.priorities or r.priority in filters.priorities)
    )
    return View(project, session, rows, office_id, office_name or "(senza ufficio)", architect_id, architect_name)


def perimeter(portfolio: Iterable[ProjectData], as_of: dt.date, filters: Filters) -> list[View]:
    return [v for p in portfolio if (v := view_at(p, as_of, filters)) is not None]


# ── Indici aggregati ───────────────────────────────────────────────────────


def iaa_banca(views: Sequence[View]) -> Decimal | None:
    """Media semplice degli IAA di progetto (come Power BI)."""
    return mean(v.iaa for v in views)


def iaa_pooled(views: Sequence[View]) -> Decimal | None:
    """Alternativa «pooled»: conformi totali / applicabili totali (solo in tooltip)."""
    rows = [r for v in views for r in v.rows]
    return rows_iaa(rows)


def iaa_group(views: Sequence[View], key: str) -> list[dict[str, Any]]:
    """IAA medio per Ufficio (`office`) o Architetto (`architect`)."""
    groups: dict[Any, list[View]] = defaultdict(list)
    for v in views:
        groups[(getattr(v, f"{key}_id"), getattr(v, f"{key}_name"))].append(v)
    return sorted(
        (
            {"id": gid, "name": name, "projects": len(vs), "iaa": iaa_banca(vs)}
            for (gid, name), vs in groups.items()
        ),
        key=lambda g: g["name"],
    )


def iaa_by_scope(portfolio: Iterable[ProjectData], as_of: dt.date, filters: Filters) -> dict[str, Decimal | None]:
    """IAA banca ristretto a ciascun ambito (media dei progetti con controlli applicabili nell'ambito)."""
    result: dict[str, Decimal | None] = {}
    for scope in ControlDefinition.Scope.values:
        if filters.scopes and scope not in filters.scopes:
            continue
        narrowed = Filters(filters.statuses, filters.offices, filters.architects, frozenset({scope}), filters.priorities)
        result[scope] = iaa_banca(perimeter(portfolio, as_of, narrowed))
    return result


# ── Trend as-of ────────────────────────────────────────────────────────────


def trend_dates(start: dt.date, end: dt.date) -> list[dt.date]:
    """Date del trend: settimanali fino a 6 mesi (183 gg), mensili (fine mese) oltre; l'ultima è sempre `end`."""
    if end < start:
        return []
    if (end - start).days <= 183:
        out, d = [], end
        while d >= start:
            out.append(d)
            d -= dt.timedelta(days=7)
        return sorted(out)
    out, d = [], start
    while d <= end:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)  # primo del mese successivo
        month_end = nxt - dt.timedelta(days=1)
        if month_end < end:
            out.append(month_end)
        d = nxt
    return [x for x in out if x >= start] + [end]


def trend(
    portfolio: Sequence[ProjectData], start: dt.date, end: dt.date, filters: Filters
) -> list[dict[str, Any]]:
    """IAA banca as-of(d) e per ambito: ultima sessione ≤ d, solo progetti già avviati a d (≥1 sessione ≤ d)."""
    points = []
    for d in trend_dates(start, end):
        started = [v for v in perimeter(portfolio, d, filters) if v.session is not None]
        points.append(
            {
                "date": d,
                "projects": len(started),
                "iaa": iaa_banca(started),
                "scopes": iaa_by_scope(portfolio, d, filters),
            }
        )
    return points


def iaa_delta_pp(portfolio: Sequence[ProjectData], as_of: dt.date, filters: Filters, days: int = 30) -> Decimal | None:
    """Variazione dell'IAA banca in punti percentuali rispetto a `days` giorni prima (A10)."""
    now = iaa_banca(perimeter(portfolio, as_of, filters))
    before = iaa_banca(perimeter(portfolio, as_of - dt.timedelta(days=days), filters))
    return None if now is None or before is None else (now - before) * HUNDRED


# ── Readiness, copertura, aging ────────────────────────────────────────────


def debt_open_at(debt: DebtData, as_of: dt.date) -> bool:
    return debt.created <= as_of and (debt.closed is None or debt.closed > as_of)


def _covered_by_debt(project: ProjectData, row: Row, as_of: dt.date) -> bool:
    """Un esito aperto è «coperto» da un debito aperto con owner e scadenza, o da una data di rientro."""
    if row.due_date:
        return True
    return any(
        d.control == row.code and debt_open_at(d, as_of) and d.owner_ok and d.due_date for d in project.debts
    )


def readiness(view: View, as_of: dt.date, params: KpiParams) -> dict[str, Any]:
    """Semaforo go-live (A3): il go-live mancante non produce ROSSO ma ARANCIONE «go-live mancante»."""
    p = view.project
    reasons: list[str] = []
    blocking = blocking_open(view.rows)
    nb_uncovered = [
        r for r in view.rows
        if r.priority != BLOCCANTE and r.outcome in (NC, DR) and not _covered_by_debt(p, r, as_of)
    ]  # fmt: skip
    state = VERDE
    if view.session is None:
        state = ARANCIONE
        reasons.append("nessuna sessione eseguita")
    if blocking["total"]:
        if p.golive is None:
            state = max_state(state, ARANCIONE)
            reasons.append("go-live mancante")
        elif p.golive <= as_of + dt.timedelta(days=params.readiness_days):
            state = ROSSO
            reasons.append("bloccanti aperti con go-live entro la soglia o passato")
        else:
            state = max_state(state, ARANCIONE)
            reasons.append("bloccanti aperti, go-live oltre la soglia")
    if nb_uncovered:
        state = max_state(state, ARANCIONE)
        reasons.append("non bloccanti aperti senza debito")
    if p.status == Project.Status.ATTIVO:
        nxt = session_domain.compute_next_verification(
            p.orm, [s for s in p.orm_sessions if s.status != "ESEGUITA" or s.executed_date <= as_of], as_of
        )
        if nxt.state in (session_domain.NEXT_MISSING, session_domain.NEXT_OVERDUE):
            state = max_state(state, ARANCIONE)
            reasons.append("prossima verifica mancante o scaduta")
    return {"state": state, "reasons": reasons, "golive_missing": p.golive is None}


def max_state(a: str, b: str) -> str:
    order = {VERDE: 0, ARANCIONE: 1, ROSSO: 2}
    return a if order[a] >= order[b] else b


def coverage(views: Sequence[View], as_of: dt.date, params: KpiParams) -> dict[str, Any]:
    """A11: progetti ATTIVI con sessione eseguita negli ultimi N giorni (inclusivo) / progetti ATTIVI."""
    active = [v for v in views if v.project.status == Project.Status.ATTIVO]
    covered = [
        v for v in active
        if v.session is not None and (as_of - v.session.date).days <= params.coverage_days
    ]  # fmt: skip
    without_next = [
        v.project.code
        for v in active
        if session_domain.compute_next_verification(
            v.project.orm, [s for s in v.project.orm_sessions if s.status != "ESEGUITA" or s.executed_date <= as_of], as_of
        ).state
        in (session_domain.NEXT_MISSING, session_domain.NEXT_OVERDUE)
    ]
    return {
        "covered": len(covered),
        "total": len(active),
        "pct": (Decimal(len(covered)) / Decimal(len(active)) * HUNDRED) if active else None,
        "without_next_verification": without_next,
    }


def aging_episodes(project: ProjectData, as_of: dt.date) -> list[dict[str, Any]]:
    """A4: un episodio nasce da un Non conforme e si chiude alla prima sessione successiva Conforme/N.A.

    «Da revisionare» non apre né chiude; una ricaduta apre un nuovo episodio; l'episodio aperto
    dura fino a `as_of`.
    """
    sessions = [s for s in project.sessions if s.date <= as_of]
    open_since: dict[str, dt.date] = {}
    episodes: list[dict[str, Any]] = []
    for s in sessions:
        for r in s.rows:
            if r.outcome == NC and r.code not in open_since:
                open_since[r.code] = s.date
            elif r.outcome in (OK, NA) and r.code in open_since:
                start = open_since.pop(r.code)
                episodes.append(
                    {"project": project.code, "control": r.code, "start": start, "end": s.date, "days": (s.date - start).days, "open": False}
                )  # fmt: skip
    for code, start in open_since.items():
        episodes.append(
            {"project": project.code, "control": code, "start": start, "end": None, "days": (as_of - start).days, "open": True}
        )  # fmt: skip
    return episodes


def aging(views: Sequence[View], as_of: dt.date) -> dict[str, Any]:
    episodes = [e for v in views for e in aging_episodes(v.project, as_of)]
    days = [e["days"] for e in episodes]
    return {
        "episodes": len(episodes),
        "open": sum(e["open"] for e in episodes),
        "closed": sum(not e["open"] for e in episodes),
        "mean_days": Decimal(sum(days)) / Decimal(len(days)) if days else None,
        "median_days": Decimal(str(median(days))) if days else None,
        "open_list": sorted((e for e in episodes if e["open"]), key=lambda e: -e["days"]),
    }


# ── Controlli critici e heatmap ────────────────────────────────────────────


def critical_controls(views: Sequence[View]) -> list[dict[str, Any]]:
    """A5: criticità = (Non conforme + Da revisionare) / progetti con il controllo applicabile (N.A. esclusi)."""
    stats: dict[str, dict[str, Any]] = {}
    for v in views:
        for r in v.rows:
            s = stats.setdefault(
                r.code, {"code": r.code, "title": r.title, "priority": r.priority, "scope": r.scope, "applicable": 0, "non_conformi": 0, "da_revisionare": 0, "not_applicable": 0}
            )  # fmt: skip
            if r.outcome == NA:
                s["not_applicable"] += 1
                continue
            s["applicable"] += 1
            s["non_conformi"] += r.outcome == NC
            s["da_revisionare"] += r.outcome == DR
    out = []
    for s in stats.values():
        s["critical"] = s["non_conformi"] + s["da_revisionare"]
        s["critical_pct"] = Decimal(s["critical"]) / Decimal(s["applicable"]) * HUNDRED if s["applicable"] else None
        s["projects"] = s["applicable"] + s["not_applicable"]
        out.append(s)
    return sorted(out, key=lambda s: (-(s["critical_pct"] or Decimal(-1)), -s["critical"], s["code"]))


def heatmap(views: Sequence[View]) -> dict[str, Any]:
    """Controlli × progetti: ultimo esito per cella."""
    projects = [v for v in views if v.session is not None]
    codes = sorted({r.code for v in projects for r in v.rows})
    cells = {v.project.code: {r.code: r.outcome for r in v.rows} for v in projects}
    return {
        "projects": [v.project.code for v in projects],
        "controls": codes,
        "cells": cells,
        # drill-down: da una cella alla sessione e al progetto
        "sessions": {v.project.code: v.session.id for v in projects if v.session},
        "project_ids": {v.project.code: v.project.id for v in projects},
        "titles": {r.code: r.title for v in projects for r in v.rows},
    }


def blocking_detail(views: Sequence[View]) -> list[dict[str, Any]]:
    """Drill-down dei BLOCCANTI aperti: un elemento per progetto e controllo (NC e DR distinti)."""
    return [
        {"project_id": v.project.id, "project": v.project.code, "name": v.project.name, **c}
        for v in views
        for c in blocking_open(v.rows)["controls"]
    ]


def filter_options(portfolio: Sequence[ProjectData], as_of: dt.date) -> dict[str, list[dict[str, Any]]]:
    """Valori selezionabili nei filtri Ufficio/Architetto (su tutti gli stati, senza altre restrizioni)."""
    everything = Filters(statuses=frozenset(Project.Status.values))
    offices: dict[Any, str] = {}
    architects: dict[Any, str] = {}
    for v in perimeter(portfolio, as_of, everything):
        if v.office_id is not None:
            offices[v.office_id] = v.office_name
        if v.architect_id is not None:
            architects[v.architect_id] = v.architect_name
    as_list = lambda d: sorted(({"id": k, "name": n} for k, n in d.items()), key=lambda x: x["name"])  # noqa: E731
    return {"offices": as_list(offices), "architects": as_list(architects)}


def blocking_by_group(views: Sequence[View], key: str) -> dict[Any, dict[str, int]]:
    """BLOCCANTI aperti (totale, NC, DR) per Ufficio (`office`) o Architetto (`architect`): somma di `blocking_open`."""
    out: dict[Any, dict[str, int]] = {}
    for v in views:
        b = blocking_open(v.rows)
        g = out.setdefault(getattr(v, f"{key}_id"), {"total": 0, "non_conformi": 0, "da_revisionare": 0})
        for name in g:
            g[name] += b[name]
    return out


def without_golive(views: Sequence[View]) -> list[dict[str, Any]]:
    """Progetti del perimetro senza go-live pianificato (A3: segnalati ma mai ROSSI)."""
    return sorted(
        (
            {"project_id": v.project.id, "project": v.project.code, "name": v.project.name, "status": v.project.status}
            for v in views
            if v.project.golive is None
        ),
        key=lambda r: r["project"],
    )


def debts_open_detail(portfolio: Sequence[ProjectData], as_of: dt.date) -> list[dict[str, Any]]:
    """Elenco dei debiti aperti a `as_of` (stessa regola di `debts_board`); «scaduto» = scadenza < as_of."""
    rows = []
    for p in portfolio:
        for d in p.debts:
            if debt_open_at(d, as_of):
                rows.append(
                    {
                        "project_id": p.id, "project": p.code, "name": p.name, "control": d.control,
                        "external_id": d.external_id, "owner": d.owner_name, "description": d.description,
                        "due_date": d.due_date, "overdue": bool(d.due_date and d.due_date < as_of),
                    }
                )  # fmt: skip
    return sorted(rows, key=lambda r: (r["due_date"] is None, r["due_date"] or dt.date.max, r["project"], r["control"]))


def board_pending_detail(portfolio: Sequence[ProjectData], board: Sequence[BoardData]) -> list[dict[str, Any]]:
    """Escalation al Board ancora IN_ATTESA (stato corrente: lo storico del Board non è ricostruibile, IL-038)."""
    by_id = {p.id: p for p in portfolio}
    return sorted(
        (
            {"project_id": b.project_id, "project": by_id[b.project_id].code, "name": by_id[b.project_id].name,
             "control": b.control, "since": b.created}
            for b in board
            if b.project_id in by_id and b.status == BoardDecision.Status.IN_ATTESA
        ),
        key=lambda r: (r["project"], r["control"]),
    )  # fmt: skip


# ── Effort, debiti e Board ─────────────────────────────────────────────────


def effort(
    portfolio: Sequence[ProjectData], views: Sequence[View], start: dt.date, end: dt.date
) -> list[dict[str, Any]]:
    """A12: per architetto della sessione. È carico/presidio, non una valutazione delle persone."""
    in_scope = {v.project.id for v in views}
    stats: dict[Any, dict[str, Any]] = {}
    for p in portfolio:
        if p.id not in in_scope:
            continue
        for s in p.sessions:
            if start <= s.date <= end:
                a = stats.setdefault(
                    s.architect_id,
                    {"id": s.architect_id, "name": s.architect_name or "n.d.", "sessions": 0, "projects": set(), "owned": 0},
                )  # fmt: skip
                a["sessions"] += 1
                a["projects"].add(p.id)
    for v in views:
        if v.project.status == Project.Status.ATTIVO and v.project.owner_id is not None:
            a = stats.setdefault(
                v.project.owner_id,
                {"id": v.project.owner_id, "name": v.project.owner_name or "n.d.", "sessions": 0, "projects": set(), "owned": 0},
            )  # fmt: skip
            a["owned"] += 1
    return sorted(
        ({**a, "projects": len(a["projects"])} for a in stats.values()), key=lambda a: (-a["sessions"], a["name"])
    )


def debts_board(
    portfolio: Sequence[ProjectData], board: Sequence[BoardData], as_of: dt.date, start: dt.date, end: dt.date
) -> dict[str, Any]:
    """A13: debiti aperti/scaduti a `as_of`, creati e chiusi in [start, end]; Board: stato corrente."""
    debts = [d for p in portfolio for d in p.debts]
    ids = {p.id for p in portfolio}
    board_counts = dict.fromkeys(BoardDecision.Status.values, 0)
    for b in board:
        if b.project_id in ids:
            board_counts[b.status] += 1
    open_now = [d for d in debts if debt_open_at(d, as_of)]
    return {
        "open": len(open_now),
        "overdue": sum(1 for d in open_now if d.due_date and d.due_date < as_of),
        "created": sum(start <= d.created <= end for d in debts),
        "closed": sum(d.closed is not None and start <= d.closed <= end for d in debts),
        "board": board_counts,
    }


# ── Cruscotto ──────────────────────────────────────────────────────────────


def compute_dashboard(
    portfolio: Sequence[ProjectData],
    *,
    as_of: dt.date,
    date_from: dt.date,
    filters: Filters | None = None,
    params: KpiParams | None = None,
    board: Sequence[BoardData] = (),
) -> dict[str, Any]:
    """Tutti i KPI del cruscotto a `as_of` (= `to`); `date_from` serve solo a trend, effort e flussi."""
    filters = filters or Filters()
    params = params or KpiParams()
    views = perimeter(portfolio, as_of, filters)
    with_data = [v for v in views if v.session is not None]
    ready = {v.project.id: readiness(v, as_of, params) for v in views}
    blocking = [blocking_open(v.rows) for v in views]
    in_perimeter = [v.project for v in views]
    flows = debts_board(in_perimeter, board, as_of, date_from, as_of)
    ranking = []
    for v in views:
        last = v.session
        nxt = session_domain.compute_next_verification(
            v.project.orm, [s for s in v.project.orm_sessions if s.status != "ESEGUITA" or s.executed_date <= as_of], as_of
        )
        b = blocking_open(v.rows)
        ranking.append(
            {
                "id": v.project.id, "code": v.project.code, "name": v.project.name, "status": v.project.status,
                "office": v.office_name, "architect": v.architect_name, "pm": v.project.pm_name,
                "golive": v.project.golive, "readiness": ready[v.project.id],
                "ricicli": len([s for s in v.project.sessions if s.date <= as_of]),
                "last_date": last.date if last else None, "next_date": nxt.date, "next_state": nxt.state,
                "iaa": v.iaa, "iaa_weighted": rows_iaa_weighted(v.rows, params),
                "completeness": rows_completeness(v.rows), "blocking_open": b["total"],
                "blocking_non_conformi": b["non_conformi"],
            }
        )  # fmt: skip
    return {
        "as_of": as_of,
        "from": date_from,
        "cards": {
            "iaa_banca": {
                "value": iaa_banca(views), "pooled": iaa_pooled(views), "delta_pp": iaa_delta_pp(portfolio, as_of, filters),
                "projects_with_iaa": sum(v.iaa is not None for v in views),
            },
            "iaa_weighted_banca": mean(rows_iaa_weighted(v.rows, params) for v in views),
            "completeness_banca": mean(rows_completeness(v.rows) for v in views),
            "projects": {"total": len(views), "without_sessions": len(views) - len(with_data)},
            "blocking": {
                "total": sum(b["total"] for b in blocking),
                "non_conformi": sum(b["non_conformi"] for b in blocking),
                "da_revisionare": sum(b["da_revisionare"] for b in blocking),
                "projects": sum(1 for b in blocking if b["total"]),
            },
            "at_risk": {
                "red": sum(r["state"] == ROSSO for r in ready.values()),
                "orange": sum(r["state"] == ARANCIONE for r in ready.values()),
                "green": sum(r["state"] == VERDE for r in ready.values()),
                "without_golive": sum(r["golive_missing"] for r in ready.values()),
                "projects": len(views),
            },
            "debts": {"open": flows["open"], "overdue": flows["overdue"]},
            "coverage": coverage(views, as_of, params),
        },
        "trend": trend(portfolio, date_from, as_of, filters),
        "by_office": iaa_group(with_data, "office"),
        "by_architect": iaa_group(with_data, "architect"),
        "by_scope": iaa_by_scope(portfolio, as_of, filters),
        "ranking": sorted(ranking, key=lambda r: (r["iaa"] is None, r["iaa"] or Decimal(0), r["code"])),
        "critical_controls": critical_controls(with_data),
        "blocking_detail": blocking_detail(views),
        "heatmap": heatmap(with_data),
        "aging": aging(views, as_of),
        "effort": effort(portfolio, views, date_from, as_of),
        "debts_board": flows,
    }
