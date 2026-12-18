"""Modelli di base: tracciatura, concorrenza ottimistica, parametri KPI, audit."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from simple_history.models import HistoricalRecords

from core.current_user import get_current_user


class RoleCapabilityOverride(models.Model):
    """Fonte persistente delle capability effettive per i ruoli applicativi."""

    role = models.CharField(max_length=64)
    capability = models.CharField(max_length=64)
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("role", "capability"), name="core_unique_role_capability"
            )
        ]
        ordering = ("role", "capability")

    def __str__(self) -> str:
        return f"{self.role}: {self.capability}={self.enabled}"


class AdminAuditEvent(models.Model):
    """Audit applicativo delle operazioni amministrative e di import, senza segreti."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admin_audit_events",
    )
    actor_username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=32)
    target_id = models.CharField(max_length=128, blank=True)
    target_label = models.CharField(max_length=150, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self) -> str:
        return f"{self.created_at.isoformat()} {self.actor_username or '-'} {self.action}"

    @classmethod
    def record(
        cls,
        action: str,
        target_type: str,
        target_id: Any = "",
        target_label: str = "",
        details: dict[str, Any] | None = None,
        actor: Any | None = None,
    ) -> AdminAuditEvent:
        actor = actor or get_current_user()
        return cls.objects.create(
            actor=actor if actor is not None and actor.pk else None,
            actor_username=getattr(actor, "username", "") or "",
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            target_label=target_label[:150],
            details=details or {},
        )


class TrackedModel(models.Model):
    """Base di tutte le entità: UUID, timestamp, autore, versione per il locking."""

    id = models.UUIDField(primary_key=True, editable=False, default=uuid.uuid4)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="creato da",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="modificato da",
    )
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        user = get_current_user()
        if self.id is None:
            self.id = uuid.uuid4()
        if self._state.adding:
            if user is not None and self.created_by_id is None:
                self.created_by = user
        else:
            self.version = (self.version or 0) + 1
        if user is not None:
            self.updated_by = user
        super().save(*args, **kwargs)


class KpiSettings(TrackedModel):
    """Parametri KPI configurabili (riga singola, Discovery §5.3/§5.4)."""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    weight_blocking = models.PositiveSmallIntegerField(
        default=2, verbose_name="peso BLOCCANTE (IAA ponderato)"
    )
    weight_non_blocking = models.PositiveSmallIntegerField(
        default=1, verbose_name="peso NON BLOCCANTE (IAA ponderato)"
    )
    readiness_days = models.PositiveSmallIntegerField(
        default=30, verbose_name="soglia readiness go-live (gg)"
    )
    coverage_days = models.PositiveSmallIntegerField(
        default=45, verbose_name="finestra copertura verifiche (gg)"
    )
    history = HistoricalRecords()

    class Meta:
        verbose_name = "parametri KPI"
        verbose_name_plural = "parametri KPI"

    def __str__(self) -> str:
        return "Parametri KPI"

    def clean(self) -> None:
        for field in ("weight_blocking", "weight_non_blocking", "readiness_days", "coverage_days"):
            if getattr(self, field) <= 0:
                raise ValidationError({field: "Deve essere maggiore di zero."})

    @property
    def weights(self) -> dict[str, Decimal]:
        return {
            "BLOCCANTE": Decimal(self.weight_blocking),
            "NON_BLOCCANTE": Decimal(self.weight_non_blocking),
        }

    @classmethod
    def get_solo(cls) -> KpiSettings:
        obj, _ = cls.objects.get_or_create(singleton=True)
        return obj


class UserRedmineSettings(TrackedModel):
    """Impostazioni personali di integrazione Redmine (URL, API Key cifrata, progetti/tracker)."""

    class ConnectionMode(models.TextChoices):
        AUTO = "AUTO", "Automatica (Bridge se presente, altrimenti diretta)"
        BRIDGE = "BRIDGE", "Estensione Browser (Redmine Bridge)"
        DIRECT = "DIRECT", "Diretta dal server (Intranet)"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="redmine_settings",
    )
    base_url = models.URLField(max_length=300, blank=True, default="https://redmine.gbm.lan")
    api_key_encrypted = models.TextField(blank=True, default="")
    api_key_last4 = models.CharField(max_length=8, blank=True, default="")
    sa_project = models.CharField(max_length=120, blank=True, default="richieste-sa")
    sa_tracker_id = models.CharField(max_length=30, blank=True, default="259")
    debt_project = models.CharField(max_length=120, blank=True, default="gestione-debito-tecnico")
    debt_tracker_id = models.CharField(max_length=30, blank=True, default="")
    connection_mode = models.CharField(
        max_length=12, choices=ConnectionMode.choices, default=ConnectionMode.AUTO
    )
    history = HistoricalRecords(excluded_fields=["api_key_encrypted"])

    class Meta:
        verbose_name = "impostazioni Redmine utente"
        verbose_name_plural = "impostazioni Redmine utenti"

    def __str__(self) -> str:
        return f"Redmine settings ({self.user})"
