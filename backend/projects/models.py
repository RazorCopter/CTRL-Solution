"""Progetti sotto controllo (Discovery §5.3)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from catalog.models import CatalogVersion, ControlDefinition
from core.models import TrackedModel
from registry.models import ApplicationCI, ChangeOffice, Person, Supplier


class LifecyclePhase(models.TextChoices):
    """Fasi ortogonali del ciclo di vita Solution Architecture (M6.B1, Q1)."""

    INTAKE = "INTAKE", "Intake"
    ANALISI = "ANALISI", "Analisi"
    SOLUTION_DESIGN = "SOLUTION_DESIGN", "Solution Design"
    REALIZZAZIONE = "REALIZZAZIONE", "Realizzazione"
    TEST = "TEST", "Test"
    GO_LIVE = "GO_LIVE", "Go-live"
    CHIUSURA = "CHIUSURA", "Chiusura"


class Project(TrackedModel):
    class Type(models.TextChoices):
        BUSINESS = "BUSINESS", "Business"
        ITXIT = "ITxIT", "IT x IT"

    class Status(models.TextChoices):
        BOZZA = "BOZZA", "Bozza"
        ATTIVO = "ATTIVO", "Attivo"
        SOSPESO = "SOSPESO", "Sospeso"
        IN_CHIUSURA = "IN_CHIUSURA", "In chiusura"
        CHIUSO = "CHIUSO", "Chiuso"

    class TriageStatus(models.TextChoices):
        DA_VALUTARE = "DA_VALUTARE", "Da valutare"
        ACCETTATA = "ACCETTATA", "Accettata"
        RIFIUTATA = "RIFIUTATA", "Rifiutata"
        IN_ATTESA = "IN_ATTESA", "In attesa"

    class IntakePriority(models.TextChoices):
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BASSA = "BASSA", "Bassa"

    code = models.CharField(max_length=20, unique=True, help_text="SOL-AAAA-NNN (Q5)")
    demand_id = models.CharField("ID demand", max_length=60, blank=True)
    name = models.CharField(max_length=250)
    description = models.TextField(blank=True)
    change_office = models.ForeignKey(
        ChangeOffice, null=True, blank=True, on_delete=models.PROTECT, related_name="projects"
    )
    pm = models.ForeignKey(
        Person, null=True, blank=True, on_delete=models.PROTECT, related_name="projects_as_pm"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_projects",
    )
    co_architects = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="co_architect_projects"
    )
    suppliers = models.ManyToManyField(Supplier, blank=True, related_name="projects")
    type = models.CharField(max_length=10, choices=Type.choices, blank=True)
    start_date = models.DateField(null=True, blank=True)
    golive_planned_date = models.DateField(null=True, blank=True)
    end_planned_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOZZA)
    catalog_version = models.ForeignKey(
        CatalogVersion, on_delete=models.PROTECT, related_name="projects"
    )
    legacy_sheet_name = models.CharField(max_length=80, blank=True, db_index=True)
    legacy_content_hash = models.CharField(
        max_length=64, blank=True, help_text="SHA-256 del contenuto dello sheet (idempotenza import)."
    )
    managed_in_app = models.BooleanField(
        default=False,
        help_text=(
            "IL-012: l'Excel è solo bootstrap. Dal primo salvataggio da interfaccia il progetto è "
            "gestito in app e il re-import non lo aggiorna più."
        ),
    )
    # M5 B2.2: archiviazione reversibile, riservata all'Admin applicativo (domain/project_admin.py).
    # Un progetto archiviato esce dalle viste operative e dai KPI correnti, ma i PDF già emessi
    # (ReportSnapshot) restano immutabili e intatti. Nessuna FK verso l'utente (coerente con
    # ReportSnapshot/AdminAuditEvent): si copia nome/username al momento dell'azione.
    archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_reason = models.TextField(blank=True)
    archived_by_username = models.CharField(max_length=150, blank=True)
    archived_by_name = models.CharField(max_length=200, blank=True)
    # M6.B1: ciclo di vita ortogonale (Q1) e intake/anagrafica estesa.
    lifecycle_phase = models.CharField(
        max_length=20,
        choices=LifecyclePhase.choices,
        default=LifecyclePhase.INTAKE,
        db_index=True,
    )
    intake_requester = models.CharField(max_length=200, blank=True)
    intake_requested_at = models.DateField(null=True, blank=True)
    intake_reason = models.TextField(blank=True)
    intake_priority = models.CharField(
        max_length=10, choices=IntakePriority.choices, blank=True
    )
    sponsor = models.ForeignKey(
        Person,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="sponsored_projects",
    )
    triage_status = models.CharField(
        max_length=12, choices=TriageStatus.choices, default=TriageStatus.ACCETTATA
    )
    triage_notes = models.TextField(blank=True)
    # M11: aggancio al Solution Design su Distinta:Next (deploy.gbm.lan) e sottoprogetto
    distinta_sd_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    distinta_sd_url = models.URLField(max_length=500, blank=True, default="")
    subproject_name = models.CharField(max_length=160, blank=True, default="")
    redmine_project_id = models.CharField(max_length=120, blank=True, default="")
    applications = models.ManyToManyField(
        ApplicationCI, blank=True, related_name="projects"
    )
    history = HistoricalRecords()

    class Meta:
        ordering = ("code",)
        constraints = [
            models.UniqueConstraint(
                fields=("legacy_sheet_name",),
                condition=~models.Q(legacy_sheet_name=""),
                name="projects_unique_legacy_sheet",
            )
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class ProjectLink(TrackedModel):
    class Kind(models.TextChoices):
        RFC = "RFC", "RFC"
        REPO = "REPO", "Repository"
        SHAREPOINT = "SHAREPOINT", "SharePoint"
        ALTRO = "ALTRO", "Altro"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="links")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.ALTRO)
    label = models.CharField(max_length=200)
    url = models.URLField(max_length=500)
    history = HistoricalRecords()


class ProjectControl(TrackedModel):
    """Applicabilità di un controllo al progetto (da censimento)."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="controls")
    definition = models.ForeignKey(
        ControlDefinition, on_delete=models.PROTECT, related_name="project_controls"
    )
    applicable = models.BooleanField(default=True)
    na_reason = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "definition__sort_order")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "definition"), name="projects_unique_control_per_project"
            ),
            models.CheckConstraint(
                condition=models.Q(applicable=True) | ~models.Q(na_reason=""),
                name="projects_na_requires_reason",  # R7
            ),
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.definition.key.code}"


class ProjectStakeholder(TrackedModel):
    """Stakeholder coinvolti sul progetto con ruolo dedicato (M6.B1)."""

    class Role(models.TextChoices):
        SPONSOR = "SPONSOR", "Sponsor"
        PM = "PM", "Project Manager"
        EA = "EA", "Enterprise Architect"
        TA = "TA", "Technical Architect"
        SECURITY = "SECURITY", "Security"
        BUSINESS = "BUSINESS", "Business"
        FORNITORE = "FORNITORE", "Fornitore"
        ALTRO = "ALTRO", "Altro"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="stakeholders")
    person = models.ForeignKey(
        Person, on_delete=models.PROTECT, related_name="project_stakeholdings"
    )
    role = models.CharField(max_length=16, choices=Role.choices)
    notes = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ("project", "role", "person__full_name")
        constraints = [
            models.UniqueConstraint(
                fields=("project", "person", "role"),
                name="projects_unique_stakeholder_role",
            )
        ]

    def __str__(self) -> str:
        return f"{self.project.code} · {self.get_role_display()}: {self.person.full_name}"

