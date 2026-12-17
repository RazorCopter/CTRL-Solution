"""Anagrafiche: fornitori, uffici change, persone (Discovery §5.3)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from core.models import TrackedModel


class Supplier(TrackedModel):
    name = models.CharField(max_length=200, unique=True)
    active = models.BooleanField(default=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class ChangeOffice(TrackedModel):
    class Kind(models.TextChoices):
        INTERNO = "INTERNO", "Interno"
        FORNITORE = "FORNITORE", "Fornitore"

    name = models.CharField(max_length=250)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.INTERNO)
    supplier = models.ForeignKey(
        Supplier, null=True, blank=True, on_delete=models.PROTECT, related_name="offices"
    )
    aliases = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)
    legacy_label = models.CharField(
        max_length=300, blank=True, help_text="Voce originale in Excel (foglio Dati, colonna C)."
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("name", "kind"), name="registry_office_unique_name_kind"),
            models.CheckConstraint(
                condition=models.Q(kind="INTERNO", supplier__isnull=True)
                | models.Q(kind="FORNITORE"),
                name="registry_office_supplier_only_for_fornitore",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class Person(TrackedModel):
    class Kind(models.TextChoices):
        PM = "PM", "Project Manager"
        ARCHITETTO = "ARCHITETTO", "Architetto"
        ALTRO = "ALTRO", "Altro"

    full_name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="person",
    )
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.PM)
    active = models.BooleanField(default=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("full_name",)
        verbose_name_plural = "persone"
        constraints = [
            models.UniqueConstraint(fields=("full_name", "kind"), name="registry_person_unique_name_kind")
        ]

    def __str__(self) -> str:
        return self.full_name


class ApplicationCI(TrackedModel):
    """Anagrafica applicazioni / Configuration Item impattati dai progetti (M6.B1)."""

    class Criticality(models.TextChoices):
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BASSA = "BASSA", "Bassa"

    code = models.CharField(max_length=40, unique=True, help_text="Codice CMDB/APM univoco.")
    name = models.CharField(max_length=200)
    domain_area = models.CharField(max_length=120, blank=True)
    criticality = models.CharField(
        max_length=10, choices=Criticality.choices, default=Criticality.MEDIA
    )
    active = models.BooleanField(default=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("code",)
        verbose_name = "Applicazione / CI"
        verbose_name_plural = "Applicazioni / CI"

    def __str__(self) -> str:
        return f"{self.code} · {self.name}"

