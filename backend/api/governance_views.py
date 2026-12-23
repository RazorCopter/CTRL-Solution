"""API M2b: debiti tecnici, decisioni Board, scadenzario dei rientri (Discovery §5.5-F, R4)."""

from __future__ import annotations

from typing import Any

from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from api.concurrency import OptimisticLockMixin
from assessments.models import BoardDecision, ControlAssessment, TechnicalDebt
from catalog.models import ControlKey
from core.exceptions import RuleViolation
from core.permissions import (
    ProjectWritePermission,
    can_decide_board,
    can_manage_debts,
    can_record_board,
)
from domain import governance
from lifecycle.models import ArchitecturalDecision, StandardDerogation
from projects.models import Project
from registry.models import Person


class DebtSerializer(serializers.ModelSerializer):
    project_code = serializers.CharField(source="project.code", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True)
    control_code = serializers.CharField(source="control_key.code", read_only=True, default=None)
    origin_adr_code = serializers.CharField(source="origin_adr.code", read_only=True, default=None)
    origin_derogation_ref = serializers.CharField(
        source="origin_derogation.standard_ref", read_only=True, default=None
    )
    origin_label = serializers.CharField(read_only=True)
    owner_name = serializers.CharField(source="owner.full_name", read_only=True, default=None)
    overdue = serializers.SerializerMethodField()
    days_to_due = serializers.SerializerMethodField()
    bucket = serializers.SerializerMethodField()

    class Meta:
        model = TechnicalDebt
        fields = (
            "id", "project", "project_code", "project_name", "origin_kind", "origin_label",
            "control_code", "origin_adr", "origin_adr_code", "origin_derogation",
            "origin_derogation_ref", "category", "severity", "remediation_plan",
            "external_id", "description", "owner", "owner_name", "due_date", "status",
            "closed_at", "overdue", "days_to_due", "bucket", "version",
        )  # fmt: skip
        read_only_fields = fields

    def _today(self):
        return timezone.localdate()

    def get_overdue(self, obj) -> bool:
        return bool(
            obj.status == TechnicalDebt.Status.APERTO and obj.due_date and obj.due_date < self._today()
        )

    def get_days_to_due(self, obj) -> int | None:
        return (obj.due_date - self._today()).days if obj.due_date else None

    def get_bucket(self, obj) -> str:
        return governance.bucket_of(obj.due_date, self._today())


class DebtCreateSerializer(serializers.Serializer):
    origin_kind = serializers.ChoiceField(
        choices=TechnicalDebt.OriginKind.choices,
        required=False,
        default=TechnicalDebt.OriginKind.CONTROL,
    )
    assessment = serializers.PrimaryKeyRelatedField(
        queryset=ControlAssessment.objects.select_related("session__project", "project_control__definition__key"),
        required=False,
    )
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all(), required=False)
    control = serializers.SlugRelatedField(
        slug_field="code", queryset=ControlKey.objects.all(), required=False, allow_null=True
    )
    origin_adr = serializers.PrimaryKeyRelatedField(
        queryset=ArchitecturalDecision.objects.select_related("project"),
        required=False,
        allow_null=True,
    )
    origin_derogation = serializers.PrimaryKeyRelatedField(
        queryset=StandardDerogation.objects.select_related("project"),
        required=False,
        allow_null=True,
    )
    category = serializers.ChoiceField(
        choices=TechnicalDebt.Category.choices, allow_blank=True, required=False, default=""
    )
    severity = serializers.ChoiceField(
        choices=TechnicalDebt.Severity.choices,
        required=False,
        default=TechnicalDebt.Severity.MEDIA,
    )
    remediation_plan = serializers.CharField(allow_blank=True, required=False, default="")
    external_id = serializers.CharField(max_length=40, allow_blank=True, required=False)
    description = serializers.CharField(allow_blank=True, required=False)
    owner = serializers.PrimaryKeyRelatedField(queryset=Person.objects.filter(active=True))
    due_date = serializers.DateField()
    # Sorgente della scrittura (M12 · 5c): con REDMINE + external_id la scadenza passata è ammessa.
    source = serializers.ChoiceField(
        choices=sorted(governance.DEBT_SOURCES), required=False, default=governance.SOURCE_CTRL, write_only=True
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        origin = attrs.get("origin_kind", TechnicalDebt.OriginKind.CONTROL)
        if origin == TechnicalDebt.OriginKind.CONTROL:
            if "assessment" not in attrs and not (attrs.get("project") and attrs.get("control")):
                raise serializers.ValidationError("Indica l'esito oppure progetto e controllo.")
        elif origin == TechnicalDebt.OriginKind.ADR:
            if not attrs.get("origin_adr"):
                raise serializers.ValidationError({"origin_adr": "Indica l'ADR di origine (R14)."})
        elif origin == TechnicalDebt.OriginKind.DEROGATION:
            if not attrs.get("origin_derogation"):
                raise serializers.ValidationError(
                    {"origin_derogation": "Indica la deroga di origine (R14)."}
                )
        else:  # MANUAL
            if not attrs.get("project"):
                raise serializers.ValidationError({"project": "Indica il progetto."})
        return attrs


class DebtUpdateSerializer(serializers.Serializer):
    external_id = serializers.CharField(max_length=40, allow_blank=True, required=False)
    description = serializers.CharField(allow_blank=True, required=False)
    category = serializers.ChoiceField(
        choices=TechnicalDebt.Category.choices, allow_blank=True, required=False
    )
    severity = serializers.ChoiceField(choices=TechnicalDebt.Severity.choices, required=False)
    remediation_plan = serializers.CharField(allow_blank=True, required=False)
    owner = serializers.PrimaryKeyRelatedField(queryset=Person.objects.filter(active=True), required=False)
    due_date = serializers.DateField(required=False)
    source = serializers.ChoiceField(
        choices=sorted(governance.DEBT_SOURCES), required=False, default=governance.SOURCE_CTRL, write_only=True
    )


class DebtViewSet(
    OptimisticLockMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [ProjectWritePermission]
    serializer_class = DebtSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_fields = ("project", "status", "owner", "origin_kind", "severity", "category")
    search_fields = (
        "external_id",
        "description",
        "project__code",
        "project__name",
        "control_key__code",
        "origin_adr__code",
        "origin_derogation__standard_ref",
    )
    action_permissions = {
        "partial_update": can_manage_debts,
        "close": can_manage_debts,
        "destroy": can_manage_debts,
    }

    def get_queryset(self):
        qs = TechnicalDebt.objects.select_related(
            "project", "control_key", "origin_adr", "origin_derogation", "owner"
        )
        if self.request.query_params.get("overdue") in ("1", "true"):
            qs = qs.filter(status=TechnicalDebt.Status.APERTO, due_date__lt=timezone.localdate())
        return qs.order_by("due_date", "project__code")

    def create(self, request, *args, **kwargs) -> Response:
        payload = DebtCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        origin = data.get("origin_kind", TechnicalDebt.OriginKind.CONTROL)
        assessment = data.get("assessment")
        origin_adr = data.get("origin_adr")
        origin_derogation = data.get("origin_derogation")

        if assessment is not None:
            project = assessment.session.project
        elif origin == TechnicalDebt.OriginKind.ADR and origin_adr is not None:
            project = data.get("project") or origin_adr.project
        elif origin == TechnicalDebt.OriginKind.DEROGATION and origin_derogation is not None:
            project = data.get("project") or origin_derogation.project
        else:
            project = data["project"]

        if not can_manage_debts(request.user, project):
            raise PermissionDenied("Non puoi registrare debiti tecnici su questo progetto.")

        control = (
            assessment.project_control.definition.key
            if assessment is not None
            else data.get("control")
        )
        if (
            origin == TechnicalDebt.OriginKind.CONTROL
            and assessment is None
            and not project.controls.filter(definition__key=control, applicable=True).exists()
        ):
            raise serializers.ValidationError(
                {"control": "Il controllo non è applicabile a questo progetto."}
            )
        debt = governance.create_debt(
            project,
            control,
            owner=data["owner"],
            due_date=data["due_date"],
            external_id=data.get("external_id", ""),
            description=data.get("description", ""),
            assessment=assessment,
            origin_kind=origin,
            origin_adr=origin_adr,
            origin_derogation=origin_derogation,
            category=data.get("category", ""),
            severity=data.get("severity", TechnicalDebt.Severity.MEDIA),
            remediation_plan=data.get("remediation_plan", ""),
            source=data.get("source", governance.SOURCE_CTRL),
        )
        return Response(DebtSerializer(debt, context=self.get_serializer_context()).data, status=201)

    def partial_update(self, request, *args, **kwargs) -> Response:
        debt = self.get_object()
        data = request.data.copy()
        data.pop("expected_version", None)
        payload = DebtUpdateSerializer(data=data)
        payload.is_valid(raise_exception=True)
        changes = dict(payload.validated_data)
        source = changes.pop("source", governance.SOURCE_CTRL)
        debt = governance.update_debt(debt, changes, source=source)
        self._etag_instance = debt
        return Response(DebtSerializer(debt, context=self.get_serializer_context()).data)

    def perform_destroy(self, instance: TechnicalDebt) -> None:
        governance.delete_debt(instance)

    @action(detail=True, methods=["post"], url_path="close")
    def close(self, request, pk=None) -> Response:
        debt = self.get_object()
        note = str(request.data.get("note", "")) if isinstance(request.data, dict) else ""
        debt = governance.close_debt(debt, note)
        return Response(DebtSerializer(debt, context=self.get_serializer_context()).data)

    @action(detail=False, methods=["get"], url_path="schedule", pagination_class=None)
    def schedule(self, request) -> Response:
        """Scadenzario dei rientri: debiti aperti e rientri indicati sugli esiti, per scadenza."""
        projects = Project.objects.exclude(status=Project.Status.CHIUSO)
        project_id = request.query_params.get("project")
        if project_id:
            projects = projects.filter(pk=project_id)
        rows = governance.schedule_rows(projects.order_by("code"))
        buckets: dict[str, int] = {}
        for row in rows:
            buckets[row["bucket"]] = buckets.get(row["bucket"], 0) + 1
        return Response({"rows": rows, "buckets": buckets})


class BoardSerializer(serializers.ModelSerializer):
    project_code = serializers.CharField(source="project.code", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True)
    control_code = serializers.CharField(source="control_key.code", read_only=True)
    decided_by_name = serializers.SerializerMethodField()

    def get_decided_by_name(self, obj) -> str | None:
        user = obj.updated_by if obj.status != BoardDecision.Status.IN_ATTESA else None
        return (user.get_full_name() or user.username) if user else None

    class Meta:
        model = BoardDecision
        fields = (
            "id", "project", "project_code", "project_name", "control_code", "status",
            "decision_date", "reference", "notes", "decided_by_name", "version",
        )  # fmt: skip
        read_only_fields = fields


class BoardCreateSerializer(serializers.Serializer):
    assessment = serializers.PrimaryKeyRelatedField(
        queryset=ControlAssessment.objects.select_related("session__project", "project_control__definition__key")
    )
    notes = serializers.CharField(allow_blank=True, required=False)


class BoardDecideSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=BoardDecision.Status.choices)
    decision_date = serializers.DateField(required=False)
    reference = serializers.CharField(allow_blank=True, required=False)
    notes = serializers.CharField(allow_blank=True, required=False)
    reason = serializers.CharField(allow_blank=True, required=False, help_text="Obbligatorio se si modifica una decisione già presa.")


class BoardViewSet(
    OptimisticLockMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [ProjectWritePermission]
    serializer_class = BoardSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    filterset_fields = ("project", "status")
    search_fields = ("project__code", "project__name", "control_key__code", "reference")
    # l'escalation la richiede l'architetto (create, `board.record`); la decisione solo il Lead (IL-030)
    action_permissions = {"partial_update": can_decide_board}

    def get_queryset(self):
        return BoardDecision.objects.select_related("project", "control_key").order_by("-created_at")

    def create(self, request, *args, **kwargs) -> Response:
        payload = BoardCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        assessment = payload.validated_data["assessment"]
        if not can_record_board(request.user, assessment.session.project):
            raise PermissionDenied("Non puoi registrare escalation su questo progetto.")
        decision = governance.escalate(assessment, payload.validated_data.get("notes", ""))
        return Response(BoardSerializer(decision).data, status=201)

    def partial_update(self, request, *args, **kwargs) -> Response:
        decision = self.get_object()
        data = request.data.copy()
        data.pop("expected_version", None)
        payload = BoardDecideSerializer(data=data)
        payload.is_valid(raise_exception=True)
        values = payload.validated_data
        if "status" not in values:
            raise RuleViolation("R4", "Indica l'esito della decisione.", field="status")
        decision = governance.decide_board(
            decision,
            values["status"],
            decision_date=values.get("decision_date"),
            reference=values.get("reference", ""),
            notes=values.get("notes", ""),
            reason=values.get("reason", ""),
        )
        self._etag_instance = decision
        return Response(BoardSerializer(decision).data)
