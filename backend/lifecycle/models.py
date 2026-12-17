"""Modelli del ciclo di vita E2E del progetto (M6.B1): fasi, stage gate e assegnazioni."""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from simple_history.models import HistoricalRecords

from assessments.models import BoardDecision, VerificationSession
from core.models import TrackedModel
from projects.models import LifecyclePhase, Project
from registry.models import Person


class ProjectPhaseTransition(TrackedModel):
    """Storico delle transizioni di fase del progetto (R8–R11, Q6)."""

    class GateOutcome(models.TextChoices):
        PASSATO = "PASSATO", "Passato"
        PASSATO_CON_RISERVA = "PASSATO_CON_RISERVA", "Passato con riserva"
        FORZATO_LEAD = "FORZATO_LEAD", "Forzato da Lead"
        NA = "NA", "Non applicabile"

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="phase_transitions"
    )
    from_phase = models.CharField(
        max_length=20, choices=LifecyclePhase.choices, blank=True, default=""
    )
    to_phase = models.CharField(max_length=20, choices=LifecyclePhase.choices)
    transitioned_at = models.DateTimeField(default=timezone.now, db_index=True)
    transitioned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    gate_outcome = models.CharField(
        max_length=24, choices=GateOutcome.choices, default=GateOutcome.NA
    )
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "-transitioned_at", "-created_at")

    def __str__(self) -> str:
        origin = self.from_phase or "INIT"
        return f"{self.project.code} {origin} -> {self.to_phase}"


class StageGateEvaluation(TrackedModel):
    """Valutazione degli stage gate G1–G6 sul progetto (R10)."""

    class GateCode(models.TextChoices):
        G1_INTAKE = "G1_INTAKE", "G1 · Triage & Assegnazione"
        G2_ANALISI = "G2_ANALISI", "G2 · Scope & Stima"
        G3_DESIGN = "G3_DESIGN", "G3 · Design Approvato"
        G4_BUILD = "G4_BUILD", "G4 · Build & Controlli Intermedi"
        G5_TEST = "G5_TEST", "G5 · Readiness Go-Live"
        G6_CHIUSURA = "G6_CHIUSURA", "G6 · Chiusura R5"

    class Status(models.TextChoices):
        NON_AVVIATO = "NON_AVVIATO", "Non avviato"
        IN_VALUTAZIONE = "IN_VALUTAZIONE", "In valutazione"
        APPROVATO = "APPROVATO", "Approvato"
        APPROVATO_CON_RISERVA = "APPROVATO_CON_RISERVA", "Approvato con riserva"
        RESPINTO = "RESPINTO", "Respinto"

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="gate_evaluations"
    )
    gate_code = models.CharField(max_length=16, choices=GateCode.choices)
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.NON_AVVIATO
    )
    evaluated_at = models.DateTimeField(null=True, blank=True)
    evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    linked_session = models.ForeignKey(
        VerificationSession,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="gate_evaluations",
    )
    checklist_snapshot = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "gate_code")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "gate_code"),
                name="lifecycle_unique_gate_per_project",
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.gate_code} ({self.status})"


class ProjectAssignmentHistory(TrackedModel):
    """Storico delle assegnazioni e riassegnazioni di owner/co-architetti (R12)."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="assignment_history"
    )
    previous_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    new_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    co_architects_snapshot = models.JSONField(default=list, blank=True)
    reason = models.TextField(blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    changed_at = models.DateTimeField(default=timezone.now, db_index=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "-changed_at", "-created_at")

    def __str__(self) -> str:
        return f"{self.project.code} assignment @ {self.changed_at:%Y-%m-%d}"


# ── Deliverable Architetturali (M7.B1) ─────────────────────────────────────


class SolutionDesign(TrackedModel):
    """Documento di Solution Design (versionato, con approvazione Lead/Admin)."""

    class Status(models.TextChoices):
        BOZZA = "BOZZA", "Bozza"
        IN_REVIEW = "IN_REVIEW", "In review"
        APPROVATO = "APPROVATO", "Approvato"
        SUPERATO = "SUPERATO", "Superato"

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="solution_designs"
    )
    version_label = models.CharField(max_length=40, help_text='Es. "v1.0"')
    title = models.CharField(max_length=250)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOZZA)
    document_url = models.URLField(max_length=500, blank=True)
    file = models.FileField(upload_to="deliverables/design/%Y/%m/", blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "-created_at")

    def __str__(self) -> str:
        return f"{self.project.code} · {self.version_label} {self.title}"


class ArchitecturalDecision(TrackedModel):
    """Registro delle decisioni architetturali (ADR)."""

    class Status(models.TextChoices):
        PROPOSTA = "PROPOSTA", "Proposta"
        ACCETTATA = "ACCETTATA", "Accettata"
        SUPERATA = "SUPERATA", "Superata"
        RESPINTA = "RESPINTA", "Respinta"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="adrs")
    code = models.CharField(max_length=30, help_text='Es. "ADR-001"')
    title = models.CharField(max_length=250)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PROPOSTA)
    context = models.TextField(blank=True)
    options_considered = models.TextField(blank=True)
    decision = models.TextField(blank=True)
    consequences = models.TextField(blank=True)
    decided_at = models.DateField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "code")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "code"), name="lifecycle_unique_adr_code_per_project"
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.code} {self.title}"


class ProjectIntegration(TrackedModel):
    """Integrazioni e API coinvolte dal progetto."""

    class Protocol(models.TextChoices):
        REST = "REST", "REST"
        SOAP = "SOAP", "SOAP"
        EVENT = "EVENT", "Event / Messaging"
        BATCH = "BATCH", "Batch"
        DB = "DB", "Database"
        FILE = "FILE", "File transfer"
        ALTRO = "ALTRO", "Altro"

    class Direction(models.TextChoices):
        INBOUND = "INBOUND", "Inbound"
        OUTBOUND = "OUTBOUND", "Outbound"
        BIDIREZIONALE = "BIDIREZIONALE", "Bidirezionale"

    class Status(models.TextChoices):
        IDENTIFICATA = "IDENTIFICATA", "Identificata"
        IN_DESIGN = "IN_DESIGN", "In design"
        CONFERMATA = "CONFERMATA", "Confermata"
        DEPRECATA = "DEPRECATA", "Deprecata"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="integrations")
    source_system = models.CharField(max_length=160)
    target_system = models.CharField(max_length=160)
    protocol = models.CharField(max_length=10, choices=Protocol.choices, default=Protocol.REST)
    direction = models.CharField(
        max_length=16, choices=Direction.choices, default=Direction.OUTBOUND
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDENTIFICATA)
    description = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "source_system", "target_system")

    def __str__(self) -> str:
        return f"{self.project.code} · {self.source_system} -> {self.target_system}"


class StandardDerogation(TrackedModel):
    """Deroghe agli standard architetturali aziendali."""

    class Status(models.TextChoices):
        RICHIESTA = "RICHIESTA", "Richiesta"
        APPROVATA = "APPROVATA", "Approvata"
        RESPINTA = "RESPINTA", "Respinta"
        SCADUTA = "SCADUTA", "Scaduta"
        RIENTRATA = "RIENTRATA", "Rientrata"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="derogations")
    standard_ref = models.CharField(max_length=160)
    title = models.CharField(max_length=250)
    rationale = models.TextField()
    risk_mitigation = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RICHIESTA)
    expiry_date = models.DateField(null=True, blank=True)
    board_decision = models.ForeignKey(
        BoardDecision,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="derogations",
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "-created_at")

    def __str__(self) -> str:
        return f"{self.project.code} · {self.standard_ref} ({self.status})"


# ── RAID Log & Verbali Riunioni (M7.B3) ────────────────────────────────────


class MeetingMinute(TrackedModel):
    """Verbale / minuta di riunione di progetto."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="minutes")
    meeting_date = models.DateField(db_index=True)
    title = models.CharField(max_length=250)
    attendees = models.TextField(blank=True)
    summary = models.TextField(blank=True)
    external_url = models.URLField(max_length=500, blank=True)
    file = models.FileField(upload_to="deliverables/minutes/%Y/%m/", blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "-meeting_date", "-created_at")

    def __str__(self) -> str:
        return f"{self.project.code} · {self.meeting_date:%Y-%m-%d} {self.title}"


class RaidItem(TrackedModel):
    """RAID log di progetto: Rischi, Azioni, Issue e Dipendenze."""

    class Kind(models.TextChoices):
        RISK = "RISK", "Rischio"
        ACTION = "ACTION", "Azione"
        ISSUE = "ISSUE", "Issue"
        DEPENDENCY = "DEPENDENCY", "Dipendenza"

    class Severity(models.TextChoices):
        CRITICA = "CRITICA", "Critica"
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BASSA = "BASSA", "Bassa"

    class Status(models.TextChoices):
        APERTO = "APERTO", "Aperto"
        IN_CORSO = "IN_CORSO", "In corso"
        MITIGATO = "MITIGATO", "Mitigato"
        CHIUSO = "CHIUSO", "Chiuso"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="raid_items")
    kind = models.CharField(max_length=12, choices=Kind.choices, db_index=True)
    code = models.CharField(max_length=20, help_text='Es. "R-001", "A-001"')
    title = models.CharField(max_length=250)
    description = models.TextField(blank=True)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.MEDIA)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.APERTO)
    owner = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="raid_items"
    )
    due_date = models.DateField(null=True, blank=True)
    mitigation_plan = models.TextField(blank=True)
    source_minute = models.ForeignKey(
        MeetingMinute,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="actions",
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "kind", "code")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "code"), name="lifecycle_unique_raid_code_per_project"
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.code} {self.title}"


# ── Effort del Solution (M8.B1, R13, IL-043) ─────────────────────────────────


class EffortActivity(models.TextChoices):
    ANALISI = "ANALISI", "Analisi"
    DESIGN = "DESIGN", "Solution Design"
    REVIEW = "REVIEW", "Review"
    RIUNIONI = "RIUNIONI", "Riunioni"
    CONTROLLI = "CONTROLLI", "Controlli"
    SUPPORTO = "SUPPORTO", "Supporto"


class EffortEstimate(TrackedModel):
    """Stima pianificata dell'effort per progetto e attività."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="effort_estimates"
    )
    activity = models.CharField(max_length=16, choices=EffortActivity.choices)
    planned_hours = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "activity")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "activity"),
                name="lifecycle_unique_effort_estimate_activity",
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.activity} ({self.planned_hours}h)"


class EffortEntry(TrackedModel):
    """Consuntivo effort erogato per progetto, attività e data (R13: 0 < hours <= 24)."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="effort_entries"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="effort_entries",
    )
    work_date = models.DateField(db_index=True)
    activity = models.CharField(max_length=16, choices=EffortActivity.choices)
    hours = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.01")),
            MaxValueValidator(Decimal("24.00")),
        ],
    )
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("-work_date", "-created_at")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hours__gt=Decimal("0.00"))
                & models.Q(hours__lte=Decimal("24.00")),
                name="lifecycle_effort_entry_hours_range",  # R13
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.user.username} {self.work_date} ({self.hours}h)"



