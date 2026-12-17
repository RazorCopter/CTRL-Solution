"""Sessioni di verifica: pianifica → esegui, copia-avanti degli esiti, prossima verifica.

Regole implementate (Discovery §5.3):

* **R1** una sessione futura non può essere eseguita (la data di esecuzione è ≤ oggi);
* **R2** una nuova sessione nasce come *copia-avanti* degli esiti dell'ultima eseguita;
  `changed_vs_previous` si ricalcola a ogni salvataggio confrontando l'esito con quello della
  sessione di partenza (`copied_from`);
* **R3** un progetto ATTIVO ha sempre una prossima verifica (sessione PIANIFICATA con data ≥ oggi,
  oppure `next_verification_date` ≥ oggi dell'ultima eseguita). Eseguire una sessione senza
  indicare la prossima verifica è un errore, così come annullare l'ultima verifica pianificata;
* **R7** «Non applicabile» richiede sempre una motivazione (nota).

IL-012: ogni scrittura da qui segna il progetto come `managed_in_app`: da quel momento il
re-import dell'Excel non lo aggiorna più.

Il modulo non conosce HTTP: solleva `RuleViolation` (400) / `StaleResource` (409) di `core`.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.utils import timezone

from assessments.models import ControlAssessment, Outcome, VerificationSession
from core.exceptions import RuleViolation, StaleResource
from core.models import AdminAuditEvent
from domain import governance
from projects.models import Project, ProjectControl

Status = VerificationSession.Status

# Stati di «prossima verifica» (R3), esposti in API e usati dall'alert copertura (M3).
NEXT_OK = "OK"
NEXT_OVERDUE = "SCADUTA"
NEXT_MISSING = "MANCANTE"
NEXT_NOT_REQUIRED = "NON_RICHIESTA"


@dataclass(frozen=True)
class NextVerification:
    date: dt.date | None
    state: str


def today() -> dt.date:
    return timezone.localdate()


# ── IL-012 ─────────────────────────────────────────────────────────────────


def mark_managed(project: Project) -> None:
    """Segna il progetto come gestito in app (una sola volta, senza toccare `version`)."""
    if project.managed_in_app:
        return
    Project.objects.filter(pk=project.pk).update(managed_in_app=True)
    project.managed_in_app = True
    AdminAuditEvent.record(
        "project.managed_in_app",
        "Project",
        project.pk,
        project.code,
        {"reason": "prima modifica da interfaccia (IL-012)"},
    )


# ── R3: prossima verifica ──────────────────────────────────────────────────


def compute_next_verification(
    project: Project,
    sessions: Iterable[VerificationSession],
    on: dt.date | None = None,
    *,
    required: bool | None = None,
) -> NextVerification:
    """Pura (nessuna query): lavora sulle sessioni passate, anche pre-caricate con prefetch.

    `required` (default: il progetto è ATTIVO) dice se la prossima verifica è obbligatoria;
    in caso contrario lo stato è NON_RICHIESTA ma la data, se nota, viene comunque restituita.
    """
    on = on or today()
    if required is None:
        required = project.status == Project.Status.ATTIVO
    live = [s for s in sessions if s.status != Status.ANNULLATA]
    planned_dates = [s.planned_date for s in live if s.status == Status.PIANIFICATA and s.planned_date]
    executed = sorted(
        (s for s in live if s.status == Status.ESEGUITA and s.executed_date),
        key=lambda s: (s.executed_date, s.seq),
    )
    future = sorted(d for d in planned_dates if d >= on)
    date: dt.date | None
    if future:
        date, state = future[0], NEXT_OK
    elif executed and executed[-1].next_verification_date and executed[-1].next_verification_date >= on:
        date, state = executed[-1].next_verification_date, NEXT_OK
    elif planned_dates:
        date, state = max(planned_dates), NEXT_OVERDUE
    else:
        date, state = None, NEXT_MISSING
    return NextVerification(date, state if required else NEXT_NOT_REQUIRED)


def next_verification(project: Project, on: dt.date | None = None) -> NextVerification:
    return compute_next_verification(project, project.sessions.all(), on)


def ensure_next_verification(
    project: Project,
    *,
    exclude: VerificationSession | None = None,
    on: dt.date | None = None,
    required: bool | None = None,
) -> None:
    """R3: solleva se un progetto ATTIVO resterebbe senza prossima verifica."""
    sessions = [s for s in project.sessions.all() if exclude is None or s.pk != exclude.pk]
    result = compute_next_verification(project, sessions, on, required=required)
    if result.state in (NEXT_OVERDUE, NEXT_MISSING):
        raise RuleViolation(
            "R3",
            "Un progetto attivo deve avere una prossima verifica pianificata nel futuro (R3).",
            field="next_verification_date",
        )

# ── Lettura ────────────────────────────────────────────────────────────────


def last_executed(project: Project) -> VerificationSession | None:
    return (
        VerificationSession.objects.filter(project=project, status=Status.ESEGUITA)
        .order_by("-executed_date", "-seq")
        .first()
    )


def baseline_outcomes(session: VerificationSession) -> dict[Any, str]:
    """Esiti della sessione di partenza (`copied_from`), per project_control."""
    if session.copied_from_id is None:
        return {}
    return dict(
        ControlAssessment.objects.filter(session_id=session.copied_from_id).values_list(
            "project_control_id", "outcome"
        )
    )


def is_changed(previous: str | None, current: str) -> bool:
    """R2: «cambiato» = esiste un esito di partenza e l'esito attuale è diverso."""
    return previous is not None and previous != current


# ── Pianificazione con copia-avanti (R2) ───────────────────────────────────


def _seed_assessment(
    session: VerificationSession, control: ProjectControl, previous: ControlAssessment | None
) -> ControlAssessment:
    if not control.applicable:
        return ControlAssessment(
            session=session,
            project_control=control,
            outcome=Outcome.NON_APPLICABILE,
            note=control.na_reason,  # R7: il motivo del censimento diventa la nota
        )
    if previous is None:
        return ControlAssessment(
            session=session, project_control=control, outcome=Outcome.DA_REVISIONARE
        )
    return ControlAssessment(
        session=session,
        project_control=control,
        outcome=previous.outcome,
        note=previous.note,
        action_owner=previous.action_owner,
        due_date=previous.due_date,
        technical_debt=previous.technical_debt,
        board_escalation=previous.board_escalation,
        changed_vs_previous=False,
    )


@transaction.atomic
def plan_session(
    project: Project,
    planned_date: dt.date | None,
    *,
    architect: Any | None = None,
    base: VerificationSession | None = None,
    on: dt.date | None = None,
) -> VerificationSession:
    """Crea una sessione PIANIFICATA con gli esiti copiati dall'ultima eseguita (R2)."""
    on = on or today()
    project = Project.objects.select_for_update().get(pk=project.pk)  # serializza le pianificazioni
    if project.status in (Project.Status.CHIUSO, Project.Status.IN_CHIUSURA):
        raise RuleViolation("R5", "Il progetto è in chiusura o chiuso: non si possono pianificare sessioni.")
    if planned_date is None:
        raise RuleViolation(
            "R3", "La data della verifica è obbligatoria.", field="planned_date"
        )
    if planned_date < on:
        raise RuleViolation(
            "R3",
            "La verifica pianificata non può avere una data passata (R3).",
            field="planned_date",
        )
    if project.sessions.filter(status=Status.PIANIFICATA).exists():
        raise RuleViolation(
            "R2",
            "Esiste già una sessione pianificata: eseguila o annullala prima di pianificarne un'altra.",
            field="planned_date",
        )
    base = base or last_executed(project)
    seq = (project.sessions.order_by("-seq").values_list("seq", flat=True).first() or 0) + 1
    session = VerificationSession.objects.create(
        project=project,
        seq=seq,
        status=Status.PIANIFICATA,
        planned_date=planned_date,
        architect=architect or project.owner,
        pm_snapshot=project.pm,
        change_office_snapshot=project.change_office,
        copied_from=base,
    )
    previous_by_control = (
        {a.project_control_id: a for a in base.assessments.select_related("action_owner")} if base else {}
    )
    controls = list(
        ProjectControl.objects.filter(project=project).select_related("definition").order_by(
            "definition__sort_order"
        )
    )
    ControlAssessment.objects.bulk_create(
        [_seed_assessment(session, c, previous_by_control.get(c.pk)) for c in controls]
    )
    mark_managed(project)
    AdminAuditEvent.record(
        "session.planned",
        "VerificationSession",
        session.pk,
        str(session),
        {"planned_date": planned_date.isoformat(), "copied_from": base.seq if base else None},
    )
    return session


@transaction.atomic
def plan_or_reschedule(
    project: Project, planned_date: dt.date | None, *, on: dt.date | None = None
) -> VerificationSession:
    """IL-024: porta un progetto senza prossima verifica a averne una (R3).

    Senza sessione aperta ne pianifica una (copia-avanti); con una sessione pianificata ormai
    scaduta la riprogramma. Un progetto che ha già una prossima verifica valida non si tocca.
    """
    on = on or today()
    if planned_date is None:
        raise RuleViolation("R3", "La data della verifica è obbligatoria.", field="planned_date")
    if next_verification(project, on).state not in (NEXT_MISSING, NEXT_OVERDUE):
        raise RuleViolation("R3", "Il progetto ha già una prossima verifica valida.", field="planned_date")
    open_session = project.sessions.filter(status=Status.PIANIFICATA).first()
    if open_session is None:
        return plan_session(project, planned_date, on=on)
    return update_session(open_session, planned_date=planned_date, on=on)


# ── Salvataggio esiti (R2 + R7) ────────────────────────────────────────────

EDITABLE_FIELDS = ("outcome", "note", "action_owner", "due_date")


def _require_open(session: VerificationSession) -> None:
    if session.project.status == Project.Status.CHIUSO:
        raise RuleViolation("R5", "Il progetto è chiuso: le sessioni non si modificano.")
    if session.status != Status.PIANIFICATA:
        raise RuleViolation(
            "R1",
            "Solo una sessione pianificata è modificabile: le sessioni eseguite sono storicizzate.",
        )


@transaction.atomic
def save_assessments(
    session: VerificationSession, items: Iterable[Mapping[str, Any]]
) -> list[ControlAssessment]:
    """Applica una bozza di esiti. Ogni item: `id`, `expected_version` + campi modificati."""
    session = VerificationSession.objects.select_for_update().get(pk=session.pk)
    _require_open(session)
    baseline = baseline_outcomes(session)
    by_id = {
        str(a.pk): a
        for a in ControlAssessment.objects.select_for_update()
        .filter(session=session)
        .select_related("project_control__definition__key")
    }
    saved: list[ControlAssessment] = []
    for item in items:
        assessment = by_id.get(str(item["id"]))
        if assessment is None:
            raise RuleViolation("R2", "Esito non appartenente alla sessione.", field="items")
        expected = item.get("expected_version")
        if expected is not None and int(expected) != assessment.version:
            raise StaleResource(
                detail=(
                    f"{assessment.project_control.definition.key.code} è stato modificato da un "
                    "altro utente: ricarica la sessione e riprova."
                )
            )
        for name in EDITABLE_FIELDS:
            if name in item:
                setattr(assessment, name, item[name])
        code = assessment.project_control.definition.key.code
        if assessment.outcome == Outcome.NON_APPLICABILE and not (assessment.note or "").strip():
            raise RuleViolation(  # R7
                "R7",
                f"{code}: il motivo è obbligatorio per «Non applicabile» (R7).",
                field=f"note.{code}",
            )
        assessment.changed_vs_previous = is_changed(
            baseline.get(assessment.project_control_id), assessment.outcome
        )
        assessment.save()
        saved.append(assessment)
    mark_managed(session.project)
    return saved


@transaction.atomic
def update_session(
    session: VerificationSession,
    *,
    planned_date: dt.date | None = None,
    architect: Any | None = None,
    summary: str | None = None,
    lifecycle_phase: str | None = None,
    on: dt.date | None = None,
) -> VerificationSession:
    """Modifica i dati di una sessione pianificata (ripianificazione, architetto, riepilogo, fase)."""
    on = on or today()
    _require_open(session)
    if planned_date is not None:
        if planned_date < on:
            raise RuleViolation(
                "R3", "La verifica pianificata non può avere una data passata (R3).", field="planned_date"
            )
        session.planned_date = planned_date
    if architect is not None:
        session.architect = architect
    if summary is not None:
        session.summary = summary
    if lifecycle_phase is not None:
        session.lifecycle_phase = lifecycle_phase
    session.save()
    mark_managed(session.project)
    return session


# ── Esecuzione (R1, R3, R7) ────────────────────────────────────────────────


@transaction.atomic
def execute_session(
    session: VerificationSession,
    *,
    executed_date: dt.date | None,
    next_verification_date: dt.date | None = None,
    summary: str | None = None,
    on: dt.date | None = None,
) -> tuple[VerificationSession, VerificationSession | None]:
    """Segna la sessione come eseguita e pianifica la successiva (copia-avanti).

    Restituisce (sessione eseguita, prossima sessione pianificata o None).
    """
    on = on or today()
    session = VerificationSession.objects.select_for_update().select_related("project").get(pk=session.pk)
    _require_open(session)
    project = session.project

    if executed_date is None:
        raise RuleViolation("R1", "La data di esecuzione è obbligatoria.", field="executed_date")
    if executed_date > on:
        raise RuleViolation(  # R1
            "R1", "Una sessione con data futura non può essere eseguita (R1).", field="executed_date"
        )
    if project.status == Project.Status.ATTIVO:
        if next_verification_date is None:
            raise RuleViolation(  # R3
                "R3",
                "La data della prossima verifica è obbligatoria per un progetto attivo (R3).",
                field="next_verification_date",
            )
        if next_verification_date <= executed_date or next_verification_date < on:
            raise RuleViolation(
                "R3",
                "La prossima verifica deve essere successiva alla sessione e non passata (R3).",
                field="next_verification_date",
            )

    missing_reason = [
        a.project_control.definition.key.code
        for a in session.assessments.select_related("project_control__definition__key")
        if a.outcome == Outcome.NON_APPLICABILE and not a.note.strip()
    ]
    if missing_reason:
        raise RuleViolation(  # R7
            "R7",
            f"Motivo mancante per «Non applicabile»: {', '.join(missing_reason)} (R7).",
            field="assessments",
        )

    governance.ensure_r4(session)  # R4: debito o escalation Board per ogni non conforme

    session.status = Status.ESEGUITA
    session.executed_date = executed_date
    session.next_verification_date = next_verification_date
    session.pm_snapshot = project.pm
    session.change_office_snapshot = project.change_office
    session.architect = session.architect or project.owner
    if summary is not None:
        session.summary = summary
    session.save()
    mark_managed(project)
    AdminAuditEvent.record(
        "session.executed",
        "VerificationSession",
        session.pk,
        str(session),
        {
            "executed_date": executed_date.isoformat(),
            "next_verification_date": next_verification_date.isoformat()
            if next_verification_date
            else None,
        },
    )

    upcoming = None
    if project.status == Project.Status.ATTIVO and next_verification_date is not None:
        upcoming = plan_session(
            project, next_verification_date, architect=session.architect, base=session, on=on
        )
    return session, upcoming


@transaction.atomic
def cancel_session(session: VerificationSession, *, on: dt.date | None = None) -> VerificationSession:
    session = VerificationSession.objects.select_for_update().select_related("project").get(pk=session.pk)
    _require_open(session)
    ensure_next_verification(session.project, exclude=session, on=on)  # R3
    session.status = Status.ANNULLATA
    session.save()
    mark_managed(session.project)
    AdminAuditEvent.record("session.cancelled", "VerificationSession", session.pk, str(session))
    return session


# ── Stato del progetto ─────────────────────────────────────────────────────

ALLOWED_STATUS_CHANGES = {
    Project.Status.BOZZA: {Project.Status.ATTIVO},
    Project.Status.ATTIVO: {Project.Status.SOSPESO},
    Project.Status.SOSPESO: {Project.Status.ATTIVO},
}


def change_project_status(project: Project, new_status: str, *, on: dt.date | None = None) -> None:
    """Transizioni di M2a. IN_CHIUSURA / CHIUSO sono governate dalla chiusura (R5, M2b)."""
    if new_status == project.status:
        return
    if new_status not in ALLOWED_STATUS_CHANGES.get(project.status, set()):
        raise RuleViolation(
            "R5",
            "Transizione di stato non consentita da qui (la chiusura segue il flusso di chiusura).",
            field="status",
        )
    if new_status == Project.Status.ATTIVO:
        ensure_next_verification(project, on=on, required=True)  # R3: non si attiva senza prossima verifica
    project.status = new_status
