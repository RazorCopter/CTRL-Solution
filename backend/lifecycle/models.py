"""Modelli del ciclo di vita E2E del progetto (M6.B1): fasi, stage gate e assegnazioni."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone
from simple_history.models import HistoricalRecords

from assessments.models import VerificationSession
from core.models import TrackedModel
from projects.models import LifecyclePhase, Project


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
