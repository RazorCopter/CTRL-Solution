"""Chiusura del progetto con checklist (Discovery §5.3 R5, §5.5-E).

Esiti, calcolati sull'ultima sessione eseguita (controlli applicabili = esito ≠ Non applicabile):

* **Certificato** — tutti i controlli applicabili Conformi (e nessun debito ancora aperto);
* **Chiuso con debiti** — nessun BLOCCANTE non conforme; i NON BLOCCANTI non conformi hanno
  tutti un debito tecnico aperto con owner e scadenza;
* **Chiuso con deroga Board** — esistono BLOCCANTI non conformi, tutti con decisione
  `APPROVATA_DEROGA` (e i NON BLOCCANTI non conformi hanno il debito).

Un esito «Da revisionare» impedisce la chiusura: serve prima una sessione che lo valuti.
DOC-01/DOC-02 non conformi a fine progetto → debito automatico *proposto* (si registra con
`doc_debts` alla richiesta). Il Lead approva (`closure.approve`); la richiesta passa il progetto
in IN_CHIUSURA, l'approvazione in CHIUSO (sola lettura) e annulla le sessioni ancora pianificate.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.db import transaction
from django.utils import timezone

from assessments.models import (
    BoardDecision,
    ControlAssessment,
    Outcome,
    ProjectClosure,
    TechnicalDebt,
    VerificationSession,
)
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import governance
from domain import sessions as sd
from lifecycle.models import ProjectPhaseTransition, StageGateEvaluation
from projects.models import LifecyclePhase, Project

Out = ProjectClosure.Outcome
DOC_CODES = ("DOC-01", "DOC-02")


def _item(key: str, label: str, ok: bool, detail: str = "") -> dict[str, Any]:
    return {"key": key, "label": label, "ok": ok, "detail": detail}


def _codes(rows: list[ControlAssessment]) -> str:
    return ", ".join(sorted(a.project_control.definition.key.code for a in rows))


def build_checklist(project: Project) -> dict[str, Any]:
    """Checklist R5 e esito proposto, ricalcolati sullo stato corrente."""
    session = sd.last_executed(project)
    if session is None:
        return {
            "session": None,
            "items": [_item("session", "Almeno una sessione eseguita", False, "Nessuna sessione eseguita.")],
            "blocking": ["Serve almeno una sessione eseguita."],
            "proposed_outcome": None,
            "proposed_debts": [],
            "warnings": [],
            "can_close": False,
        }
    rows = list(
        session.assessments.select_related(
            "project_control__definition__key", "technical_debt", "board_escalation"
        ).prefetch_related("evidences")
    )
    applicable = [a for a in rows if a.outcome != Outcome.NON_APPLICABILE]
    pending = [a for a in applicable if a.outcome == Outcome.DA_REVISIONARE]
    nonconforming = [a for a in applicable if a.outcome == Outcome.NON_CONFORME]
    blocking_nc = [a for a in nonconforming if a.project_control.definition.priority == "BLOCCANTE"]
    other_nc = [a for a in nonconforming if a.project_control.definition.priority != "BLOCCANTE"]

    unapproved = [
        a
        for a in blocking_nc
        if a.board_escalation is None or a.board_escalation.status != BoardDecision.Status.APPROVATA_DEROGA
    ]
    project_debts = {
        d.control_key_id: d
        for d in project.debts.filter(
            status="APERTO",
            origin_kind=TechnicalDebt.OriginKind.CONTROL,
            control_key__isnull=False,
        ).select_related("control_key")
        if governance.debt_is_valid(d)
    }  # un debito del progetto sul controllo vale anche se non è collegato all'esito
    no_debt = [
        a
        for a in other_nc
        if not (governance.debt_is_valid(a.technical_debt) or a.project_control.definition.key_id in project_debts)
    ]
    open_control_debts = project.debts.filter(
        status="APERTO", origin_kind=TechnicalDebt.OriginKind.CONTROL
    ).count()
    open_extended_debts = list(
        project.debts.filter(status="APERTO")
        .exclude(origin_kind=TechnicalDebt.OriginKind.CONTROL)
        .select_related("origin_adr", "origin_derogation", "owner")
    )

    items = [
        _item("session", f"Ultima sessione eseguita: #{session.seq}", True, str(session.executed_date)),
        _item(
            "pending",
            "Nessun controllo «Da revisionare»",
            not pending,
            f"Da valutare in una sessione: {_codes(pending)}." if pending else "",
        ),
        _item(
            "blocking",
            "Bloccanti non conformi con deroga Board approvata",
            not unapproved,
            (f"Senza deroga approvata: {_codes(unapproved)}." if unapproved else "")
            or (f"Deroga approvata: {_codes(blocking_nc)}." if blocking_nc else "Nessun bloccante non conforme."),
        ),
        _item(
            "debts",
            "Non bloccanti non conformi con debito tecnico (owner e scadenza)",
            not no_debt,
            (f"Senza debito: {_codes(no_debt)}." if no_debt else "")
            or (f"Debito registrato: {_codes(other_nc)}." if other_nc else "Nessun non bloccante non conforme."),
        ),
    ]
    proposed: str | None
    if blocking_nc:
        proposed = Out.CHIUSO_CON_DEROGA
    elif other_nc:
        proposed = Out.CHIUSO_CON_DEBITI
    elif open_extended_debts:
        # R14.b (Q7): debiti aperti da ADR/Deroga/Manuali bloccano CERTIFICATO e portano a CHIUSO_CON_DEBITI.
        proposed = Out.CHIUSO_CON_DEBITI
        invalid_ext = [d for d in open_extended_debts if not governance.debt_is_valid(d)]
        items.append(
            _item(
                "extended_debts",
                "Debiti tecnici estesi (ADR/Deroga/Manuali) con owner e scadenza (R14.b)",
                not invalid_ext,
                (
                    f"{len(invalid_ext)} debiti estesi senza owner o scadenza."
                    if invalid_ext
                    else f"{len(open_extended_debts)} debiti estesi aperti: chiusura con debiti."
                ),
            )
        )
    else:
        proposed = Out.CERTIFICATO
        items.append(
            _item(
                "open_debts",
                "Nessun debito tecnico ancora aperto (certificazione)",
                open_control_debts == 0,
                f"{open_control_debts} debiti aperti: chiudili prima di certificare."
                if open_control_debts
                else "",
            )
        )

    blocking = [f"{i['label']}: {i['detail']}".strip(": ") for i in items if not i["ok"]]
    proposed_debts = [
        {"control": a.project_control.definition.key.code, "title": a.project_control.definition.title}
        for a in no_debt
        if a.project_control.definition.key.code in DOC_CODES
    ]
    warnings = []
    missing_evidence = [
        a for a in applicable
        if a.project_control.definition.evidence_required and a.outcome == Outcome.CONFORME and not a.evidences.all()
    ]  # fmt: skip
    if missing_evidence:
        warnings.append(f"Evidenza richiesta ma assente: {_codes(missing_evidence)}.")
    return {
        "session": {"id": str(session.pk), "seq": session.seq, "date": session.executed_date.isoformat()},
        "items": items,
        "blocking": blocking,
        "proposed_outcome": proposed,
        "proposed_debts": proposed_debts,
        "warnings": warnings,
        "can_close": not blocking,
    }


def _ensure_state(project: Project, expected: str) -> None:
    if project.status != expected:
        labels = {
            Project.Status.ATTIVO: "attivo",
            Project.Status.IN_CHIUSURA: "in chiusura",
            Project.Status.CHIUSO: "chiuso",
        }
        raise RuleViolation("R5", f"Operazione possibile solo su un progetto {labels.get(expected, expected)}.")


@transaction.atomic
def request_closure(
    project: Project,
    user: Any,
    *,
    notes: str = "",
    doc_debts: dict[str, Any] | None = None,
    on: dt.date | None = None,
) -> ProjectClosure:
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_state(project, Project.Status.ATTIVO)
    checklist = build_checklist(project)
    if doc_debts and checklist["proposed_debts"]:
        # debito automatico proposto per DOC-01/DOC-02 incompleti (R5)
        from catalog.models import ControlKey

        for proposal in checklist["proposed_debts"]:
            governance.create_debt(
                project,
                ControlKey.objects.get(code=proposal["control"]),
                owner=doc_debts["owner"],
                due_date=doc_debts["due_date"],
                description=f"Documentazione {proposal['control']} incompleta a fine progetto.",
                on=on,
            )
        checklist = build_checklist(project)
    if not checklist["can_close"]:
        raise RuleViolation(
            "R5", "La checklist di chiusura non è soddisfatta: " + " · ".join(checklist["blocking"]), field="closure"
        )
    closure, _ = ProjectClosure.objects.get_or_create(project=project, defaults={"outcome": checklist["proposed_outcome"]})
    closure.status = ProjectClosure.Status.RICHIESTA
    closure.outcome = checklist["proposed_outcome"]
    closure.checklist = checklist
    closure.requested_by, closure.requested_at = user, timezone.now()
    closure.approved_by = closure.approved_at = None
    closure.notes, closure.decision_notes = notes.strip(), ""
    closure.save()
    project.status = Project.Status.IN_CHIUSURA
    project.save()
    sd.mark_managed(project)
    AdminAuditEvent.record(
        "closure.requested", "Project", project.pk, str(project), {"outcome": closure.outcome, "notes": notes.strip()}
    )
    return closure


@transaction.atomic
def approve_closure(project: Project, user: Any, *, notes: str = "") -> ProjectClosure:
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_state(project, Project.Status.IN_CHIUSURA)
    closure = project.closure
    checklist = build_checklist(project)  # lo stato può essere cambiato dopo la richiesta
    if not checklist["can_close"]:
        raise RuleViolation(
            "R5",
            "La checklist non è più soddisfatta: " + " · ".join(checklist["blocking"]) + " Respingi la richiesta.",
            field="closure",
        )
    closure.status = ProjectClosure.Status.APPROVATA
    closure.outcome = checklist["proposed_outcome"]
    closure.checklist = checklist
    closure.approved_by, closure.approved_at = user, timezone.now()
    closure.decision_notes = notes.strip()
    closure.save()
    for open_session in project.sessions.filter(status=VerificationSession.Status.PIANIFICATA):
        open_session.status = VerificationSession.Status.ANNULLATA
        open_session.save()
    prev_phase = project.lifecycle_phase
    project.status = Project.Status.CHIUSO
    project.lifecycle_phase = LifecyclePhase.CHIUSURA
    project.save()
    if prev_phase != LifecyclePhase.CHIUSURA:
        ProjectPhaseTransition.objects.create(
            project=project,
            from_phase=prev_phase,
            to_phase=LifecyclePhase.CHIUSURA,
            transitioned_by=user,
            gate_outcome=ProjectPhaseTransition.GateOutcome.PASSATO,
            notes="Chiusura progetto approvata (R5/G6)",
        )
    StageGateEvaluation.objects.update_or_create(
        project=project,
        gate_code=StageGateEvaluation.GateCode.G6_CHIUSURA,
        defaults={
            "status": StageGateEvaluation.Status.APPROVATO,
            "evaluated_at": timezone.now(),
            "evaluated_by": user,
            "checklist_snapshot": closure.checklist,
            "notes": notes.strip(),
        },
    )
    AdminAuditEvent.record(
        "closure.approved", "Project", project.pk, str(project), {"outcome": closure.outcome, "notes": notes.strip()}
    )
    return closure


@transaction.atomic
def reject_closure(project: Project, user: Any, *, reason: str) -> ProjectClosure:
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_state(project, Project.Status.IN_CHIUSURA)
    if len(reason.strip()) < 5:
        raise RuleViolation("R5", "Indica il motivo del rifiuto (almeno 5 caratteri).", field="reason")
    closure = project.closure
    closure.status = ProjectClosure.Status.RESPINTA
    closure.approved_by, closure.approved_at = user, timezone.now()
    closure.decision_notes = reason.strip()
    closure.save()
    project.status = Project.Status.ATTIVO  # se manca la prossima verifica l'alert R3 lo segnala
    project.save()
    AdminAuditEvent.record("closure.rejected", "Project", project.pk, str(project), {"reason": reason.strip()})
    return closure


@transaction.atomic
def close_project(
    project: Project,
    user: Any,
    *,
    notes: str = "",
    doc_debts: dict[str, Any] | None = None,
    on: dt.date | None = None,
) -> ProjectClosure:
    """Chiusura diretta in un solo passo: stessa checklist R5 di `request_closure`, ma senza lo
    stato intermedio IN_CHIUSURA — chi preme «Chiudi» (Lead/Admin, `closure.approve`) ha già
    l'autorità che prima serviva a una seconda persona per approvare. `request_closure` e
    `approve_closure` restano invariate: coprono ancora il flusso a due passi per chi lo usa
    direttamente dall'API."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_state(project, Project.Status.ATTIVO)
    checklist = build_checklist(project)
    if doc_debts and checklist["proposed_debts"]:
        from catalog.models import ControlKey

        for proposal in checklist["proposed_debts"]:
            governance.create_debt(
                project,
                ControlKey.objects.get(code=proposal["control"]),
                owner=doc_debts["owner"],
                due_date=doc_debts["due_date"],
                description=f"Documentazione {proposal['control']} incompleta a fine progetto.",
                on=on,
            )
        checklist = build_checklist(project)
    if not checklist["can_close"]:
        raise RuleViolation(
            "R5", "La checklist di chiusura non è soddisfatta: " + " · ".join(checklist["blocking"]), field="closure"
        )
    closure, _ = ProjectClosure.objects.get_or_create(project=project, defaults={"outcome": checklist["proposed_outcome"]})
    closure.status = ProjectClosure.Status.APPROVATA
    closure.outcome = checklist["proposed_outcome"]
    closure.checklist = checklist
    closure.requested_by = closure.approved_by = user
    closure.requested_at = closure.approved_at = timezone.now()
    closure.notes = notes.strip()
    closure.decision_notes = ""
    closure.save()
    for open_session in project.sessions.filter(status=VerificationSession.Status.PIANIFICATA):
        open_session.status = VerificationSession.Status.ANNULLATA
        open_session.save()
    prev_phase = project.lifecycle_phase
    project.status = Project.Status.CHIUSO
    project.lifecycle_phase = LifecyclePhase.CHIUSURA
    project.save()
    if prev_phase != LifecyclePhase.CHIUSURA:
        ProjectPhaseTransition.objects.create(
            project=project,
            from_phase=prev_phase,
            to_phase=LifecyclePhase.CHIUSURA,
            transitioned_by=user,
            gate_outcome=ProjectPhaseTransition.GateOutcome.PASSATO,
            notes="Chiusura progetto diretta (R5/G6)",
        )
    StageGateEvaluation.objects.update_or_create(
        project=project,
        gate_code=StageGateEvaluation.GateCode.G6_CHIUSURA,
        defaults={
            "status": StageGateEvaluation.Status.APPROVATO,
            "evaluated_at": timezone.now(),
            "evaluated_by": user,
            "checklist_snapshot": checklist,
            "notes": notes.strip(),
        },
    )
    sd.mark_managed(project)
    AdminAuditEvent.record(
        "closure.closed", "Project", project.pk, str(project), {"outcome": closure.outcome, "notes": notes.strip()}
    )
    return closure


@transaction.atomic
def reopen_project(
    project: Project,
    user: Any,
    *,
    reason: str,
    next_verification_date: dt.date | None = None,
    on: dt.date | None = None,
) -> Project:
    """Riapertura di un progetto chiuso, riservata all'Admin (`projects.reopen`, capability
    riservata). Il progetto torna ATTIVO e la fase di ciclo di vita viene ripristinata a quella
    da cui era stata chiusa (fallback GO_LIVE) con una transizione inversa tracciata. La riga di
    chiusura resta intatta come fatto storico. Serve una data di prossima verifica (R3, non
    passata): si pianifica una nuova sessione, altrimenti il progetto attivo sarebbe subito privo
    di prossima verifica. Richiede un motivo (IL-030): si registra sempre in audit."""
    on = on or sd.today()
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_state(project, Project.Status.CHIUSO)
    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 5:
        raise RuleViolation("R5", "Indica il motivo della riapertura (almeno 5 caratteri).", field="reason")
    if next_verification_date is None:
        raise RuleViolation(
            "R3",
            "Per riaprire il progetto indica la data della prossima verifica (R3).",
            field="next_verification_date",
        )
    if next_verification_date < on:
        raise RuleViolation(
            "R3",
            "La data della prossima verifica non può essere passata (R3).",
            field="next_verification_date",
        )

    last_closing = (
        ProjectPhaseTransition.objects.filter(project=project, to_phase=LifecyclePhase.CHIUSURA)
        .order_by("-transitioned_at", "-created_at")
        .first()
    )
    restored_phase = last_closing.from_phase if last_closing else ""
    if not restored_phase or restored_phase == LifecyclePhase.CHIUSURA:
        restored_phase = LifecyclePhase.GO_LIVE
    from_phase = project.lifecycle_phase

    project.status = Project.Status.ATTIVO
    project.lifecycle_phase = restored_phase
    project.save()
    if from_phase != restored_phase:
        ProjectPhaseTransition.objects.create(
            project=project,
            from_phase=from_phase,
            to_phase=restored_phase,
            transitioned_by=user,
            gate_outcome=ProjectPhaseTransition.GateOutcome.NA,
            notes=f"Riapertura progetto: {cleaned_reason}",
        )
    session = sd.plan_session(project, next_verification_date, on=on)
    sd.mark_managed(project)
    closure = ProjectClosure.objects.filter(project=project).first()
    AdminAuditEvent.record(
        "project.reopened",
        "Project",
        project.pk,
        str(project),
        {
            "reason": cleaned_reason,
            "closure_id": str(closure.pk) if closure else None,
            "restored_phase": restored_phase,
            "next_verification_date": next_verification_date.isoformat(),
            "session_id": str(session.pk),
        },
    )
    return project
