"""API M2a: censimento progetti, sessioni di verifica, matrice, evidenze (Discovery §5.5-B/C/D)."""

from __future__ import annotations

import os
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.http import FileResponse, HttpResponse
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from api.concurrency import OptimisticLockMixin
from assessments.models import ControlAssessment, Evidence, Outcome, VerificationSession
from catalog.models import CatalogVersion, ControlDefinition
from core import capabilities, roles
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from core.permissions import (
    ProjectWritePermission,
    ReadOrHasCapability,
    can_approve_closure,
    can_delete_project,
    can_edit_project,
    can_execute_sessions,
    can_reopen_project,
    can_request_closure,
)
from domain import census, closure, governance, project_admin
from domain import kpi as kpi_domain
from domain import lifecycle as lifecycle_domain
from domain import sessions as session_domain
from exporters import xlsx as xlsx_export
from projects.models import LifecyclePhase, Project, ProjectControl, ProjectLink
from registry.models import ApplicationCI, ChangeOffice, Person, Supplier

User = get_user_model()
Status = VerificationSession.Status


def user_label(user: Any | None) -> str | None:
    if user is None:
        return None
    return user.get_full_name() or user.username


# ── Anagrafica architetti ──────────────────────────────────────────────────


class ArchitectSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    full_name = serializers.SerializerMethodField()

    def get_full_name(self, obj) -> str:
        return user_label(obj) or ""


class ArchitectViewSet(viewsets.ReadOnlyModelViewSet):
    """Utenti che possono essere owner/co-architetti: architetti, Lead e Admin attivi."""

    permission_classes = [ReadOrHasCapability]
    serializer_class = ArchitectSerializer
    pagination_class = None
    filterset_fields: tuple[str, ...] = ()
    search_fields = ("username", "first_name", "last_name")

    def get_queryset(self):
        eligible = [roles.SOLUTION_ARCHITECT, roles.LEAD_SOLUTION, roles.ADMIN]
        return (
            User.objects.filter(is_active=True)
            .filter(Q(groups__name__in=eligible) | Q(is_superuser=True))
            .distinct()
            .order_by("last_name", "first_name", "username")
        )


# ── Progetti ───────────────────────────────────────────────────────────────


class ProjectLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectLink
        fields = ("id", "kind", "label", "url")
        read_only_fields = ("id",)


class ProjectControlSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="definition.key.code", read_only=True)
    title = serializers.CharField(source="definition.title", read_only=True)
    full_text = serializers.CharField(source="definition.full_text", read_only=True)
    scope = serializers.CharField(source="definition.scope", read_only=True)
    priority = serializers.CharField(source="definition.priority", read_only=True)
    procedure_ref = serializers.CharField(source="definition.procedure_ref", read_only=True)
    evidence_required = serializers.BooleanField(source="definition.evidence_required", read_only=True)

    class Meta:
        model = ProjectControl
        fields = (
            "id", "definition", "code", "title", "full_text", "scope", "priority", "procedure_ref",
            "evidence_required", "applicable", "na_reason",
        )  # fmt: skip


def _next_verification(project: Project) -> dict[str, Any]:
    result = session_domain.compute_next_verification(project, project.sessions.all())
    return {"date": result.date, "state": result.state}


class ProjectListSerializer(serializers.ModelSerializer):
    change_office_name = serializers.CharField(source="change_office.name", read_only=True, default=None)
    pm_name = serializers.CharField(source="pm.full_name", read_only=True, default=None)
    owner_name = serializers.SerializerMethodField()
    catalog_version_code = serializers.CharField(source="catalog_version.code", read_only=True)
    next_verification = serializers.SerializerMethodField()
    last_verification_date = serializers.SerializerMethodField()
    sessions_executed = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = (
            "id", "code", "demand_id", "name", "status", "lifecycle_phase", "triage_status",
            "change_office", "change_office_name",
            "pm", "pm_name", "owner", "owner_name", "catalog_version_code", "legacy_sheet_name",
            "managed_in_app", "golive_planned_date", "next_verification", "last_verification_date",
            "sessions_executed", "archived", "archived_at", "archived_reason",
            "distinta_sd_id", "distinta_sd_url", "subproject_name", "redmine_project_id",
        )  # fmt: skip

    def get_owner_name(self, obj) -> str | None:
        return user_label(obj.owner)

    def get_next_verification(self, obj) -> dict[str, Any]:
        return _next_verification(obj)

    def _executed(self, obj) -> list[VerificationSession]:
        return [s for s in obj.sessions.all() if s.status == Status.ESEGUITA]

    def get_last_verification_date(self, obj):
        dates = [s.executed_date for s in self._executed(obj) if s.executed_date]
        return max(dates) if dates else None

    def get_sessions_executed(self, obj) -> int:
        return len(self._executed(obj))


class ProjectDetailSerializer(ProjectListSerializer):
    catalog_version = serializers.PrimaryKeyRelatedField(read_only=True)
    co_architects = serializers.SerializerMethodField()
    suppliers = serializers.SerializerMethodField()
    applications = serializers.SerializerMethodField()
    sponsor_name = serializers.CharField(source="sponsor.full_name", read_only=True, default=None)
    links = ProjectLinkSerializer(many=True, read_only=True)
    controls = ProjectControlSerializer(many=True, read_only=True)
    iaa = serializers.SerializerMethodField()
    last_session = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()
    can_execute = serializers.SerializerMethodField()
    can_delete = serializers.SerializerMethodField()
    delete_blockers = serializers.SerializerMethodField()
    closure = serializers.SerializerMethodField()

    class Meta(ProjectListSerializer.Meta):
        fields = (
            *ProjectListSerializer.Meta.fields,
            "description", "type", "start_date", "end_planned_date", "catalog_version",
            "sponsor", "sponsor_name", "intake_requester", "intake_requested_at", "intake_reason",
            "intake_priority", "triage_notes",
            "co_architects", "suppliers", "applications", "links", "controls", "iaa", "last_session",
            "can_edit", "can_execute", "can_delete", "delete_blockers", "closure", "version",
        )  # fmt: skip

    def get_co_architects(self, obj) -> list[dict[str, Any]]:
        return [{"id": u.pk, "name": user_label(u)} for u in obj.co_architects.all()]

    def get_suppliers(self, obj) -> list[dict[str, Any]]:
        return [{"id": str(s.pk), "name": s.name} for s in obj.suppliers.all()]

    def get_applications(self, obj) -> list[dict[str, Any]]:
        return [
            {"id": str(a.pk), "code": a.code, "name": a.name, "criticality": a.criticality}
            for a in obj.applications.all()
        ]

    def _last(self, obj) -> VerificationSession | None:
        executed = [s for s in obj.sessions.all() if s.status == Status.ESEGUITA]
        return max(executed, key=lambda s: (s.executed_date, s.seq), default=None)

    def get_iaa(self, obj) -> str | None:
        value = kpi_domain.pct(kpi_domain.session_iaa(self._last(obj)))
        return None if value is None else str(value)

    def get_last_session(self, obj) -> dict[str, Any] | None:
        last = self._last(obj)
        return None if last is None else {"id": str(last.pk), "seq": last.seq, "date": last.executed_date}

    def get_closure(self, obj) -> dict[str, Any] | None:
        c = getattr(obj, "closure", None)
        if c is None:
            return None
        return {"status": c.status, "outcome": c.outcome, "requested_at": c.requested_at, "approved_at": c.approved_at}

    def get_can_edit(self, obj) -> bool:
        return can_edit_project(self.context["request"].user, obj)

    def get_can_execute(self, obj) -> bool:
        return can_execute_sessions(self.context["request"].user, obj)

    def get_can_delete(self, obj) -> bool:
        """Solo informativo (anteprima UI): il controllo reale è lato API (`can_delete_project`)."""
        return can_delete_project(self.context["request"].user, obj) and project_admin.can_delete(obj)

    def get_delete_blockers(self, obj) -> list[str]:
        return project_admin.deletion_blockers(obj)


class ControlChoiceSerializer(serializers.Serializer):
    definition = serializers.PrimaryKeyRelatedField(queryset=ControlDefinition.objects.select_related("key"))
    applicable = serializers.BooleanField(default=True)
    na_reason = serializers.CharField(allow_blank=True, required=False, default="")


class ControlsUpdateSerializer(serializers.Serializer):
    items = ControlChoiceSerializer(many=True)


class ClosureRequestSerializer(serializers.Serializer):
    notes = serializers.CharField(allow_blank=True, required=False)
    doc_owner = serializers.PrimaryKeyRelatedField(queryset=Person.objects.filter(active=True), required=False)
    doc_due_date = serializers.DateField(required=False)


class ClosureDecisionSerializer(serializers.Serializer):
    notes = serializers.CharField(allow_blank=True, required=False)
    reason = serializers.CharField(allow_blank=True, required=False)


class ClosureReopenSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=True, required=False)
    # Obbligatoria nel dominio (R3): senza, la riapertura risponde 400 con regola R3.
    next_verification_date = serializers.DateField(required=False, allow_null=True)


class PlanBatchItemSerializer(serializers.Serializer):
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all())
    planned_date = serializers.DateField()


class PlanBatchSerializer(serializers.Serializer):
    items = PlanBatchItemSerializer(many=True, allow_empty=False)


def error_text(exc: Exception) -> str:
    """Messaggio leggibile da un errore API (anche con detail strutturato)."""
    detail = getattr(exc, "detail", None)
    while isinstance(detail, (dict, list)) and detail:
        detail = next(iter(detail.values())) if isinstance(detail, dict) else detail[0]
    return str(detail or exc)


class DistintaCISerializer(serializers.Serializer):
    id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    name = serializers.CharField(max_length=200)


class DistintaCIField(serializers.Field):
    """CI di Distinta: stringa (solo nome, formato storico) oppure `{id, name}` (id Distinta)."""

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if isinstance(data, str):
            data = {"name": data}
        if not isinstance(data, dict):
            raise serializers.ValidationError("Atteso un nome o un oggetto {id, name}.")
        serializer = DistintaCISerializer(data=data)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def to_representation(self, value: Any) -> Any:  # write-only: non serializzato
        return value


class ProjectInputMixin(serializers.Serializer):
    """Campi comuni a creazione e modifica."""

    name = serializers.CharField(max_length=250)
    description = serializers.CharField(allow_blank=True, required=False)
    demand_id = serializers.CharField(max_length=60, allow_blank=True, required=False)
    type = serializers.ChoiceField(choices=Project.Type.choices, allow_blank=True, required=False)
    change_office = serializers.PrimaryKeyRelatedField(queryset=ChangeOffice.objects.filter(active=True))
    pm = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.filter(active=True), allow_null=True, required=False
    )
    owner = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), required=False
    )
    co_architects = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), many=True, required=False
    )
    suppliers = serializers.PrimaryKeyRelatedField(
        queryset=Supplier.objects.filter(active=True), many=True, required=False
    )
    start_date = serializers.DateField(allow_null=True, required=False)
    golive_planned_date = serializers.DateField(allow_null=True, required=False)
    end_planned_date = serializers.DateField(allow_null=True, required=False)
    distinta_sd_id = serializers.IntegerField(allow_null=True, required=False, min_value=1)
    distinta_sd_url = serializers.URLField(max_length=500, allow_blank=True, required=False)
    subproject_name = serializers.CharField(max_length=160, allow_blank=True, required=False)
    redmine_project_id = serializers.CharField(max_length=120, allow_blank=True, required=False)
    distinta_cis = serializers.ListField(child=DistintaCIField(), required=False, write_only=True)
    links = ProjectLinkSerializer(many=True, required=False)


class ProjectCreateSerializer(ProjectInputMixin):
    catalog_version = serializers.PrimaryKeyRelatedField(
        queryset=CatalogVersion.objects.filter(status=CatalogVersion.Status.PUBLISHED), required=False
    )
    first_verification_date = serializers.DateField()
    controls = ControlChoiceSerializer(many=True, required=False)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Il nome del progetto è obbligatorio.")
        return value

    def validate_pm(self, value):
        if value is not None and value.kind != Person.Kind.PM:
            raise serializers.ValidationError("La persona selezionata non è un Project Manager.")
        return value


class ProjectUpdateSerializer(ProjectInputMixin, serializers.ModelSerializer):
    status = serializers.ChoiceField(choices=Project.Status.choices, required=False)
    applications = serializers.PrimaryKeyRelatedField(
        queryset=ApplicationCI.objects.filter(active=True), many=True, required=False
    )
    # M12 T4: motivo del cambio owner/co-architetti sui progetti non BOZZA (R12).
    reason = serializers.CharField(allow_blank=True, required=False, write_only=True)

    class Meta:
        model = Project
        fields = (
            "name", "description", "demand_id", "type", "change_office", "pm", "sponsor", "owner",
            "co_architects", "suppliers", "applications", "start_date", "golive_planned_date",
            "end_planned_date", "distinta_sd_id", "distinta_sd_url", "subproject_name",
            "redmine_project_id", "distinta_cis", "links", "status", "reason",
        )  # fmt: skip

    def _needs_reassignment(self, attrs: dict[str, Any]) -> bool:
        """True se il PATCH cambia davvero owner o co-architetti di un progetto non BOZZA.

        Il wizard di modifica rimanda sempre gli stessi valori: conta solo la differenza reale."""
        project: Project = self.instance
        if project.status == Project.Status.BOZZA:
            return False
        new_owner = attrs.get("owner")
        if new_owner is not None and new_owner.pk != project.owner_id:
            return True
        if "co_architects" in attrs:
            current = {u.pk for u in project.co_architects.all()}
            return {u.pk for u in attrs["co_architects"]} != current
        return False

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        project: Project = self.instance
        census.validate_dates(
            attrs.get("start_date", project.start_date),
            attrs.get("golive_planned_date", project.golive_planned_date),
            attrs.get("end_planned_date", project.end_planned_date),
        )
        user = self.context["request"].user
        new_owner = attrs.get("owner")
        if (
            new_owner is not None
            and new_owner.pk != project.owner_id
            and not capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT)
        ):
            raise PermissionDenied("Solo un Lead può cambiare l'architetto responsabile.")
        if self._needs_reassignment(attrs) and len((attrs.get("reason") or "").strip()) < 5:
            raise RuleViolation(
                "R12",
                "Per cambiare owner o co-architetti indica il motivo (almeno 5 caratteri) (R12).",
                field="reason",
            )
        return attrs

    @transaction.atomic
    def update(self, instance: Project, validated: dict[str, Any]) -> Project:
        reason = validated.pop("reason", "")
        if self._needs_reassignment(validated):
            # M12 T4: nessun cambio owner/co-architetti "silenzioso": passa da R12 (storico + audit).
            lifecycle_domain.reassign_project(
                instance,
                self.context["request"].user,
                owner=validated.pop("owner", None) or instance.owner,
                co_architects=validated.pop("co_architects", None),
                reason=reason,
            )
            instance.refresh_from_db()
        co_architects = validated.pop("co_architects", None)
        suppliers = validated.pop("suppliers", None)
        applications = validated.pop("applications", None)
        distinta_cis = validated.pop("distinta_cis", None)
        links = validated.pop("links", None)
        new_status = validated.pop("status", None)
        if new_status is not None:
            session_domain.change_project_status(instance, new_status)
        for name, value in validated.items():
            setattr(instance, name, value)
        session_domain.mark_managed(instance)  # IL-012: salvataggio da interfaccia
        instance.save()
        if co_architects is not None:
            instance.co_architects.set(co_architects)
        if suppliers is not None:
            instance.suppliers.set(suppliers)
        if applications is not None:
            instance.applications.set(applications)
        if distinta_cis is not None:
            self.distinta_sync = census.sync_distinta_cis(instance, distinta_cis)
        if links is not None:
            instance.links.all().delete()
            for link in links:
                ProjectLink.objects.create(project=instance, **{k: v for k, v in link.items() if k != "id"})
        return instance


# ── Sessioni ───────────────────────────────────────────────────────────────


class EvidenceSerializer(serializers.ModelSerializer):
    uploaded_by_name = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = Evidence
        fields = (
            "id", "kind", "title", "url", "file_name", "download_url", "uploaded_by_name", "created_at",
        )  # fmt: skip

    def get_uploaded_by_name(self, obj) -> str | None:
        return user_label(obj.uploaded_by)

    def get_file_name(self, obj) -> str | None:
        return os.path.basename(obj.file.name) if obj.file else None

    def get_download_url(self, obj) -> str | None:
        return f"/api/v1/evidences/{obj.pk}/download" if obj.file else None


class AssessmentSerializer(serializers.ModelSerializer):
    code = serializers.CharField(source="project_control.definition.key.code", read_only=True)
    title = serializers.CharField(source="project_control.definition.title", read_only=True)
    full_text = serializers.CharField(source="project_control.definition.full_text", read_only=True)
    scope = serializers.CharField(source="project_control.definition.scope", read_only=True)
    priority = serializers.CharField(source="project_control.definition.priority", read_only=True)
    evidence_required = serializers.BooleanField(
        source="project_control.definition.evidence_required", read_only=True
    )
    applicable = serializers.BooleanField(source="project_control.applicable", read_only=True)
    previous_outcome = serializers.SerializerMethodField()
    action_owner_name = serializers.CharField(source="action_owner.full_name", read_only=True, default=None)
    evidences = EvidenceSerializer(many=True, read_only=True)
    debt = serializers.SerializerMethodField()
    board = serializers.SerializerMethodField()

    class Meta:
        model = ControlAssessment
        fields = (
            "id", "code", "title", "full_text", "scope", "priority", "evidence_required", "applicable",
            "outcome", "previous_outcome", "note", "action_owner", "action_owner_name", "due_date",
            "changed_vs_previous", "evidences", "debt", "board", "version",
        )  # fmt: skip

    def get_debt(self, obj) -> dict[str, Any] | None:
        d = obj.technical_debt
        if d is None:
            return None
        return {
            "id": str(d.pk), "external_id": d.external_id, "status": d.status, "due_date": d.due_date,
            "owner_name": d.owner.full_name if d.owner else None,
        }  # fmt: skip

    def get_board(self, obj) -> dict[str, Any] | None:
        b = obj.board_escalation
        if b is None:
            return None
        return {"id": str(b.pk), "status": b.status, "reference": b.reference, "decision_date": b.decision_date}

    def get_previous_outcome(self, obj) -> str | None:
        return self.context.get("baseline", {}).get(obj.project_control_id)


def _iaa_text(session: VerificationSession) -> str | None:
    value = kpi_domain.pct(kpi_domain.session_iaa(session))
    return None if value is None else str(value)


def _counts(session: VerificationSession) -> dict[str, int]:
    counts = dict.fromkeys(Outcome.values, 0)
    for assessment in session.assessments.all():
        counts[assessment.outcome] += 1
    return counts


class SessionSerializer(serializers.ModelSerializer):
    architect_name = serializers.SerializerMethodField()
    pm_name = serializers.CharField(source="pm_snapshot.full_name", read_only=True, default=None)
    change_office_name = serializers.CharField(
        source="change_office_snapshot.name", read_only=True, default=None
    )
    copied_from_seq = serializers.IntegerField(source="copied_from.seq", read_only=True, default=None)
    counts = serializers.SerializerMethodField()
    changed_count = serializers.SerializerMethodField()
    iaa = serializers.SerializerMethodField()

    class Meta:
        model = VerificationSession
        fields = (
            "id", "seq", "status", "lifecycle_phase", "planned_date", "executed_date", "architect", "architect_name",
            "pm_name", "change_office_name", "next_verification_date", "summary", "copied_from_seq",
            "counts", "changed_count", "iaa", "version",
        )  # fmt: skip
        read_only_fields = fields

    def get_architect_name(self, obj) -> str | None:
        return user_label(obj.architect)

    def get_counts(self, obj) -> dict[str, int]:
        return _counts(obj)

    def get_changed_count(self, obj) -> int:
        return sum(a.changed_vs_previous for a in obj.assessments.all())

    def get_iaa(self, obj) -> str | None:
        value = kpi_domain.pct(kpi_domain.session_iaa(obj))
        return None if value is None else str(value)


class SessionDetailSerializer(SessionSerializer):
    project = serializers.SerializerMethodField()
    assessments = serializers.SerializerMethodField()
    can_execute = serializers.SerializerMethodField()
    r4_gaps = serializers.SerializerMethodField()
    can_attach = serializers.SerializerMethodField()
    evidence_removal = serializers.SerializerMethodField()

    class Meta(SessionSerializer.Meta):
        fields = (
            *SessionSerializer.Meta.fields, "project", "assessments", "can_execute", "can_attach",
            "evidence_removal", "r4_gaps",
        )  # fmt: skip
        read_only_fields = fields

    def get_project(self, obj) -> dict[str, Any]:
        p = obj.project
        return {"id": str(p.pk), "code": p.code, "name": p.name, "status": p.status}

    def get_assessments(self, obj) -> list[dict[str, Any]]:
        rows = (
            obj.assessments.select_related(
                "project_control__definition__key", "action_owner", "technical_debt__owner", "board_escalation"
            )
            .prefetch_related("evidences__uploaded_by")
            .order_by("project_control__definition__sort_order")
        )
        context = {**self.context, "baseline": session_domain.baseline_outcomes(obj)}
        return AssessmentSerializer(rows, many=True, context=context).data

    def get_can_execute(self, obj) -> bool:
        return (
            obj.status == Status.PIANIFICATA
            and can_execute_sessions(self.context["request"].user, obj.project)
        )


    def get_r4_gaps(self, obj) -> list[dict[str, str]]:
        """R4: esiti non conformi senza debito/escalation (solo sessioni aperte)."""
        if obj.status != Status.PIANIFICATA:
            return []
        return [{"assessment": str(g.assessment_id), "code": g.code, "need": g.need} for g in governance.r4_gaps(obj)]

    def get_can_attach(self, obj) -> bool:
        """IL-022: le evidenze si aggiungono anche a sessione eseguita (non annullata/chiusa)."""
        return (
            obj.status != Status.ANNULLATA
            and obj.project.status != Project.Status.CHIUSO
            and can_execute_sessions(self.context["request"].user, obj.project)
        )

    def get_evidence_removal(self, obj) -> str:
        """"free" = l'owner su sessione aperta; "reason" = Lead con motivo su sessione eseguita."""
        user = self.context["request"].user
        if obj.project.status == Project.Status.CHIUSO or obj.status == Status.ANNULLATA:
            return "none"
        if obj.status == Status.PIANIFICATA:
            return "free" if can_execute_sessions(user, obj.project) else "none"
        return "reason" if capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT) else "none"


class SessionUpdateSerializer(serializers.Serializer):
    planned_date = serializers.DateField(required=False)
    architect = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), required=False)
    summary = serializers.CharField(allow_blank=True, required=False)
    lifecycle_phase = serializers.ChoiceField(choices=LifecyclePhase.choices, required=False)


class PlanSessionSerializer(serializers.Serializer):
    planned_date = serializers.DateField()
    architect = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), required=False)


class AssessmentItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    expected_version = serializers.IntegerField(required=False)
    outcome = serializers.ChoiceField(choices=Outcome.choices, required=False)
    note = serializers.CharField(allow_blank=True, required=False)
    action_owner = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.filter(active=True), allow_null=True, required=False
    )
    due_date = serializers.DateField(allow_null=True, required=False)


class SaveAssessmentsSerializer(serializers.Serializer):
    items = AssessmentItemSerializer(many=True)


class ExecuteSessionSerializer(serializers.Serializer):
    executed_date = serializers.DateField()
    next_verification_date = serializers.DateField(allow_null=True, required=False)
    summary = serializers.CharField(allow_blank=True, required=False)


# ── ViewSet ────────────────────────────────────────────────────────────────


class ProjectViewSet(OptimisticLockMixin, viewsets.ModelViewSet):
    permission_classes = [ProjectWritePermission]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_fields = ("status", "change_office", "managed_in_app", "archived")
    search_fields = ("code", "name")
    creates_project = True
    session_actions = ("sessions",)
    action_permissions = {
        "closure_request": can_request_closure,
        "closure_approve": can_approve_closure,
        "closure_reject": can_approve_closure,
        "closure_close": can_approve_closure,
        "closure_reopen": can_reopen_project,
        "destroy": can_delete_project,
        "archive": can_delete_project,
        "unarchive": can_delete_project,
    }

    def get_queryset(self):
        qs = Project.objects.select_related("change_office", "pm", "owner", "catalog_version").prefetch_related(
            "sessions"
        )
        if self.action in ("retrieve", "partial_update", "update", "create"):
            qs = qs.prefetch_related(
                "co_architects", "suppliers", "links", "controls__definition__key"
            )
        # M5 B2.2: gli archiviati escono dalle viste operative di default (elenco), ma restano
        # raggiungibili per id (dettaglio, azioni) e con ?archived=true (filtro esplicito).
        if self.action == "list" and self.request.query_params.get("archived") is None:
            qs = qs.filter(archived=False)
        # Le richieste/ticket ancora in fase INTAKE (BOZZA, TKT-AAAA-NNN) vivono in /intake e non
        # compaiono nella lista /progetti finché non vengono promossi dal triage (Gate G1).
        if self.action == "list" and self.request.query_params.get("include_intake") != "true":
            qs = qs.exclude(lifecycle_phase=LifecyclePhase.INTAKE, status=Project.Status.BOZZA)
        return qs

    def get_serializer_class(self):
        return {
            "list": ProjectListSerializer,
            "create": ProjectCreateSerializer,
            "partial_update": ProjectUpdateSerializer,
            "update": ProjectUpdateSerializer,
        }.get(self.action, ProjectDetailSerializer)

    def _detail(self, project: Project) -> dict[str, Any]:
        fresh = self.get_queryset().get(pk=project.pk)
        self._etag_instance = fresh
        return ProjectDetailSerializer(fresh, context=self.get_serializer_context()).data

    def create(self, request, *args, **kwargs) -> Response:
        serializer = ProjectCreateSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        owner = data.get("owner") or request.user
        if owner.pk != request.user.pk and not capabilities.has_capability(
            request.user, capabilities.EDIT_ANY_PROJECT
        ):
            raise PermissionDenied("Puoi censire progetti solo a tuo nome: solo un Lead può assegnarli ad altri.")
        data["owner"] = owner
        data.setdefault(
            "catalog_version",
            CatalogVersion.objects.filter(status=CatalogVersion.Status.PUBLISHED)
            .order_by(F("published_at").desc(nulls_last=True), "-code")
            .first(),
        )
        project = census.create_project(data)
        return Response(self._detail(project), status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs) -> Response:
        instance = self.get_object()  # include il controllo If-Match / expected_version
        if instance.status == Project.Status.CHIUSO:
            raise RuleViolation("R5", "Il progetto è chiuso: sola lettura.")
        data = request.data.copy()
        data.pop("expected_version", None)
        serializer = ProjectUpdateSerializer(
            instance, data=data, partial=True, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        payload = dict(self._detail(instance))
        distinta_sync = getattr(serializer, "distinta_sync", None)
        if distinta_sync is not None:  # campo opzionale: solo se la richiesta ha sincronizzato i CI
            payload["distinta_sync"] = distinta_sync
        return Response(payload)

    def destroy(self, request, *args, **kwargs) -> Response:
        """M5 B2.2: eliminazione definitiva, solo Admin (`projects.delete`), solo senza storico
        protetto (`domain.project_admin.deletion_blockers`); motivo obbligatorio (>=5 caratteri)."""
        project = self.get_object()
        reason = str(request.data.get("reason") or "")
        project_admin.hard_delete_project(project, user=request.user, reason=reason)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="archive")
    def archive(self, request, pk=None) -> Response:
        """M5 B2.2: archiviazione reversibile per i progetti con storico da conservare."""
        project = self.get_object()
        reason = str(request.data.get("reason") or "")
        project_admin.archive_project(project, user=request.user, reason=reason)
        return Response(self._detail(project))

    @action(detail=True, methods=["post"], url_path="unarchive")
    def unarchive(self, request, pk=None) -> Response:
        project = self.get_object()
        project_admin.unarchive_project(project, user=request.user)
        return Response(self._detail(project))

    @action(detail=True, methods=["get", "post"], url_path="sessions")
    def sessions(self, request, pk=None) -> Response:
        project = self.get_object()
        if request.method == "GET":
            rows = project.sessions.select_related(
                "architect", "pm_snapshot", "change_office_snapshot", "copied_from"
            ).prefetch_related("assessments")
            return Response(SessionSerializer(rows, many=True, context=self.get_serializer_context()).data)
        payload = PlanSessionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        session = session_domain.plan_session(
            project,
            payload.validated_data["planned_date"],
            architect=payload.validated_data.get("architect"),
        )
        detail = SessionDetailSerializer(session, context=self.get_serializer_context())
        return Response(detail.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["patch"], url_path="controls")
    def controls(self, request, pk=None) -> Response:
        """IL-023: applicabilità dei controlli dal progetto (vale dalla sessione successiva)."""
        project = self.get_object()
        data = request.data.copy()
        data.pop("expected_version", None)
        payload = ControlsUpdateSerializer(data=data)
        payload.is_valid(raise_exception=True)
        census.set_applicability(project, payload.validated_data["items"])
        return Response(self._detail(project))

    @action(detail=False, methods=["post"], url_path="plan-batch")
    def plan_batch(self, request) -> Response:
        """IL-024: pianifica in blocco la prossima verifica dei progetti che ne sono privi."""
        payload = PlanBatchSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        results = []
        for item in payload.validated_data["items"]:
            project, date = item["project"], item["planned_date"]
            row = {"project": str(project.pk), "code": project.code, "ok": False, "error": None}
            try:
                if not can_execute_sessions(request.user, project):
                    raise PermissionDenied("Non puoi pianificare verifiche per questo progetto.")
                with transaction.atomic():
                    session = session_domain.plan_or_reschedule(project, date)
                row.update(ok=True, session=str(session.pk), planned_date=date)
            except (RuleViolation, PermissionDenied) as exc:
                row["error"] = error_text(exc)
            results.append(row)
        done = sum(r["ok"] for r in results)
        AdminAuditEvent.record("sessions.plan_batch", "Project", "", f"{done}/{len(results)} progetti")
        return Response({"results": results, "planned": done, "failed": len(results) - done})

    # ── Chiusura (R5) ─────────────────────────────────────────────────────

    @action(detail=True, methods=["get"], url_path="closure")
    def closure_state(self, request, pk=None) -> Response:
        project = self.get_object()
        stored = getattr(project, "closure", None)
        return Response(
            {
                "project_status": project.status,
                "checklist": closure.build_checklist(project) if project.status != Project.Status.CHIUSO else (stored.checklist if stored else None),
                "closure": None
                if stored is None
                else {
                    "status": stored.status, "outcome": stored.outcome, "notes": stored.notes,
                    "decision_notes": stored.decision_notes, "requested_at": stored.requested_at,
                    "approved_at": stored.approved_at,
                    "requested_by": user_label(stored.requested_by), "approved_by": user_label(stored.approved_by),
                },
                "can_request": project.status == Project.Status.ATTIVO
                and can_request_closure(request.user, project),
                "can_decide": project.status == Project.Status.IN_CHIUSURA
                and can_approve_closure(request.user, project),
                # Chiusura diretta in un passo (v1.2): chi può chiudere è chi oggi approva
                # (Lead/Admin, `closure.approve`) — niente passaggio intermedio IN_CHIUSURA.
                "can_close": project.status == Project.Status.ATTIVO
                and can_approve_closure(request.user, project),
                "can_reopen": project.status == Project.Status.CHIUSO
                and can_reopen_project(request.user, project),
            }
        )  # fmt: skip

    @action(detail=True, methods=["post"], url_path="closure/request")
    def closure_request(self, request, pk=None) -> Response:
        project = self.get_object()
        payload = ClosureRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        doc_debts = None
        if "doc_owner" in data or "doc_due_date" in data:
            if "doc_owner" not in data or "doc_due_date" not in data:
                raise RuleViolation("R5", "Per il debito DOC indica owner e scadenza.", field="doc_owner")
            doc_debts = {"owner": data["doc_owner"], "due_date": data["doc_due_date"]}
        closure.request_closure(project, request.user, notes=data.get("notes", ""), doc_debts=doc_debts)
        return Response(self._detail(project))

    @action(detail=True, methods=["post"], url_path="closure/approve")
    def closure_approve(self, request, pk=None) -> Response:
        project = self.get_object()
        payload = ClosureDecisionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        closure.approve_closure(project, request.user, notes=payload.validated_data.get("notes", ""))
        return Response(self._detail(project))

    @action(detail=True, methods=["post"], url_path="closure/reject")
    def closure_reject(self, request, pk=None) -> Response:
        project = self.get_object()
        payload = ClosureDecisionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        closure.reject_closure(project, request.user, reason=payload.validated_data.get("reason", ""))
        return Response(self._detail(project))

    @action(detail=True, methods=["post"], url_path="closure/close")
    def closure_close(self, request, pk=None) -> Response:
        """Chiusura diretta in un passo (v1.2): stessa checklist R5, nessuno stato intermedio."""
        project = self.get_object()
        payload = ClosureRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        doc_debts = None
        if "doc_owner" in data or "doc_due_date" in data:
            if "doc_owner" not in data or "doc_due_date" not in data:
                raise RuleViolation("R5", "Per il debito DOC indica owner e scadenza.", field="doc_owner")
            doc_debts = {"owner": data["doc_owner"], "due_date": data["doc_due_date"]}
        closure.close_project(project, request.user, notes=data.get("notes", ""), doc_debts=doc_debts)
        return Response(self._detail(project))

    @action(detail=True, methods=["post"], url_path="closure/reopen")
    def closure_reopen(self, request, pk=None) -> Response:
        """Riapertura di un progetto CHIUSO, riservata all'Admin (`projects.reopen`)."""
        project = self.get_object()
        payload = ClosureReopenSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        closure.reopen_project(
            project,
            request.user,
            reason=payload.validated_data.get("reason", ""),
            next_verification_date=payload.validated_data.get("next_verification_date"),
        )
        return Response(self._detail(project))

    # ── Export Excel ──────────────────────────────────────────────────────

    def _xlsx(self, request, data: bytes, filename: str, label: str) -> HttpResponse:
        if not capabilities.has_capability(request.user, capabilities.EXPORT_DATA):
            raise PermissionDenied("Non hai il permesso di esportare i dati.")
        AdminAuditEvent.record("export.run", "Project", "", label, {"file": filename, "bytes": len(data)})
        response = HttpResponse(data, content_type=xlsx_export.XLSX_CONTENT_TYPE)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    @action(detail=True, methods=["get"], url_path="export")
    def export_project(self, request, pk=None) -> HttpResponse:
        """Excel del singolo progetto: anagrafica, matrice, sessioni, esiti, debiti, Board, evidenze."""
        project = self.get_object()
        if not capabilities.has_capability(request.user, capabilities.EXPORT_DATA):
            raise PermissionDenied("Non hai il permesso di esportare i dati.")
        data = xlsx_export.project_workbook(project)
        return self._xlsx(request, data, f"{project.code}.xlsx", project.code)

    @action(detail=False, methods=["get"], url_path="export", pagination_class=None)
    def export_portfolio(self, request) -> HttpResponse:
        """Excel del portafoglio (stessi filtri dell'elenco): progetti, heatmap, debiti, Board, scadenzario."""
        if not capabilities.has_capability(request.user, capabilities.EXPORT_DATA):
            raise PermissionDenied("Non hai il permesso di esportare i dati.")
        projects = list(self.filter_queryset(self.get_queryset()).order_by("code"))
        data = xlsx_export.portfolio_workbook(projects)
        stamp = session_domain.today().strftime("%Y%m%d")
        return self._xlsx(request, data, f"portafoglio-{stamp}.xlsx", f"{len(projects)} progetti")

    @action(detail=True, methods=["get"], url_path="matrix")
    def matrix(self, request, pk=None) -> Response:
        project = self.get_object()
        sessions = list(
            project.sessions.exclude(status=Status.ANNULLATA).order_by("seq").prefetch_related(
                "assessments__project_control__definition__key"
            )
        )
        controls = list(
            project.controls.select_related("definition__key").order_by("definition__sort_order")
        )
        cells: dict[str, dict[str, Any]] = {c.definition.key.code: {} for c in controls}
        for session in sessions:
            for a in session.assessments.all():
                code = a.project_control.definition.key.code
                cells.setdefault(code, {})[str(session.pk)] = {
                    "outcome": a.outcome,
                    "note": a.note,
                    "changed": a.changed_vs_previous,
                }
        return Response(
            {
                "sessions": [
                    {
                        "id": str(s.pk),
                        "seq": s.seq,
                        "status": s.status,
                        "date": s.executed_date or s.planned_date,
                        "iaa": _iaa_text(s) if s.status == Status.ESEGUITA else None,
                    }
                    for s in sessions
                ],
                "controls": [
                    {
                        "code": c.definition.key.code,
                        "title": c.definition.title,
                        "full_text": c.definition.full_text,
                        "scope": c.definition.scope,
                        "priority": c.definition.priority,
                        "applicable": c.applicable,
                        "na_reason": c.na_reason,
                    }
                    for c in controls
                ],
                "cells": cells,
            }
        )


class SessionViewSet(
    OptimisticLockMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [ProjectWritePermission]
    http_method_names = ["get", "post", "patch", "head", "options"]
    session_actions = ("partial_update", "update", "save", "execute", "cancel")
    queryset = VerificationSession.objects.select_related(
        "project__owner", "project__pm", "project__change_office", "architect", "copied_from"
    )
    serializer_class = SessionDetailSerializer

    def _detail(self, session: VerificationSession) -> dict[str, Any]:
        fresh = self.get_queryset().get(pk=session.pk)
        self._etag_instance = fresh
        return SessionDetailSerializer(fresh, context=self.get_serializer_context()).data

    def update(self, request, *args, **kwargs) -> Response:
        session = self.get_object()
        data = request.data.copy()
        data.pop("expected_version", None)
        payload = SessionUpdateSerializer(data=data)
        payload.is_valid(raise_exception=True)
        session_domain.update_session(session, **payload.validated_data)
        return Response(self._detail(session))

    @action(detail=True, methods=["post"], url_path="save")
    def save(self, request, pk=None) -> Response:
        session = self.get_object()
        payload = SaveAssessmentsSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        session_domain.save_assessments(session, payload.validated_data["items"])
        return Response(self._detail(session))

    @action(detail=True, methods=["post"], url_path="execute")
    def execute(self, request, pk=None) -> Response:
        session = self.get_object()
        payload = ExecuteSessionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        done, upcoming = session_domain.execute_session(session, **payload.validated_data)
        context = self.get_serializer_context()
        return Response(
            {
                "session": self._detail(done),
                "next_session": (
                    SessionSerializer(self.get_queryset().get(pk=upcoming.pk), context=context).data
                    if upcoming
                    else None
                ),
            }
        )

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None) -> Response:
        session = self.get_object()
        session_domain.cancel_session(session)
        return Response(self._detail(session))


ALLOWED_EVIDENCE_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md",
    ".png", ".jpg", ".jpeg", ".msg", ".eml", ".zip",
}  # fmt: skip


class EvidenceInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=250)
    url = serializers.URLField(max_length=500, required=False, allow_blank=True)
    file = serializers.FileField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        url, upload = attrs.get("url", ""), attrs.get("file")
        if bool(url) == bool(upload):
            raise serializers.ValidationError(
                "Indica un link oppure carica un file (uno solo dei due)."
            )
        if upload is not None:
            # M5 B1: whitelist server-side per estensione (mai per Content-Type dichiarato dal
            # browser, che l'utente controlla); nome file, dimensione e file vuoto validati qui.
            # Il path traversal nel nome (es. "../../etc/passwd") e' gia' impedito da Django:
            # FileSystemStorage normalizza il nome con `get_valid_name` e la risoluzione finale
            # del path con `safe_join` rifiuta ogni tentativo di uscire da MEDIA_ROOT
            # (`SuspiciousFileOperation`), verificato in `test_m5_evidence_upload.py`.
            if len(upload.name) > 200:
                raise serializers.ValidationError({"file": "Nome file troppo lungo (massimo 200 caratteri)."})
            extension = os.path.splitext(upload.name)[1].lower()
            if extension not in ALLOWED_EVIDENCE_EXTENSIONS:
                raise serializers.ValidationError({"file": f"Tipo di file non ammesso ({extension or 'senza estensione'})."})
            if upload.size == 0:
                raise serializers.ValidationError({"file": "Il file è vuoto."})
            if upload.size > settings.MAX_UPLOAD_BYTES:
                raise serializers.ValidationError({"file": "File troppo grande."})
        return attrs


class AssessmentViewSet(viewsets.GenericViewSet):
    """Solo le evidenze di un esito: `assessments/{id}/evidences`."""

    permission_classes = [ProjectWritePermission]
    queryset = ControlAssessment.objects.select_related("session__project")
    session_actions = ("evidences",)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="evidences",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def evidences(self, request, pk=None) -> Response:
        assessment = self.get_object()
        if request.method == "GET":
            return Response(EvidenceSerializer(assessment.evidences.all(), many=True).data)
        if assessment.session.status == Status.ANNULLATA:
            raise RuleViolation("R1", "La sessione è annullata: non si possono aggiungere evidenze.")
        if assessment.session.project.status == Project.Status.CHIUSO:
            raise RuleViolation("R5", "Il progetto è chiuso: le evidenze non si modificano.")
        payload = EvidenceInputSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        evidence = Evidence.objects.create(
            assessment=assessment,
            kind=Evidence.Kind.FILE if data.get("file") else Evidence.Kind.LINK,
            title=data["title"].strip(),
            url=data.get("url", ""),
            file=data.get("file") or "",
            uploaded_by=request.user,
        )
        session_domain.mark_managed(assessment.session.project)
        return Response(EvidenceSerializer(evidence).data, status=status.HTTP_201_CREATED)


class EvidenceViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    permission_classes = [ProjectWritePermission]
    queryset = Evidence.objects.select_related("assessment__session__project")
    session_actions = ("destroy",)

    def destroy(self, request, *args, **kwargs) -> Response:
        """IL-022: su una sessione eseguita le evidenze si aggiungono soltanto; toglierle è
        riservato al Lead, con motivo, e finisce in audit (imposto qui, non solo in interfaccia)."""
        evidence = self.get_object()
        session = evidence.assessment.session
        project = session.project
        if project.status == Project.Status.CHIUSO:
            raise RuleViolation("R5", "Il progetto è chiuso: le evidenze non si modificano.")
        data = request.data if isinstance(request.data, dict) else {}
        reason = str(data.get("reason") or "").strip()
        if session.status == Status.ESEGUITA:
            if not capabilities.has_capability(request.user, capabilities.EDIT_ANY_PROJECT):
                raise PermissionDenied("Su una sessione eseguita solo il Lead può rimuovere un'evidenza.")
            if len(reason) < 5:
                raise RuleViolation("R1", "Indica il motivo della rimozione (almeno 5 caratteri).", field="reason")
        AdminAuditEvent.record(
            "evidence.removed",
            "Evidence",
            evidence.pk,
            evidence.title,
            {
                "reason": reason,
                "project": project.code,
                "session": session.seq,
                "session_status": session.status,
                "kind": evidence.kind,
                "url": evidence.url,
                "file": os.path.basename(evidence.file.name) if evidence.file else "",
            },
        )
        if evidence.file:
            evidence.file.delete(save=False)
        evidence.delete()
        session_domain.mark_managed(project)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        evidence = self.get_object()
        if not evidence.file:
            raise RuleViolation("EVD", "Questa evidenza è un link: non ha un file da scaricare.")
        response = FileResponse(
            evidence.file.open("rb"), as_attachment=True, filename=os.path.basename(evidence.file.name)
        )
        # Coerente con il download dei report (M4 B3): mai far "indovinare" al browser un
        # content-type diverso da quello dichiarato.
        response["X-Content-Type-Options"] = "nosniff"
        return response

