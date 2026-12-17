"""API v1 · Ciclo di vita E2E (M6.B2): Intake/Triage, Fasi, Gate, Assegnazioni e Stakeholder."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from api.concurrency import OptimisticLockMixin, check_expected_version
from api.project_views import ProjectDetailSerializer, ProjectListSerializer, user_label
from catalog.models import CatalogVersion
from core import capabilities
from core.models import AdminAuditEvent
from core.permissions import (
    CanReadPortfolio,
    CanSubmitIntake,
    CanTriageIntake,
    IsAuthenticatedRole,
    can_advance_lifecycle,
    can_edit_project,
)
from domain import lifecycle as lifecycle_domain
from domain import sessions as session_domain
from lifecycle.models import (
    ProjectAssignmentHistory,
    ProjectPhaseTransition,
    StageGateEvaluation,
)
from projects.models import LifecyclePhase, Project, ProjectStakeholder
from registry.models import ApplicationCI, ChangeOffice, Person, Supplier

User = get_user_model()


# ── Serializers ────────────────────────────────────────────────────────────


class IntakeCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=250)
    demand_id = serializers.CharField(max_length=60, allow_blank=True, required=False, default="")
    description = serializers.CharField(allow_blank=True, required=False, default="")
    intake_requester = serializers.CharField(max_length=200, allow_blank=True, required=False, default="")
    intake_requested_at = serializers.DateField(required=False, allow_null=True)
    intake_reason = serializers.CharField(allow_blank=True, required=False, default="")
    intake_priority = serializers.ChoiceField(
        choices=Project.IntakePriority.choices, allow_blank=True, required=False, default=""
    )
    type = serializers.ChoiceField(
        choices=Project.Type.choices, allow_blank=True, required=False, default=""
    )
    change_office = serializers.PrimaryKeyRelatedField(
        queryset=ChangeOffice.objects.filter(active=True), allow_null=True, required=False
    )
    pm = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.filter(active=True), allow_null=True, required=False
    )
    sponsor = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.filter(active=True), allow_null=True, required=False
    )
    catalog_version = serializers.PrimaryKeyRelatedField(
        queryset=CatalogVersion.objects.all(), allow_null=True, required=False
    )
    applications = serializers.PrimaryKeyRelatedField(
        queryset=ApplicationCI.objects.filter(active=True), many=True, required=False
    )
    suppliers = serializers.PrimaryKeyRelatedField(
        queryset=Supplier.objects.filter(active=True), many=True, required=False
    )
    start_date = serializers.DateField(allow_null=True, required=False)
    golive_planned_date = serializers.DateField(allow_null=True, required=False)
    end_planned_date = serializers.DateField(allow_null=True, required=False)


class IntakeTriageSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=[
            Project.TriageStatus.ACCETTATA,
            Project.TriageStatus.RIFIUTATA,
            Project.TriageStatus.IN_ATTESA,
        ]
    )
    owner = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), allow_null=True, required=False
    )
    co_architects = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), many=True, required=False
    )
    first_verification_date = serializers.DateField(allow_null=True, required=False)
    catalog_version = serializers.PrimaryKeyRelatedField(
        queryset=CatalogVersion.objects.all(), allow_null=True, required=False
    )
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class PhaseAdvanceSerializer(serializers.Serializer):
    override = serializers.BooleanField(required=False, default=False)
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class PhaseRevertSerializer(serializers.Serializer):
    target_phase = serializers.ChoiceField(choices=LifecyclePhase.choices)
    reason = serializers.CharField(allow_blank=True, default="")


class ReassignSerializer(serializers.Serializer):
    owner = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    co_architects = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), many=True, required=False
    )
    reason = serializers.CharField(allow_blank=True, required=False, default="")


class BulkPhaseItemSerializer(serializers.Serializer):
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all())
    lifecycle_phase = serializers.ChoiceField(choices=LifecyclePhase.choices)


class BulkPhaseCorrectSerializer(serializers.Serializer):
    reason = serializers.CharField(allow_blank=True, default="")
    items = BulkPhaseItemSerializer(many=True, min_length=1)


class PhaseTransitionSerializer(serializers.ModelSerializer):
    transitioned_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectPhaseTransition
        fields = (
            "id", "from_phase", "to_phase", "transitioned_at", "transitioned_by",
            "transitioned_by_name", "gate_outcome", "notes", "version",
        )  # fmt: skip

    def get_transitioned_by_name(self, obj) -> str | None:
        return user_label(obj.transitioned_by)


class StageGateSerializer(serializers.ModelSerializer):
    evaluated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StageGateEvaluation
        fields = (
            "id", "gate_code", "status", "evaluated_at", "evaluated_by",
            "evaluated_by_name", "linked_session", "checklist_snapshot", "notes", "version",
        )  # fmt: skip

    def get_evaluated_by_name(self, obj) -> str | None:
        return user_label(obj.evaluated_by)


class AssignmentHistorySerializer(serializers.ModelSerializer):
    previous_owner_name = serializers.SerializerMethodField()
    new_owner_name = serializers.SerializerMethodField()
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ProjectAssignmentHistory
        fields = (
            "id", "previous_owner", "previous_owner_name", "new_owner", "new_owner_name",
            "co_architects_snapshot", "reason", "changed_by", "changed_by_name", "changed_at",
            "version",
        )  # fmt: skip

    def get_previous_owner_name(self, obj) -> str | None:
        return user_label(obj.previous_owner)

    def get_new_owner_name(self, obj) -> str | None:
        return user_label(obj.new_owner)

    def get_changed_by_name(self, obj) -> str | None:
        return user_label(obj.changed_by)


class ProjectStakeholderSerializer(serializers.ModelSerializer):
    person_name = serializers.CharField(source="person.full_name", read_only=True)
    person_email = serializers.CharField(source="person.email", read_only=True)

    class Meta:
        model = ProjectStakeholder
        fields = ("id", "project", "person", "person_name", "person_email", "role", "notes", "version")
        read_only_fields = ("id", "project", "version")


# ── Views: Intake & Triage ─────────────────────────────────────────────────


class IntakeViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """Coda Intake & Triage (R8): `/api/v1/intake`."""

    queryset = Project.objects.filter(archived=False).select_related(
        "change_office", "pm", "owner", "sponsor", "catalog_version"
    ).prefetch_related("sessions", "applications", "suppliers", "co_architects")

    def get_permissions(self):
        if self.action == "create":
            return [CanSubmitIntake()]
        if self.action == "triage":
            return [CanTriageIntake()]
        return [CanReadPortfolio()]

    def get_serializer_class(self):
        if self.action == "create":
            return IntakeCreateSerializer
        if self.action == "triage":
            return IntakeTriageSerializer
        return ProjectListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "list":
            if self.request.query_params.get("all") != "true":
                qs = qs.filter(lifecycle_phase=LifecyclePhase.INTAKE)
            triage_status = self.request.query_params.get("triage_status")
            if triage_status:
                qs = qs.filter(triage_status=triage_status)
            priority = self.request.query_params.get("priority")
            if priority:
                qs = qs.filter(intake_priority=priority)
            office = self.request.query_params.get("office")
            if office:
                qs = qs.filter(change_office_id=office)
            q = (self.request.query_params.get("q") or "").strip()
            if q:
                qs = qs.filter(
                    Q(name__icontains=q)
                    | Q(code__icontains=q)
                    | Q(demand_id__icontains=q)
                    | Q(intake_requester__icontains=q)
                )
        return qs.order_by("-created_at", "code")

    def create(self, request, *args, **kwargs) -> Response:
        payload = IntakeCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        project = lifecycle_domain.submit_intake(payload.validated_data, request.user)
        return Response(
            ProjectDetailSerializer(project, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="triage")
    def triage(self, request, pk=None) -> Response:
        project = self.get_object()
        check_expected_version(request, project)
        payload = IntakeTriageSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = lifecycle_domain.triage_intake(
            project, request.user, **payload.validated_data
        )
        return Response(
            ProjectDetailSerializer(updated, context=self.get_serializer_context()).data
        )


# ── Views: Ciclo di vita, Fasi, Gate e Assegnazioni su Progetto ────────────


def _get_project(project_id) -> Project:
    return get_object_or_404(
        Project.objects.select_related(
            "change_office", "pm", "owner", "sponsor", "catalog_version"
        ).prefetch_related("sessions", "applications", "suppliers", "co_architects"),
        pk=project_id,
    )


class ProjectLifecycleDetailView(APIView):
    """GET /api/v1/projects/:id/lifecycle — stato fasi, transizioni, gate, assegnazioni."""

    permission_classes = [CanReadPortfolio]

    def get(self, request, project_id) -> Response:
        project = _get_project(project_id)
        idx = lifecycle_domain.PHASE_ORDER.index(project.lifecycle_phase)
        next_gate: dict[str, Any] | None = None
        if idx < len(lifecycle_domain.PHASE_ORDER) - 1:
            next_phase = lifecycle_domain.PHASE_ORDER[idx + 1]
            gate_code = lifecycle_domain.GATE_FOR_TRANSITION[(project.lifecycle_phase, next_phase)]
            next_gate = {
                "target_phase": next_phase,
                **lifecycle_domain.evaluate_gate(project, gate_code),
            }
        return Response(
            {
                "project_id": str(project.pk),
                "lifecycle_phase": project.lifecycle_phase,
                "triage_status": project.triage_status,
                "version": project.version,
                "next_gate": next_gate,
                "can_advance": can_advance_lifecycle(request.user, project),
                "can_override_gates": capabilities.has_capability(
                    request.user, capabilities.GATES_OVERRIDE
                ),
                "transitions": PhaseTransitionSerializer(
                    project.phase_transitions.select_related("transitioned_by"), many=True
                ).data,
                "gates": StageGateSerializer(
                    project.gate_evaluations.select_related("evaluated_by"), many=True
                ).data,
                "assignments": AssignmentHistorySerializer(
                    project.assignment_history.select_related(
                        "previous_owner", "new_owner", "changed_by"
                    ),
                    many=True,
                ).data,
            }
        )


class ProjectPhaseAdvanceView(APIView):
    """POST /api/v1/projects/:id/phase/advance (R9/R10)."""

    permission_classes = [IsAuthenticatedRole]

    def post(self, request, project_id) -> Response:
        project = _get_project(project_id)
        if not can_advance_lifecycle(request.user, project):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        check_expected_version(request, project)
        payload = PhaseAdvanceSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = lifecycle_domain.advance_phase(
            project, request.user, **payload.validated_data
        )
        return Response(ProjectDetailSerializer(updated, context={"request": request}).data)


class ProjectPhaseRevertView(APIView):
    """POST /api/v1/projects/:id/phase/revert (R11)."""

    permission_classes = [IsAuthenticatedRole]

    def post(self, request, project_id) -> Response:
        project = _get_project(project_id)
        if not can_advance_lifecycle(request.user, project):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        check_expected_version(request, project)
        payload = PhaseRevertSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = lifecycle_domain.revert_phase(
            project, request.user, **payload.validated_data
        )
        return Response(ProjectDetailSerializer(updated, context={"request": request}).data)


class ProjectGateEvaluateView(APIView):
    """GET /api/v1/projects/:id/gates/:gate_code (R10)."""

    permission_classes = [CanReadPortfolio]

    def get(self, request, project_id, gate_code: str) -> Response:
        project = _get_project(project_id)
        return Response(lifecycle_domain.evaluate_gate(project, gate_code))


class ProjectAssignmentView(APIView):
    """POST /api/v1/projects/:id/assignments — riassegnazione tracciata (R12, Lead/Admin)."""

    permission_classes = [IsAuthenticatedRole]

    def post(self, request, project_id) -> Response:
        if not (
            capabilities.has_capability(request.user, capabilities.EDIT_ANY_PROJECT)
            or capabilities.has_capability(request.user, capabilities.INTAKE_TRIAGE)
        ):
            raise PermissionDenied("Solo Lead Solution o Admin può riassegnare il progetto.")
        project = _get_project(project_id)
        check_expected_version(request, project)
        payload = ReassignSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        record = lifecycle_domain.reassign_project(
            project, request.user, **payload.validated_data
        )
        return Response(AssignmentHistorySerializer(record).data, status=status.HTTP_201_CREATED)


class BulkPhaseCorrectView(APIView):
    """POST /api/v1/lifecycle/phases/bulk-correct — correzione massiva fasi post-migrazione (Q6)."""

    permission_classes = [CanTriageIntake]

    def post(self, request) -> Response:
        payload = BulkPhaseCorrectSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        results = lifecycle_domain.bulk_correct_phases(
            payload.validated_data["items"],
            request.user,
            reason=payload.validated_data["reason"],
        )
        return Response({"results": results})


# ── Views: Stakeholder di Progetto ─────────────────────────────────────────


class ProjectStakeholderListCreateView(APIView):
    """GET/POST /api/v1/projects/:id/stakeholders."""

    permission_classes = [IsAuthenticatedRole]

    def get(self, request, project_id) -> Response:
        if not capabilities.has_capability(request.user, capabilities.PORTFOLIO_READ):
            raise PermissionDenied()
        project = _get_project(project_id)
        rows = project.stakeholders.select_related("person")
        return Response(ProjectStakeholderSerializer(rows, many=True).data)

    def post(self, request, project_id) -> Response:
        project = _get_project(project_id)
        if not can_edit_project(request.user, project):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        serializer = ProjectStakeholderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        stakeholder = serializer.save(project=project)
        session_domain.mark_managed(project)
        AdminAuditEvent.record(
            "project.stakeholder_added",
            "Project",
            project.pk,
            str(project),
            {"person": stakeholder.person.full_name, "role": stakeholder.role},
            actor=request.user,
        )
        return Response(ProjectStakeholderSerializer(stakeholder).data, status=status.HTTP_201_CREATED)


class ProjectStakeholderDetailViewSet(
    OptimisticLockMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """PATCH/DELETE /api/v1/stakeholders/:id con lock ottimistico e IL-012."""

    queryset = ProjectStakeholder.objects.select_related("project", "person")
    serializer_class = ProjectStakeholderSerializer
    permission_classes = [IsAuthenticatedRole]
    http_method_names = ["patch", "delete", "head", "options"]

    def _check_edit(self, request, obj: ProjectStakeholder) -> None:
        if not can_edit_project(request.user, obj.project):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")

    def perform_update(self, serializer) -> None:
        self._check_edit(self.request, serializer.instance)
        instance = serializer.save()
        session_domain.mark_managed(instance.project)

    def perform_destroy(self, instance: ProjectStakeholder) -> None:
        self._check_edit(self.request, instance)
        project = instance.project
        person_name = instance.person.full_name
        role = instance.role
        instance.delete()
        session_domain.mark_managed(project)
        AdminAuditEvent.record(
            "project.stakeholder_removed",
            "Project",
            project.pk,
            str(project),
            {"person": person_name, "role": role},
            actor=self.request.user,
        )
