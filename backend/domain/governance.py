"""Governance (Discovery §5.3, R4): debiti tecnici, escalation Board e scadenzario dei rientri.

**R4** — in una sessione eseguita ogni controllo non conforme richiede una traccia di governo:

* BLOCCANTE non conforme → una `BoardDecision` collegata (almeno IN_ATTESA);
* NON BLOCCANTE non conforme → un `TechnicalDebt` aperto con owner e scadenza, oppure la data di
  rientro (`due_date`) sull'esito.

Scelta di interpretazione (da confermare, ISSUE_LOG IL-028): la regola scatta sull'esito
*Non conforme* (`R4_OUTCOMES`). «Da revisionare» è «non ancora valutato» (Q4): vale come non
conforme nell'IAA ma non obbliga a escalation; la chiusura (R5) invece lo vieta.

Il modulo non importa `domain.sessions` al livello di modulo (è `sessions` a usare R4).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from assessments.models import BoardDecision, ControlAssessment, Outcome, TechnicalDebt, VerificationSession
from catalog.models import ControlDefinition, ControlKey
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from projects.models import Project

R4_OUTCOMES = frozenset({Outcome.NON_CONFORME})
BLOCCANTE = ControlDefinition.Priority.BLOCCANTE

# Sorgente della scrittura sul debito (M12 · Task 5c). Redmine è il master del dato dei debiti
# tecnici: con `REDMINE` e un `external_id` valorizzato la data di scadenza viene preservata
# anche se già passata (il debito risulta scaduto), restando obbligatoria la sua presenza.
SOURCE_CTRL = "CTRL"
SOURCE_REDMINE = "REDMINE"
DEBT_SOURCES = frozenset({SOURCE_CTRL, SOURCE_REDMINE})


def _check_source(source: str) -> str:
    if source not in DEBT_SOURCES:
        raise RuleViolation(
            "R4", f"Sorgente non valida: {source} (ammesse: CTRL, REDMINE).", field="source"
        )
    return source


@dataclass(frozen=True)
class R4Gap:
    code: str
    assessment_id: Any
    need: str  # "board" | "debito"

    @property
    def text(self) -> str:
        return f"{self.code} ({'escalation Board' if self.need == 'board' else 'debito tecnico o data di rientro'})"


def _today() -> dt.date:
    return timezone.localdate()


def debt_is_valid(debt: TechnicalDebt | None) -> bool:
    return bool(
        debt is not None and debt.status == TechnicalDebt.Status.APERTO and debt.owner_id and debt.due_date
    )


def r4_gaps(session: VerificationSession) -> list[R4Gap]:
    """Esiti della sessione che violano R4 (nessuna traccia di governo)."""
    gaps = []
    rows = session.assessments.filter(outcome__in=R4_OUTCOMES).select_related(
        "project_control__definition__key", "technical_debt", "board_escalation"
    )
    for a in rows:
        definition = a.project_control.definition
        if definition.priority == BLOCCANTE:
            if a.board_escalation_id is None:
                gaps.append(R4Gap(definition.key.code, a.pk, "board"))
        elif not (debt_is_valid(a.technical_debt) or a.due_date):
            gaps.append(R4Gap(definition.key.code, a.pk, "debito"))
    return gaps


def ensure_r4(session: VerificationSession) -> None:
    gaps = r4_gaps(session)
    if gaps:
        raise RuleViolation(
            "R4",
            "Governance mancante per i controlli non conformi: " + "; ".join(g.text for g in gaps) + " (R4).",
            field="assessments",
        )


# ── Debiti tecnici ─────────────────────────────────────────────────────────


def _open_session_guard(assessment: ControlAssessment) -> None:
    if assessment.session.status != VerificationSession.Status.PIANIFICATA:
        raise RuleViolation(
            "R1",
            "La sessione è eseguita (storico): per correggere si usa una nuova sessione, "
            "il debito o l'escalation si collegano alla sessione pianificata.",
        )


def _require_writable(project: Project) -> None:
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation("R5", "Il progetto è chiuso: debiti e decisioni non si modificano.")


@transaction.atomic
def create_debt(
    project: Project,
    control_key: ControlKey | None = None,
    *,
    owner: Any,
    due_date: dt.date | None,
    external_id: str = "",
    description: str = "",
    assessment: ControlAssessment | None = None,
    origin_kind: str = TechnicalDebt.OriginKind.CONTROL,
    origin_adr: Any = None,
    origin_derogation: Any = None,
    category: str = "",
    severity: str = TechnicalDebt.Severity.MEDIA,
    remediation_plan: str = "",
    source: str = SOURCE_CTRL,
    on: dt.date | None = None,
) -> TechnicalDebt:
    """Registra un debito tecnico (R4/R14): da Controllo, ADR, Deroga o apertura Manuale.

    `source="REDMINE"` (con `external_id`): la scadenza proviene da Redmine (master) e non viene
    sottoposta al controllo «non passata»; la presenza resta obbligatoria.
    """
    from domain import sessions as sd

    on = on or _today()
    _check_source(source)
    from_redmine = source == SOURCE_REDMINE and bool((external_id or "").strip())
    _require_writable(project)
    if owner is None:
        raise RuleViolation("R4", "L'owner del debito è obbligatorio (R4).", field="owner")
    if due_date is None:
        raise RuleViolation("R4", "La scadenza del debito è obbligatoria (R4).", field="due_date")
    if due_date < on and not from_redmine:
        raise RuleViolation(
            "R4", "La scadenza del debito è obbligatoria e non può essere passata (R4).", field="due_date"
        )

    allowed_origins = set(TechnicalDebt.OriginKind.values)
    if origin_kind not in allowed_origins:
        raise RuleViolation("R14", f"Origine debito non valida: {origin_kind}.", field="origin_kind")

    cleaned_desc = (description or "").strip()
    cleaned_plan = (remediation_plan or "").strip()

    if origin_kind == TechnicalDebt.OriginKind.CONTROL:
        if control_key is None:
            raise RuleViolation("R14", "Un debito da controllo richiede il controllo (R14).", field="control")
        if assessment is not None:
            _open_session_guard(assessment)
            if assessment.project_control.project_id != project.pk:
                raise RuleViolation("R4", "L'esito non appartiene al progetto.", field="assessment")
        debt = project.debts.filter(
            origin_kind=TechnicalDebt.OriginKind.CONTROL,
            control_key=control_key,
            status=TechnicalDebt.Status.APERTO,
        ).first()
        created = debt is None
        if created:
            debt = TechnicalDebt(
                project=project,
                origin_kind=TechnicalDebt.OriginKind.CONTROL,
                control_key=control_key,
            )
    elif origin_kind == TechnicalDebt.OriginKind.ADR:
        if origin_adr is None:
            raise RuleViolation("R14", "Un debito da ADR richiede l'ADR di origine (R14).", field="origin_adr")
        if origin_adr.project_id != project.pk:
            raise RuleViolation("R14", "L'ADR selezionata non appartiene al progetto.", field="origin_adr")
        created = True
        debt = TechnicalDebt(
            project=project,
            origin_kind=TechnicalDebt.OriginKind.ADR,
            origin_adr=origin_adr,
            control_key=control_key,
        )
    elif origin_kind == TechnicalDebt.OriginKind.DEROGATION:
        if origin_derogation is None:
            raise RuleViolation(
                "R14", "Un debito da deroga richiede la deroga di origine (R14).", field="origin_derogation"
            )
        if origin_derogation.project_id != project.pk:
            raise RuleViolation(
                "R14", "La deroga selezionata non appartiene al progetto.", field="origin_derogation"
            )
        created = True
        debt = TechnicalDebt(
            project=project,
            origin_kind=TechnicalDebt.OriginKind.DEROGATION,
            origin_derogation=origin_derogation,
            control_key=control_key,
        )
    else:  # MANUAL
        if not cleaned_desc:
            raise RuleViolation(
                "R14", "Un debito manuale richiede una descrizione non vuota (R14).", field="description"
            )
        if not category:
            raise RuleViolation(
                "R14", "Un debito manuale richiede una categoria (R14).", field="category"
            )
        created = True
        debt = TechnicalDebt(
            project=project,
            origin_kind=TechnicalDebt.OriginKind.MANUAL,
            control_key=None,
        )

    debt.owner, debt.due_date = owner, due_date
    if external_id:
        debt.external_id = external_id.strip()
    if cleaned_desc:
        debt.description = cleaned_desc
    if category:
        debt.category = category
    if severity:
        debt.severity = severity
    if cleaned_plan:
        debt.remediation_plan = cleaned_plan
    if assessment is not None and debt.origin_assessment_id is None:
        debt.origin_assessment = assessment
    try:
        with transaction.atomic():
            debt.save()
    except IntegrityError as exc:
        raise RuleViolation(
            "R4", f"Esiste già un debito {external_id} per questo progetto.", field="external_id"
        ) from exc
    if assessment is not None:
        assessment.technical_debt = debt
        assessment.due_date = due_date
        assessment.save()
    sd.mark_managed(project)
    AdminAuditEvent.record(
        "debt.created" if created else "debt.updated",
        "TechnicalDebt",
        debt.pk,
        str(debt),
        {
            "due_date": due_date.isoformat(),
            "owner": str(owner),
            "origin_kind": debt.origin_kind,
            "control": control_key.code if control_key else None,
            "source": source,
        },
    )
    return debt


_UPDATABLE_DEBT_FIELDS = (
    "external_id",
    "description",
    "owner",
    "due_date",
    "category",
    "severity",
    "remediation_plan",
)


@transaction.atomic
def update_debt(
    debt: TechnicalDebt,
    changes: dict[str, Any],
    *,
    source: str = SOURCE_CTRL,
    on: dt.date | None = None,
) -> TechnicalDebt:
    """Aggiorna un debito aperto.

    `source="REDMINE"` (con `external_id` valorizzato sul debito, esistente o in `changes`): la
    scadenza è allineata al master Redmine e può essere passata; viene emesso l'audit
    `debt.synced_from_redmine` con i campi realmente cambiati (prima/dopo).
    """
    from domain import sessions as sd

    on = on or _today()
    _check_source(source)
    _require_writable(debt.project)
    if debt.status == TechnicalDebt.Status.CHIUSO:
        raise RuleViolation("R4", "Il debito è chiuso.")
    effective_external_id = str(changes.get("external_id", debt.external_id) or "").strip()
    from_redmine = source == SOURCE_REDMINE and bool(effective_external_id)
    if "due_date" in changes:
        new_due = changes["due_date"]
        if new_due is None:
            raise RuleViolation("R4", "La scadenza non può essere vuota (R4).", field="due_date")
        if new_due < on and not from_redmine:
            raise RuleViolation("R4", "La scadenza non può essere vuota o passata (R4).", field="due_date")
    if "owner" in changes and changes["owner"] is None:
        raise RuleViolation("R4", "L'owner del debito è obbligatorio (R4).", field="owner")
    before: dict[str, str] = {}
    after: dict[str, str] = {}
    for name in _UPDATABLE_DEBT_FIELDS:
        if name in changes:
            old_value = getattr(debt, name)
            if old_value != changes[name]:
                before[name], after[name] = str(old_value), str(changes[name])
            setattr(debt, name, changes[name])
    try:
        with transaction.atomic():
            debt.save()
    except IntegrityError as exc:
        raise RuleViolation("R4", "Esiste già un debito con questo identificativo.", field="external_id") from exc
    sd.mark_managed(debt.project)
    if source == SOURCE_REDMINE:
        AdminAuditEvent.record(
            "debt.synced_from_redmine",
            "TechnicalDebt",
            debt.pk,
            str(debt),
            {"external_id": debt.external_id, "changed": sorted(after), "before": before, "after": after},
        )
    else:
        AdminAuditEvent.record(
            "debt.updated", "TechnicalDebt", debt.pk, str(debt), {k: str(v) for k, v in changes.items()}
        )
    return debt


@transaction.atomic
def close_debt(debt: TechnicalDebt, note: str = "") -> TechnicalDebt:
    from domain import sessions as sd

    _require_writable(debt.project)
    if debt.status == TechnicalDebt.Status.CHIUSO:
        raise RuleViolation("R4", "Il debito è già chiuso.")
    debt.status = TechnicalDebt.Status.CHIUSO
    debt.closed_at = timezone.now()
    if note.strip():
        debt.description = f"{debt.description}\n[Chiusura] {note.strip()}".strip()
    debt.save()
    sd.mark_managed(debt.project)
    AdminAuditEvent.record("debt.closed", "TechnicalDebt", debt.pk, str(debt), {"note": note.strip()})
    return debt


@transaction.atomic
def delete_debt(debt: TechnicalDebt) -> None:
    """Elimina un debito ancora APERTO. Un debito CHIUSO non si elimina: resta nello storico
    (coerente con l'immutabilità delle sessioni eseguite). Gli esiti collegati (`technical_debt`)
    si sganciano da soli (`on_delete=SET_NULL`), senza bisogno di toccarli qui."""
    from domain import sessions as sd

    _require_writable(debt.project)
    if debt.status == TechnicalDebt.Status.CHIUSO:
        raise RuleViolation("R4", "Un debito chiuso non si elimina: resta nello storico.")
    project, debt_id, label = debt.project, debt.pk, str(debt)
    control_code = debt.control_key.code if debt.control_key_id else None
    origin_kind = debt.origin_kind
    debt.delete()
    sd.mark_managed(project)
    AdminAuditEvent.record(
        "debt.deleted",
        "TechnicalDebt",
        debt_id,
        label,
        {"control": control_code, "origin_kind": origin_kind},
    )


# ── Board ──────────────────────────────────────────────────────────────────


@transaction.atomic
def escalate(assessment: ControlAssessment, notes: str = "") -> BoardDecision:
    """Escalation al Board di un controllo BLOCCANTE: crea (o riusa) la decisione e la collega all'esito."""
    from domain import sessions as sd

    definition = assessment.project_control.definition
    project = assessment.project_control.project
    _require_writable(project)
    _open_session_guard(assessment)
    if definition.priority != BLOCCANTE:
        raise RuleViolation("R4", "L'escalation al Board riguarda solo i controlli BLOCCANTI.", field="assessment")
    decision = project.board_decisions.filter(
        control_key=definition.key,
        status__in=(BoardDecision.Status.IN_ATTESA, BoardDecision.Status.APPROVATA_DEROGA),
    ).first()
    created = decision is None
    if created:
        decision = BoardDecision.objects.create(
            project=project, control_key=definition.key, assessment=assessment, notes=notes.strip()
        )
    assessment.board_escalation = decision
    assessment.save()
    sd.mark_managed(project)
    AdminAuditEvent.record(
        "board.escalated" if created else "board.linked",
        "BoardDecision",
        decision.pk,
        f"{project.code} {definition.key.code}",
        {"status": decision.status},
    )
    return decision


@transaction.atomic
def decide_board(
    decision: BoardDecision,
    status: str,
    *,
    decision_date: dt.date | None = None,
    reference: str = "",
    notes: str = "",
    reason: str = "",
    on: dt.date | None = None,
) -> BoardDecision:
    """Registra (o modifica) l'esito del Board. Solo il Lead può farlo (`board.decide`, IL-030).

    Modificare una decisione già presa richiede un `reason` e lascia in audit i valori prima/dopo
    (oltre allo storico del modello). Se il progetto è in chiusura, l'approvazione ricontrolla la
    checklist (R5): una deroga revocata la blocca.
    """
    from domain import sessions as sd

    on = on or _today()
    _require_writable(decision.project)
    if status not in (BoardDecision.Status.APPROVATA_DEROGA, BoardDecision.Status.RESPINTA):
        raise RuleViolation("R4", "Esito non valido.", field="status")
    previous = {
        "status": decision.status,
        "decision_date": decision.decision_date.isoformat() if decision.decision_date else None,
        "reference": decision.reference,
        "notes": decision.notes,
    }
    modifying = decision.status != BoardDecision.Status.IN_ATTESA
    if modifying and len(reason.strip()) < 5:
        raise RuleViolation(
            "R4", "Per modificare una decisione già presa indica il motivo (almeno 5 caratteri).", field="reason"
        )
    decision_date = decision_date or on
    if decision_date > on:
        raise RuleViolation("R4", "La data della decisione non può essere futura.", field="decision_date")
    if status == BoardDecision.Status.APPROVATA_DEROGA and not reference.strip():
        raise RuleViolation("R4", "Per una deroga approvata indica il riferimento (verbale/delibera).", field="reference")
    decision.status, decision.decision_date = status, decision_date
    decision.reference = reference.strip()
    if notes.strip():
        decision.notes = notes.strip()
    decision.save()
    sd.mark_managed(decision.project)
    AdminAuditEvent.record(
        "board.decision_changed" if modifying else "board.decided",
        "BoardDecision",
        decision.pk,
        f"{decision.project.code} {decision.control_key.code}",
        {
            "status": status,
            "reference": decision.reference,
            "date": decision_date.isoformat(),
            "before": previous if modifying else None,
            "reason": reason.strip() if modifying else "",
        },
    )
    return decision

# ── Scadenzario dei rientri ────────────────────────────────────────────────

SOON_DAYS = 30


def bucket_of(due: dt.date | None, on: dt.date) -> str:
    if due is None:
        return "SENZA_SCADENZA"
    if due < on:
        return "SCADUTI"
    return "ENTRO_30_GIORNI" if (due - on).days <= SOON_DAYS else "OLTRE"


def schedule_rows(projects: Iterable[Project], on: dt.date | None = None) -> list[dict[str, Any]]:
    """Debiti aperti + rientri indicati sugli esiti dell'ultima sessione eseguita (senza debito)."""
    on = on or _today()
    rows: list[dict[str, Any]] = []
    for project in projects:
        for debt in project.debts.filter(status=TechnicalDebt.Status.APERTO).select_related(
            "control_key", "origin_adr", "origin_derogation", "owner"
        ):
            rows.append(
                {
                    "kind": "DEBITO", "id": str(debt.pk), "project": str(project.pk), "project_code": project.code,
                    "project_name": project.name,
                    "control_code": debt.control_key.code if debt.control_key_id else None,
                    "origin_kind": debt.origin_kind, "origin_label": debt.origin_label,
                    "severity": debt.severity, "category": debt.category,
                    "external_id": debt.external_id, "owner_name": debt.owner.full_name if debt.owner else None,
                    "due_date": debt.due_date, "bucket": bucket_of(debt.due_date, on),
                    "days_to_due": (debt.due_date - on).days if debt.due_date else None,
                }
            )  # fmt: skip
        last = (
            VerificationSession.objects.filter(project=project, status=VerificationSession.Status.ESEGUITA)
            .order_by("-executed_date", "-seq")
            .first()
        )
        if last is None:
            continue
        pending = last.assessments.filter(due_date__isnull=False, technical_debt__isnull=True).exclude(
            outcome__in=(Outcome.CONFORME, Outcome.NON_APPLICABILE)
        )
        for a in pending.select_related("project_control__definition__key", "action_owner"):
            rows.append(
                {
                    "kind": "RIENTRO", "id": str(a.pk), "project": str(project.pk), "project_code": project.code,
                    "project_name": project.name, "control_code": a.project_control.definition.key.code,
                    "external_id": "", "owner_name": a.action_owner.full_name if a.action_owner else None,
                    "due_date": a.due_date, "bucket": bucket_of(a.due_date, on),
                    "days_to_due": (a.due_date - on).days if a.due_date else None,
                }
            )  # fmt: skip
    rows.sort(key=lambda r: (r["due_date"] is None, r["due_date"] or dt.date.max, r["project_code"]))
    return rows
