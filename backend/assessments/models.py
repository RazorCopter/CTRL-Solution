"""Sessioni di verifica, esiti, evidenze e governance (debiti, Board, chiusura).

Le entità di governance vivono qui (e non in un'app separata) perché `ControlAssessment`
referenzia debito e escalation Board e viceversa: un'app unica evita dipendenze circolari tra
le migrazioni.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from simple_history.models import HistoricalRecords

from catalog.models import ControlKey
from core.models import TrackedModel
from projects.models import LifecyclePhase, Project, ProjectControl
from registry.models import ChangeOffice, Person


class Outcome(models.TextChoices):
    CONFORME = "CONFORME", "Conforme"
    NON_CONFORME = "NON_CONFORME", "Non conforme"
    DA_REVISIONARE = "DA_REVISIONARE", "Da revisionare"
    NON_APPLICABILE = "NON_APPLICABILE", "Non applicabile"


# ── Sessioni ───────────────────────────────────────────────────────────────


class VerificationSession(TrackedModel):
    class Status(models.TextChoices):
        PIANIFICATA = "PIANIFICATA", "Pianificata"
        ESEGUITA = "ESEGUITA", "Eseguita"
        ANNULLATA = "ANNULLATA", "Annullata"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="sessions")
    seq = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PIANIFICATA)
    planned_date = models.DateField(null=True, blank=True)
    executed_date = models.DateField(null=True, blank=True)
    architect = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="verification_sessions",
    )
    pm_snapshot = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    change_office_snapshot = models.ForeignKey(
        ChangeOffice, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    next_verification_date = models.DateField(null=True, blank=True)
    summary = models.TextField(blank=True)
    copied_from = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="copies"
    )
    legacy_column = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Posizione della coppia di colonne nello sheet Excel."
    )
    lifecycle_phase = models.CharField(
        max_length=20,
        choices=LifecyclePhase.choices,
        blank=True,
        default="",
        help_text="Fase del ciclo di vita del progetto alla creazione della sessione (modificabile).",
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "seq")
        constraints = [
            models.UniqueConstraint(fields=("project", "seq"), name="assessments_unique_seq"),
            models.UniqueConstraint(
                fields=("project", "legacy_column"),
                condition=models.Q(legacy_column__isnull=False),
                name="assessments_unique_legacy_column",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="ESEGUITA") | models.Q(executed_date__isnull=False),
                name="assessments_executed_has_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.project.code} S{self.seq} {self.status}"

    @property
    def reference_date(self) -> dt.date | None:
        return self.executed_date or self.planned_date

    def clean(self) -> None:
        # R1: una sessione futura non può essere marcata come eseguita.
        if self.status == self.Status.ESEGUITA:
            if self.executed_date is None:
                raise ValidationError({"executed_date": "Data di esecuzione obbligatoria."})
            if self.executed_date > dt.date.today():
                raise ValidationError(
                    {"executed_date": "Una sessione con data futura non può essere eseguita (R1)."}
                )

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self._state.adding and not self.lifecycle_phase and self.project_id:
            self.lifecycle_phase = self.project.lifecycle_phase
        if self.status == self.Status.ESEGUITA and self.executed_date is not None:
            if self.executed_date > dt.date.today():
                raise ValidationError(
                    {"executed_date": "Una sessione con data futura non può essere eseguita (R1)."}
                )
        super().save(*args, **kwargs)


class ControlAssessment(TrackedModel):
    session = models.ForeignKey(
        VerificationSession, on_delete=models.CASCADE, related_name="assessments"
    )
    project_control = models.ForeignKey(
        ProjectControl, on_delete=models.PROTECT, related_name="assessments"
    )
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    note = models.TextField(blank=True)
    action_owner = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    due_date = models.DateField(null=True, blank=True)
    changed_vs_previous = models.BooleanField(default=False)
    technical_debt = models.ForeignKey(
        "TechnicalDebt", null=True, blank=True, on_delete=models.SET_NULL, related_name="assessments"
    )
    board_escalation = models.ForeignKey(
        "BoardDecision", null=True, blank=True, on_delete=models.SET_NULL, related_name="assessments"
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("session", "project_control__definition__sort_order")
        constraints = [
            models.UniqueConstraint(
                fields=("session", "project_control"), name="assessments_unique_control_per_session"
            )
        ]

    def __str__(self) -> str:
        return f"{self.session} · {self.project_control.definition.key.code} = {self.outcome}"

    def clean(self) -> None:
        # R7: la non applicabilità richiede una motivazione.
        if self.outcome == Outcome.NON_APPLICABILE and not self.note.strip():
            raise ValidationError({"note": "Il motivo è obbligatorio per 'Non applicabile' (R7)."})


class Evidence(TrackedModel):
    class Kind(models.TextChoices):
        VERBALE = "VERBALE", "Verbale"
        MINUTA = "MINUTA", "Minuta"
        MAIL = "MAIL", "Mail"
        LINK = "LINK", "Link"
        FILE = "FILE", "File"

    assessment = models.ForeignKey(
        ControlAssessment, on_delete=models.CASCADE, related_name="evidences"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.LINK)
    title = models.CharField(max_length=250)
    url = models.URLField(max_length=500, blank=True)
    file = models.FileField(upload_to="evidences/%Y/%m/", blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    history = HistoricalRecords()


# ── Governance ─────────────────────────────────────────────────────────────


class TechnicalDebt(TrackedModel):
    class Status(models.TextChoices):
        APERTO = "APERTO", "Aperto"
        CHIUSO = "CHIUSO", "Chiuso"

    class OriginKind(models.TextChoices):
        CONTROL = "CONTROL", "Controllo"
        ADR = "ADR", "ADR"
        DEROGATION = "DEROGATION", "Deroga standard"
        MANUAL = "MANUAL", "Manuale"

    class Category(models.TextChoices):
        ARCHITETTURALE = "ARCHITETTURALE", "Architetturale"
        SICUREZZA = "SICUREZZA", "Sicurezza"
        DATI = "DATI", "Dati"
        INTEGRAZIONE = "INTEGRAZIONE", "Integrazione"
        DOCUMENTALE = "DOCUMENTALE", "Documentale"
        OPERATIVO = "OPERATIVO", "Operativo"

    class Severity(models.TextChoices):
        CRITICA = "CRITICA", "Critica"
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BASSA = "BASSA", "Bassa"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="debts")
    origin_kind = models.CharField(
        max_length=12,
        choices=OriginKind.choices,
        default=OriginKind.CONTROL,
        db_index=True,
    )
    control_key = models.ForeignKey(
        ControlKey, null=True, blank=True, on_delete=models.PROTECT, related_name="debts"
    )
    origin_adr = models.ForeignKey(
        "lifecycle.ArchitecturalDecision",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="debts",
    )
    origin_derogation = models.ForeignKey(
        "lifecycle.StandardDerogation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="debts",
    )
    category = models.CharField(
        max_length=16, choices=Category.choices, blank=True, default=""
    )
    severity = models.CharField(
        max_length=10, choices=Severity.choices, default=Severity.MEDIA
    )
    remediation_plan = models.TextField(blank=True, default="")
    external_id = models.CharField(max_length=40, blank=True, help_text='Es. "#306234"')
    description = models.TextField(blank=True)
    owner = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="debts"
    )
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.APERTO)
    closed_at = models.DateTimeField(null=True, blank=True)
    origin_assessment = models.ForeignKey(
        ControlAssessment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="originated_debts",
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "origin_kind", "control_key__code", "created_at")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "external_id"),
                condition=~models.Q(external_id=""),
                name="assessments_unique_debt_external_id",
            ),
            models.CheckConstraint(
                condition=~models.Q(origin_kind="CONTROL") | models.Q(control_key__isnull=False),
                name="assessments_debt_control_requires_key",  # R14
            ),
            models.CheckConstraint(
                condition=~models.Q(origin_kind="ADR") | models.Q(origin_adr__isnull=False),
                name="assessments_debt_adr_requires_origin",  # R14
            ),
            models.CheckConstraint(
                condition=~models.Q(origin_kind="DEROGATION")
                | models.Q(origin_derogation__isnull=False),
                name="assessments_debt_derogation_requires_origin",  # R14
            ),
        ]

    @property
    def origin_label(self) -> str:
        if self.origin_kind == self.OriginKind.CONTROL and self.control_key_id:
            return self.control_key.code
        if self.origin_kind == self.OriginKind.ADR and self.origin_adr_id:
            return self.origin_adr.code
        if self.origin_kind == self.OriginKind.DEROGATION and self.origin_derogation_id:
            return self.origin_derogation.standard_ref
        return self.get_origin_kind_display()

    def __str__(self) -> str:
        return f"{self.project.code} {self.origin_label} {self.external_id}".strip()


class BoardDecision(TrackedModel):
    class Status(models.TextChoices):
        IN_ATTESA = "IN_ATTESA", "In attesa"
        APPROVATA_DEROGA = "APPROVATA_DEROGA", "Deroga approvata"
        RESPINTA = "RESPINTA", "Respinta"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="board_decisions")
    control_key = models.ForeignKey(ControlKey, on_delete=models.PROTECT, related_name="+")
    assessment = models.ForeignKey(
        ControlAssessment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="board_decisions",
    )
    status = models.CharField(max_length=18, choices=Status.choices, default=Status.IN_ATTESA)
    decision_date = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "control_key__code")


class ProjectClosure(TrackedModel):
    class Outcome(models.TextChoices):
        CERTIFICATO = "CERTIFICATO", "Certificato"
        CHIUSO_CON_DEBITI = "CHIUSO_CON_DEBITI", "Chiuso con debiti"
        CHIUSO_CON_DEROGA = "CHIUSO_CON_DEROGA", "Chiuso con deroga Board"

    class Status(models.TextChoices):
        RICHIESTA = "RICHIESTA", "Richiesta"
        APPROVATA = "APPROVATA", "Approvata"
        RESPINTA = "RESPINTA", "Respinta"

    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="closure")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RICHIESTA)
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    checklist = models.JSONField(default=dict, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    requested_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    decision_notes = models.TextField(blank=True, help_text="Motivo di approvazione o rifiuto.")
    history = HistoricalRecords()
