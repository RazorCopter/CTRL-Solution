"""Batch di import Excel e anomalie IMP-xx (Discovery §2.4, §5.7)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from core.models import TrackedModel


class ImportBatch(TrackedModel):
    class Status(models.TextChoices):
        APPLIED = "APPLIED", "Applicato"
        FAILED = "FAILED", "Fallito"
        ROLLED_BACK = "ROLLED_BACK", "Annullato (rollback)"

    source_filename = models.CharField(max_length=255)
    content_hash = models.CharField(max_length=64, db_index=True, help_text="SHA-256 del file.")
    status = models.CharField(max_length=12, choices=Status.choices)
    as_of = models.DateField(help_text="Data di riferimento: sessioni con data > as_of = PIANIFICATE.")
    applied_at = models.DateTimeField(null=True, blank=True)
    report = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    snapshot = models.JSONField(
        default=dict, blank=True, help_text="Stato precedente dei progetti toccati, per il rollback (M2b)."
    )
    rolled_back_at = models.DateTimeField(null=True, blank=True)
    rolled_back_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    rolled_back_reason = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.source_filename} [{self.status}] {self.created_at:%Y-%m-%d %H:%M}"


class ImportAnomaly(TrackedModel):
    class Severity(models.TextChoices):
        INFO = "INFO", "Informazione"
        WARNING = "WARNING", "Attenzione"
        ERROR = "ERROR", "Errore"

    class Decision(models.TextChoices):
        PENDING = "", "Da decidere"
        ACCETTA = "ACCETTA", "Accetta"
        RIFIUTA = "RIFIUTA", "Rifiuta"
        MODIFICA = "MODIFICA", "Modifica"

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="anomalies")
    sheet = models.CharField(max_length=80)
    cell = models.CharField(max_length=80, blank=True)
    rule = models.CharField(max_length=10, db_index=True)
    severity = models.CharField(max_length=8, choices=Severity.choices)
    message = models.TextField()
    proposed_fix = models.TextField(blank=True)
    context = models.JSONField(default=dict, blank=True)
    fingerprint = models.CharField(max_length=64, db_index=True)
    decision = models.CharField(max_length=10, choices=Decision.choices, blank=True, default="")
    decision_note = models.TextField(blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("batch", "sheet", "rule", "cell")
        verbose_name_plural = "anomalie di import"

    def __str__(self) -> str:
        return f"{self.rule} {self.sheet}!{self.cell}"

    @property
    def requires_decision(self) -> bool:
        """Un'informazione senza correzione proposta è solo informativa: non resta «da decidere»."""
        return self.severity != self.Severity.INFO or bool(self.proposed_fix.strip())
