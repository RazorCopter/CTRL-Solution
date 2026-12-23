"""Dominio ciclo di vita E2E del progetto (M6.B2): intake, triage, fasi, gate R8–R12 e Q6.

Regole implementate (M6_DISCOVERY.md §4.2):
* **R8** Triage & Gate G1 (`INTAKE -> ANALISI`): accetta solo con `owner` e `first_verification_date >= oggi`,
  creando contestualmente la prima `VerificationSession` `PIANIFICATA` (coerente con R3) e portando
  `Project.status` da `BOZZA` ad `ATTIVO`.
* **R9** Coerenza Fase <-> Stato operativo: `SOSPESO` e `CHIUSO` congelano le transizioni di fase;
  la chiusura R5 porta la fase a `CHIUSURA`.
* **R10** Stage Gate G2–G5 guidati: avanzamento diretto se verdi, oppure override motivato Lead
  (`gates.override`, motivo >= 5 caratteri, audit `gate.overridden`). G6 coincide con R5 (mai aggirabile).
* **R11** Ritorno a fase precedente: ammesso solo con motivo obbligatorio (>= 5 caratteri).
* **R12** Riassegnazione tracciata: cambio `owner`/`co_architects` su progetto non in `BOZZA`
  richiede motivo >= 5 caratteri e registra `ProjectAssignmentHistory` + audit `project.reassigned`.
* **Q6** Correzione massiva fase post-migrazione (Lead/Admin) con transizione tracciata.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from assessments.models import (
    BoardDecision,
    ControlAssessment,
    Outcome,
    VerificationSession,
)
from catalog.models import CatalogVersion, ControlDefinition
from core import capabilities
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from domain import census as census_domain
from domain import closure as closure_domain
from domain import sessions as session_domain
from lifecycle.models import (
    ProjectAssignmentHistory,
    ProjectPhaseTransition,
    StageGateEvaluation,
)
from projects.models import LifecyclePhase, Project, ProjectControl

PHASE_ORDER: tuple[str, ...] = (
    LifecyclePhase.INTAKE,
    LifecyclePhase.ANALISI,
    LifecyclePhase.SOLUTION_DESIGN,
    LifecyclePhase.REALIZZAZIONE,
    LifecyclePhase.TEST,
    LifecyclePhase.GO_LIVE,
    LifecyclePhase.CHIUSURA,
)

GATE_FOR_TRANSITION: dict[tuple[str, str], str] = {
    (LifecyclePhase.INTAKE, LifecyclePhase.ANALISI): StageGateEvaluation.GateCode.G1_INTAKE,
    (LifecyclePhase.ANALISI, LifecyclePhase.SOLUTION_DESIGN): StageGateEvaluation.GateCode.G2_ANALISI,
    (LifecyclePhase.SOLUTION_DESIGN, LifecyclePhase.REALIZZAZIONE): StageGateEvaluation.GateCode.G3_DESIGN,
    (LifecyclePhase.REALIZZAZIONE, LifecyclePhase.TEST): StageGateEvaluation.GateCode.G4_BUILD,
    (LifecyclePhase.TEST, LifecyclePhase.GO_LIVE): StageGateEvaluation.GateCode.G5_TEST,
    (LifecyclePhase.GO_LIVE, LifecyclePhase.CHIUSURA): StageGateEvaluation.GateCode.G6_CHIUSURA,
}


def _phase_index(phase: str) -> int:
    try:
        return PHASE_ORDER.index(phase)
    except ValueError as exc:
        raise RuleViolation("R9", f"Fase non valida: {phase}.", field="lifecycle_phase") from exc


def _require_reason(reason: str, rule: str, field: str = "reason") -> str:
    cleaned = (reason or "").strip()
    if len(cleaned) < 5:
        raise RuleViolation(rule, "Indica un motivo di almeno 5 caratteri.", field=field)
    return cleaned


def _co_architects_snapshot(project: Project) -> list[dict[str, Any]]:
    return [
        {"id": u.pk, "username": u.username, "name": u.get_full_name() or u.username}
        for u in project.co_architects.order_by("username")
    ]


def _ensure_mutable_phase(project: Project) -> None:
    """R9: un progetto SOSPESO o CHIUSO non consente transizioni di fase."""
    if project.status == Project.Status.SOSPESO:
        raise RuleViolation(
            "R9",
            "Il progetto è sospeso: riattivalo prima di cambiare fase (R9).",
            field="lifecycle_phase",
        )
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation(
            "R9",
            "Il progetto è chiuso: non è possibile modificare la fase (R9).",
            field="lifecycle_phase",
        )


def _gate_item(
    key: str, label: str, ok: bool, detail: str = "", blocking: bool = True
) -> dict[str, Any]:
    """Voce di checklist. `blocking=False` = avviso informativo: se non `ok` non impedisce il gate."""
    return {"key": key, "label": label, "ok": ok, "detail": detail, "blocking": blocking}


# ── R8: Intake & Triage (G1) ───────────────────────────────────────────────


@transaction.atomic
def submit_intake(
    data: Mapping[str, Any], user: Any, *, on: dt.date | None = None
) -> Project:
    """Crea una richiesta di ingaggio (Project in stato BOZZA, fase INTAKE, triage DA_VALUTARE)."""
    on = on or session_domain.today()
    catalog_version: CatalogVersion | None = data.get("catalog_version")
    if catalog_version is None:
        catalog_version = (
            CatalogVersion.objects.filter(status=CatalogVersion.Status.PUBLISHED)
            .order_by("-published_at", "-code")
            .first()
        )
    if catalog_version is None or catalog_version.status != CatalogVersion.Status.PUBLISHED:
        raise RuleViolation(
            "R6",
            "Serve una versione di catalogo pubblicata per aprire un intake.",
            field="catalog_version",
        )
    census_domain.validate_dates(
        data.get("start_date"), data.get("golive_planned_date"), data.get("end_planned_date")
    )

    project: Project | None = None
    for _attempt in range(5):
        try:
            with transaction.atomic():
                project = Project.objects.create(
                    code=census_domain.next_intake_code(on.year),
                    demand_id=data.get("demand_id", ""),
                    name=data["name"],
                    description=data.get("description", ""),
                    change_office=data.get("change_office"),
                    pm=data.get("pm"),
                    sponsor=data.get("sponsor"),
                    owner=data.get("owner"),
                    type=data.get("type", ""),
                    start_date=data.get("start_date"),
                    golive_planned_date=data.get("golive_planned_date"),
                    end_planned_date=data.get("end_planned_date"),
                    status=Project.Status.BOZZA,
                    lifecycle_phase=LifecyclePhase.INTAKE,
                    triage_status=Project.TriageStatus.DA_VALUTARE,
                    intake_requester=(data.get("intake_requester") or "").strip(),
                    intake_requested_at=data.get("intake_requested_at") or on,
                    intake_reason=(data.get("intake_reason") or "").strip(),
                    intake_priority=data.get("intake_priority", ""),
                    catalog_version=catalog_version,
                    managed_in_app=True,
                )
                break
        except IntegrityError:
            continue
    if project is None:
        raise RuleViolation("CODE", "Impossibile generare un codice progetto univoco.")

    if data.get("applications"):
        project.applications.set(data["applications"])
    if data.get("suppliers"):
        project.suppliers.set(data["suppliers"])

    ProjectPhaseTransition.objects.create(
        project=project,
        from_phase="",
        to_phase=LifecyclePhase.INTAKE,
        transitioned_by=user,
        gate_outcome=ProjectPhaseTransition.GateOutcome.NA,
        notes="Richiesta di intake aperta",
    )
    AdminAuditEvent.record(
        "intake.submitted",
        "Project",
        project.pk,
        str(project),
        {
            "requester": project.intake_requester,
            "priority": project.intake_priority,
            "demand_id": project.demand_id,
        },
        actor=user,
    )
    return project


@transaction.atomic
def triage_intake(
    project: Project,
    user: Any,
    *,
    decision: str,
    owner: Any = None,
    co_architects: Iterable[Any] | None = None,
    first_verification_date: dt.date | None = None,
    catalog_version: CatalogVersion | None = None,
    notes: str = "",
    on: dt.date | None = None,
) -> Project:
    """Valuta una richiesta in INTAKE (Lead/Admin, R8).

    Se `decision == ACCETTATA`:
    - richiede `owner` e `first_verification_date >= oggi` (R8 + R3);
    - inizializza i `ProjectControl` se assenti;
    - crea la prima `VerificationSession` `PIANIFICATA` con esiti `DA_REVISIONARE` (o `NA`);
    - porta il progetto a `status=ATTIVO`, `lifecycle_phase=ANALISI`, `triage_status=ACCETTATA`;
    - registra `ProjectAssignmentHistory`, `ProjectPhaseTransition` e `StageGateEvaluation(G1_INTAKE)`.
    """
    on = on or session_domain.today()
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.lifecycle_phase != LifecyclePhase.INTAKE:
        raise RuleViolation(
            "R8",
            "Il triage è consentito solo sui progetti in fase Intake (R8).",
            field="lifecycle_phase",
        )
    allowed_decisions = {
        Project.TriageStatus.ACCETTATA,
        Project.TriageStatus.RIFIUTATA,
        Project.TriageStatus.IN_ATTESA,
    }
    if decision not in allowed_decisions:
        raise RuleViolation("R8", f"Esito triage non valido: {decision}.", field="decision")

    cleaned_notes = (notes or "").strip()

    if decision != Project.TriageStatus.ACCETTATA:
        cleaned_notes = _require_reason(cleaned_notes, "R8", field="notes")
        project.triage_status = decision
        project.triage_notes = cleaned_notes
        project.save()
        session_domain.mark_managed(project)
        StageGateEvaluation.objects.update_or_create(
            project=project,
            gate_code=StageGateEvaluation.GateCode.G1_INTAKE,
            defaults={
                "status": (
                    StageGateEvaluation.Status.RESPINTO
                    if decision == Project.TriageStatus.RIFIUTATA
                    else StageGateEvaluation.Status.IN_VALUTAZIONE
                ),
                "evaluated_at": timezone.now(),
                "evaluated_by": user,
                "notes": cleaned_notes,
            },
        )
        AdminAuditEvent.record(
            "intake.triaged",
            "Project",
            project.pk,
            str(project),
            {"decision": decision, "notes": cleaned_notes},
            actor=user,
        )
        if decision == Project.TriageStatus.RIFIUTATA:
            # M12 T1: un intake respinto esce dai KPI e dalla coda (archiviazione reversibile).
            # Import locale: `project_admin` non deve creare un ciclo con questo modulo.
            from domain import project_admin

            project_admin.archive_project(
                project, user=user, reason=f"Intake respinto: {cleaned_notes}"
            )
        return project

    # decision == ACCETTATA (Gate G1)
    if owner is None:
        raise RuleViolation(
            "R8", "Per accettare l'intake è obbligatorio assegnare un owner (R8).", field="owner"
        )
    if first_verification_date is None or first_verification_date < on:
        raise RuleViolation(
            "R8",
            "La data della prima verifica è obbligatoria e non può essere passata (R8/R3).",
            field="first_verification_date",
        )
    if catalog_version is not None:
        if catalog_version.status != CatalogVersion.Status.PUBLISHED:
            raise RuleViolation(
                "R6",
                "Si può usare solo una versione di catalogo pubblicata.",
                field="catalog_version",
            )
        project.catalog_version = catalog_version

    previous_owner = project.owner
    previous_code = project.code
    if project.code.startswith("TKT-"):
        project.code = census_domain.next_project_code(on.year)
    project.owner = owner
    project.triage_status = Project.TriageStatus.ACCETTATA
    project.triage_notes = cleaned_notes
    project.lifecycle_phase = LifecyclePhase.ANALISI
    if project.status == Project.Status.BOZZA:
        project.status = Project.Status.ATTIVO
    project.save()
    if previous_code != project.code:
        AdminAuditEvent.record(
            "intake.promoted",
            "Project",
            project.pk,
            str(project),
            {"from_code": previous_code, "to_code": project.code},
            actor=user,
        )
    if co_architects is not None:
        project.co_architects.set(list(co_architects))

    # Inizializza ProjectControl se non ancora presenti
    if not project.controls.exists():
        definitions = project.catalog_version.definitions.order_by("sort_order")
        for definition in definitions:
            ProjectControl.objects.create(
                project=project, definition=definition, applicable=True, na_reason=""
            )

    # Crea la prima VerificationSession PIANIFICATA (R8 + R3)
    next_seq = (
        project.sessions.order_by("-seq").values_list("seq", flat=True).first() or 0
    ) + 1
    first_session = VerificationSession.objects.create(
        project=project,
        seq=next_seq,
        status=VerificationSession.Status.PIANIFICATA,
        planned_date=first_verification_date,
        architect=owner,
        pm_snapshot=project.pm,
        change_office_snapshot=project.change_office,
        lifecycle_phase=LifecyclePhase.ANALISI,
    )
    for pc in project.controls.select_related("definition").order_by("definition__sort_order"):
        ControlAssessment.objects.create(
            session=first_session,
            project_control=pc,
            outcome=Outcome.DA_REVISIONARE if pc.applicable else Outcome.NON_APPLICABILE,
            note="" if pc.applicable else pc.na_reason,
        )

    ProjectAssignmentHistory.objects.create(
        project=project,
        previous_owner=previous_owner,
        new_owner=owner,
        co_architects_snapshot=_co_architects_snapshot(project),
        reason=cleaned_notes or "Assegnazione da triage G1",
        changed_by=user,
    )
    ProjectPhaseTransition.objects.create(
        project=project,
        from_phase=LifecyclePhase.INTAKE,
        to_phase=LifecyclePhase.ANALISI,
        transitioned_by=user,
        gate_outcome=ProjectPhaseTransition.GateOutcome.PASSATO,
        notes=cleaned_notes or "Triage G1 accettato",
    )
    StageGateEvaluation.objects.update_or_create(
        project=project,
        gate_code=StageGateEvaluation.GateCode.G1_INTAKE,
        defaults={
            "status": StageGateEvaluation.Status.APPROVATO,
            "evaluated_at": timezone.now(),
            "evaluated_by": user,
            "linked_session": first_session,
            "checklist_snapshot": {
                "owner": owner.username,
                "first_verification_date": first_verification_date.isoformat(),
            },
            "notes": cleaned_notes,
        },
    )
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "intake.accepted",
        "Project",
        project.pk,
        str(project),
        {
            "owner": owner.username,
            "first_verification_date": first_verification_date.isoformat(),
            "notes": cleaned_notes,
        },
        actor=user,
    )
    return project


# ── R10: Valutazione Stage Gate G1–G6 & Avanzamento Fase ───────────────────


def evaluate_gate(project: Project, gate_code: str) -> dict[str, Any]:
    """Valuta in sola lettura i prerequisiti del gate richiesto (R10)."""
    Gate = StageGateEvaluation.GateCode
    if gate_code == Gate.G6_CHIUSURA:
        checklist = closure_domain.build_checklist(project)
        return {
            "gate_code": gate_code,
            "can_pass": bool(checklist["can_close"]),
            "overridable": False,
            "items": checklist["items"],
            "blocking": checklist["blocking"],
        }

    items: list[dict[str, Any]] = []
    if gate_code == Gate.G1_INTAKE:
        items.append(
            _gate_item(
                "triage",
                "Triage accettato",
                project.triage_status == Project.TriageStatus.ACCETTATA,
                f"Stato attuale: {project.get_triage_status_display()}",
            )
        )
        items.append(
            _gate_item(
                "owner",
                "Owner assegnato",
                project.owner_id is not None,
                "Assegnare un Solution Architect owner." if not project.owner_id else "",
            )
        )
        has_session = project.sessions.exclude(
            status=VerificationSession.Status.ANNULLATA
        ).exists()
        items.append(
            _gate_item(
                "first_session",
                "Prima verifica pianificata (R3)",
                has_session,
                "" if has_session else "Manca la prima sessione di verifica pianificata.",
            )
        )
    elif gate_code == Gate.G2_ANALISI:
        has_controls = project.controls.exists()
        items.append(
            _gate_item(
                "controls",
                "Applicabilità controlli inizializzata",
                has_controls,
                "" if has_controls else "Nessun controllo associato al progetto.",
            )
        )
        has_stakeholder = project.stakeholders.exists() or project.pm_id is not None
        items.append(
            _gate_item(
                "stakeholders",
                "Almeno uno stakeholder o PM censito",
                has_stakeholder,
                "" if has_stakeholder else "Censire almeno il PM o uno stakeholder di progetto.",
            )
        )
        has_ci = project.applications.exists()
        items.append(
            _gate_item(
                "applications",
                "Almeno una Applicazione / CI impattata",
                has_ci,
                "" if has_ci else "Associare almeno un'applicazione/CI impattata.",
            )
        )
    elif gate_code == Gate.G3_DESIGN:
        has_desc = bool((project.description or "").strip())
        items.append(
            _gate_item(
                "description",
                "Descrizione architetturale valorizzata",
                has_desc,
                "" if has_desc else "Compilare la descrizione del progetto.",
            )
        )
        has_session = project.sessions.exclude(
            status=VerificationSession.Status.ANNULLATA
        ).exists()
        items.append(
            _gate_item(
                "session",
                "Sessione di verifica pianificata o eseguita",
                has_session,
                "" if has_session else "Pianificare almeno una sessione di controllo.",
            )
        )
        # M12 · Task 2: gate legati ai deliverable architetturali.
        from lifecycle.models import ArchitecturalDecision, SolutionDesign

        has_approved_design = project.solution_designs.filter(
            status=SolutionDesign.Status.APPROVATO
        ).exists()
        items.append(
            _gate_item(
                "solution_design_approved",
                "Solution Design approvato",
                has_approved_design,
                ""
                if has_approved_design
                else "Nessun Solution Design in stato Approvato: caricarlo e farlo approvare.",
            )
        )
        open_adrs = list(
            project.adrs.filter(status=ArchitecturalDecision.Status.PROPOSTA)
            .order_by("code")
            .values_list("code", flat=True)
        )
        items.append(
            _gate_item(
                "no_open_adr",
                "Nessuna ADR ancora in stato Proposta",
                not open_adrs,
                "" if not open_adrs else f"ADR da decidere: {', '.join(open_adrs)}",
            )
        )
    elif gate_code == Gate.G4_BUILD:
        last_exec = session_domain.last_executed(project)
        items.append(
            _gate_item(
                "executed_session",
                "Almeno una sessione di controllo eseguita",
                last_exec is not None,
                "" if last_exec else "Eseguire almeno una sessione di verifica.",
            )
        )
        # M12 · Task 2 (D2): le integrazioni censite sono un avviso, non un blocco.
        has_integrations = project.integrations.exists()
        items.append(
            _gate_item(
                "integrations_censite",
                "Integrazioni del progetto censite",
                has_integrations,
                ""
                if has_integrations
                else "Nessuna integrazione censita: verificare se il progetto ne è privo.",
                blocking=False,
            )
        )
    elif gate_code == Gate.G5_TEST:
        has_golive = project.golive_planned_date is not None
        items.append(
            _gate_item(
                "golive",
                "Data di go-live pianificata valorizzata",
                has_golive,
                "" if has_golive else "Impostare la data di go-live pianificata.",
            )
        )
        last_exec = session_domain.last_executed(project)
        if last_exec is None:
            items.append(
                _gate_item(
                    "executed_session",
                    "Almeno una sessione di controllo eseguita",
                    False,
                    "Nessuna sessione eseguita.",
                )
            )
        else:
            blocking_nc = list(
                last_exec.assessments.select_related(
                    "project_control__definition__key"
                ).filter(
                    outcome=Outcome.NON_CONFORME,
                    project_control__definition__priority=ControlDefinition.Priority.BLOCCANTE,
                )
            )
            approved_keys = set(
                BoardDecision.objects.filter(
                    project=project, status=BoardDecision.Status.APPROVATA_DEROGA
                ).values_list("control_key_id", flat=True)
            )
            uncovered = [
                a.project_control.definition.key.code
                for a in blocking_nc
                if a.project_control.definition.key_id not in approved_keys
            ]
            items.append(
                _gate_item(
                    "blocking_controls",
                    "Nessun controllo BLOCCANTE non conforme senza deroga Board",
                    not uncovered,
                    "" if not uncovered else f"Bloccanti scoperti: {', '.join(sorted(uncovered))}",
                )
            )
        # M12 · Task 2 (D2): evidenze di test e deroghe scadute sono bloccanti.
        from assessments.models import Evidence
        from lifecycle.models import StandardDerogation

        has_evidence = (
            last_exec is not None and Evidence.objects.filter(assessment__session=last_exec).exists()
        )
        items.append(
            _gate_item(
                "test_evidence",
                "Evidenze collegate all'ultima sessione eseguita",
                has_evidence,
                ""
                if has_evidence
                else "Allegare almeno un'evidenza (verbale, link o file) all'ultima sessione eseguita.",
            )
        )
        from domain import deliverables as deliv_domain

        today = session_domain.today()
        expired_refs = sorted(
            d.standard_ref
            for d in project.derogations.filter(
                status__in=(StandardDerogation.Status.APPROVATA, StandardDerogation.Status.SCADUTA)
            )
            if deliv_domain.derogation_effective_status(d, on=today) == StandardDerogation.Status.SCADUTA
        )
        items.append(
            _gate_item(
                "no_expired_derogation",
                "Nessuna deroga agli standard scaduta",
                not expired_refs,
                "" if not expired_refs else f"Deroghe scadute: {', '.join(expired_refs)}",
            )
        )
    else:
        raise RuleViolation("R10", f"Gate non riconosciuto: {gate_code}.", field="gate_code")

    blocking = [i["detail"] or i["label"] for i in items if not i["ok"] and i.get("blocking", True)]
    return {
        "gate_code": gate_code,
        "can_pass": not blocking,
        "overridable": True,
        "items": items,
        "blocking": blocking,
    }


@transaction.atomic
def advance_phase(
    project: Project,
    user: Any,
    *,
    override: bool = False,
    notes: str = "",
    linked_session: VerificationSession | None = None,
) -> Project:
    """Avanza il progetto alla fase successiva verificando lo stage gate (R9, R10)."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_mutable_phase(project)

    current_idx = _phase_index(project.lifecycle_phase)
    if current_idx >= len(PHASE_ORDER) - 1:
        raise RuleViolation("R10", "Il progetto è già nella fase finale Chiusura.", field="lifecycle_phase")

    if project.lifecycle_phase == LifecyclePhase.INTAKE:
        raise RuleViolation(
            "R8",
            "Per passare da Intake ad Analisi utilizzare l'azione di triage (R8).",
            field="lifecycle_phase",
        )

    next_phase = PHASE_ORDER[current_idx + 1]
    gate_code = GATE_FOR_TRANSITION[(project.lifecycle_phase, next_phase)]

    if gate_code == StageGateEvaluation.GateCode.G6_CHIUSURA:
        raise RuleViolation(
            "R10",
            "Il passaggio a Chiusura (G6) è governato esclusivamente dalla chiusura formale R5.",
            field="lifecycle_phase",
        )

    evaluation = evaluate_gate(project, gate_code)
    cleaned_notes = (notes or "").strip()

    if evaluation["can_pass"]:
        gate_outcome = ProjectPhaseTransition.GateOutcome.PASSATO
        gate_status = StageGateEvaluation.Status.APPROVATO
    else:
        if not override:
            raise RuleViolation(
                "R10",
                f"Gate {gate_code} non soddisfatto: " + " · ".join(evaluation["blocking"]),
                field="gate",
            )
        if not capabilities.has_capability(user, capabilities.GATES_OVERRIDE):
            raise RuleViolation(
                "R10",
                "Solo il Lead Solution o l'Admin può approvare un gate con riserva (gates.override).",
                field="override",
            )
        cleaned_notes = _require_reason(cleaned_notes, "R10", field="notes")
        gate_outcome = ProjectPhaseTransition.GateOutcome.PASSATO_CON_RISERVA
        gate_status = StageGateEvaluation.Status.APPROVATO_CON_RISERVA

    from_phase = project.lifecycle_phase
    project.lifecycle_phase = next_phase
    project.save()

    StageGateEvaluation.objects.update_or_create(
        project=project,
        gate_code=gate_code,
        defaults={
            "status": gate_status,
            "evaluated_at": timezone.now(),
            "evaluated_by": user,
            "linked_session": linked_session or session_domain.last_executed(project),
            "checklist_snapshot": evaluation,
            "notes": cleaned_notes,
        },
    )
    ProjectPhaseTransition.objects.create(
        project=project,
        from_phase=from_phase,
        to_phase=next_phase,
        transitioned_by=user,
        gate_outcome=gate_outcome,
        notes=cleaned_notes,
    )
    session_domain.mark_managed(project)

    action = "gate.overridden" if gate_outcome == ProjectPhaseTransition.GateOutcome.PASSATO_CON_RISERVA else "lifecycle.phase_changed"
    AdminAuditEvent.record(
        action,
        "Project",
        project.pk,
        str(project),
        {
            "from_phase": from_phase,
            "to_phase": next_phase,
            "gate_code": gate_code,
            "gate_outcome": gate_outcome,
            "notes": cleaned_notes,
        },
        actor=user,
    )
    return project


# ── R11: Ritorno a fase precedente ─────────────────────────────────────────


@transaction.atomic
def revert_phase(
    project: Project, user: Any, *, target_phase: str, reason: str
) -> Project:
    """Retrocede il progetto a una fase precedente con motivo obbligatorio >= 5 caratteri (R11)."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    _ensure_mutable_phase(project)

    current_idx = _phase_index(project.lifecycle_phase)
    target_idx = _phase_index(target_phase)
    if target_idx >= current_idx:
        raise RuleViolation(
            "R11",
            "La fase di destinazione deve precedere quella corrente (R11).",
            field="target_phase",
        )
    if target_phase == LifecyclePhase.INTAKE and project.status != Project.Status.BOZZA:
        raise RuleViolation(
            "R11",
            "Un progetto attivo non può tornare in fase Intake (R11).",
            field="target_phase",
        )
    cleaned_reason = _require_reason(reason, "R11", field="reason")

    from_phase = project.lifecycle_phase
    project.lifecycle_phase = target_phase
    project.save()

    ProjectPhaseTransition.objects.create(
        project=project,
        from_phase=from_phase,
        to_phase=target_phase,
        transitioned_by=user,
        gate_outcome=ProjectPhaseTransition.GateOutcome.NA,
        notes=cleaned_reason,
    )
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "lifecycle.phase_reverted",
        "Project",
        project.pk,
        str(project),
        {"from_phase": from_phase, "to_phase": target_phase, "reason": cleaned_reason},
        actor=user,
    )
    return project


# ── R12: Riassegnazione tracciata ──────────────────────────────────────────


@transaction.atomic
def reassign_project(
    project: Project,
    user: Any,
    *,
    owner: Any,
    co_architects: Iterable[Any] | None = None,
    reason: str = "",
) -> ProjectAssignmentHistory:
    """Riassegna owner e/o co-architetti con motivo obbligatorio (>=5 char) su progetti non BOZZA (R12)."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    if owner is None:
        raise RuleViolation("R12", "L'owner del progetto è obbligatorio.", field="owner")
    cleaned_reason = (reason or "").strip()
    if project.status != Project.Status.BOZZA:
        cleaned_reason = _require_reason(cleaned_reason, "R12", field="reason")

    previous_owner = project.owner
    project.owner = owner
    project.save()
    if co_architects is not None:
        project.co_architects.set(list(co_architects))

    snapshot = _co_architects_snapshot(project)
    record = ProjectAssignmentHistory.objects.create(
        project=project,
        previous_owner=previous_owner,
        new_owner=owner,
        co_architects_snapshot=snapshot,
        reason=cleaned_reason,
        changed_by=user,
    )
    session_domain.mark_managed(project)
    AdminAuditEvent.record(
        "project.reassigned",
        "Project",
        project.pk,
        str(project),
        {
            "previous_owner": previous_owner.username if previous_owner else None,
            "new_owner": owner.username,
            "co_architects": [c["username"] for c in snapshot],
            "reason": cleaned_reason,
        },
        actor=user,
    )
    return record


# ── Q6: Correzione massiva fase post-migrazione ────────────────────────────


@transaction.atomic
def bulk_correct_phases(
    items: Iterable[Mapping[str, Any]], user: Any, *, reason: str
) -> list[dict[str, Any]]:
    """Consente al Lead/Admin di correggere in blocco le fasi dopo la migrazione iniziale (Q6)."""
    cleaned_reason = _require_reason(reason, "Q6", field="reason")
    results: list[dict[str, Any]] = []
    for entry in items:
        project = Project.objects.select_for_update().get(pk=entry["project"].pk)
        target_phase = entry["lifecycle_phase"]
        _phase_index(target_phase)
        if target_phase == LifecyclePhase.CHIUSURA:
            raise RuleViolation(
                "R5",
                "La fase Chiusura si raggiunge solo con la chiusura formale (R5).",
                field="items",
            )
        if project.status == Project.Status.CHIUSO:
            raise RuleViolation(
                "R9",
                f"{project.code}: progetto chiuso, fase non modificabile.",
                field="items",
            )
        from_phase = project.lifecycle_phase
        if from_phase == target_phase:
            results.append({"project_id": str(project.pk), "code": project.code, "changed": False})
            continue
        project.lifecycle_phase = target_phase
        project.save()
        ProjectPhaseTransition.objects.create(
            project=project,
            from_phase=from_phase,
            to_phase=target_phase,
            transitioned_by=user,
            gate_outcome=ProjectPhaseTransition.GateOutcome.FORZATO_LEAD,
            notes=f"Correzione massiva: {cleaned_reason}",
        )
        session_domain.mark_managed(project)
        AdminAuditEvent.record(
            "lifecycle.bulk_phase_corrected",
            "Project",
            project.pk,
            str(project),
            {"from_phase": from_phase, "to_phase": target_phase, "reason": cleaned_reason},
            actor=user,
        )
        results.append(
            {
                "project_id": str(project.pk),
                "code": project.code,
                "from_phase": from_phase,
                "to_phase": target_phase,
                "changed": True,
            }
        )
    return results
