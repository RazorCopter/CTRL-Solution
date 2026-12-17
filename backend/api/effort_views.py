"""API v1 · Effort del Solution (M8.B1, R13, IL-043)."""

from __future__ import annotations

import datetime as dt

from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from api.concurrency import OptimisticLockMixin
from api.project_views import user_label
from core import capabilities
from core.exceptions import RuleViolation
from core.permissions import (
    CanViewAggregateEffort,
    CanViewTeamEffort,
    IsAuthenticatedRole,
    can_edit_project,
)
from domain import effort as effort_domain
from lifecycle.models import EffortActivity, EffortEntry
from projects.models import Project


def _parse_date(value: str | None, field: str) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise RuleViolation("DATE", f"Data non valida ({value}).", field=field) from exc


class EffortEntrySerializer(serializers.ModelSerializer):
    project_code = serializers.CharField(source="project.code", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True)
    user_name = serializers.SerializerMethodField()
    activity_label = serializers.CharField(source="get_activity_display", read_only=True)

    class Meta:
        model = EffortEntry
        fields = (
            "id", "project", "project_code", "project_name", "user", "user_name",
            "work_date", "activity", "activity_label", "hours", "notes", "created_at", "version",
        )  # fmt: skip
        read_only_fields = fields

    def get_user_name(self, obj) -> str | None:
        return user_label(obj.user)


class EffortEntryCreateSerializer(serializers.Serializer):
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.filter(archived=False))
    work_date = serializers.DateField()
    activity = serializers.ChoiceField(choices=EffortActivity.choices)
    hours = serializers.DecimalField(max_digits=5, decimal_places=2)
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class EffortEntryUpdateSerializer(serializers.Serializer):
    work_date = serializers.DateField(required=False)
    activity = serializers.ChoiceField(choices=EffortActivity.choices, required=False)
    hours = serializers.DecimalField(max_digits=5, decimal_places=2, required=False)
    notes = serializers.CharField(allow_blank=True, required=False)


class EffortEstimateUpsertSerializer(serializers.Serializer):
    activity = serializers.ChoiceField(choices=EffortActivity.choices)
    planned_hours = serializers.DecimalField(max_digits=7, decimal_places=2)
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class EffortEntryViewSet(
    OptimisticLockMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """CRUD consuntivi effort (`/api/v1/effort/entries`)."""

    queryset = EffortEntry.objects.select_related("project", "user")
    serializer_class = EffortEntrySerializer
    permission_classes = [IsAuthenticatedRole]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        can_team = capabilities.has_capability(user, capabilities.EFFORT_VIEW_TEAM)
        if not can_team:
            # Correzione #4: senza effort.view_team si vedono SOLO le proprie righe
            qs = qs.filter(user=user)
        else:
            user_param = self.request.query_params.get("user")
            if user_param:
                qs = qs.filter(user_id=user_param)

        project_id = self.request.query_params.get("project")
        if project_id:
            qs = qs.filter(project_id=project_id)
        activity = self.request.query_params.get("activity")
        if activity:
            qs = qs.filter(activity=activity)
        date_from = _parse_date(self.request.query_params.get("from"), "from")
        date_to = _parse_date(self.request.query_params.get("to"), "to")
        if date_from:
            qs = qs.filter(work_date__gte=date_from)
        if date_to:
            qs = qs.filter(work_date__lte=date_to)
        return qs.order_by("-work_date", "-created_at")

    def create(self, request, *args, **kwargs) -> Response:
        if not capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        payload = EffortEntryCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        entry = effort_domain.log_effort(
            payload.validated_data["project"],
            request.user,
            work_date=payload.validated_data["work_date"],
            activity=payload.validated_data["activity"],
            hours=payload.validated_data["hours"],
            notes=payload.validated_data.get("notes", ""),
        )
        return Response(EffortEntrySerializer(entry).data, status=status.HTTP_201_CREATED)

    def _check_entry_write(self, request, entry: EffortEntry) -> None:
        if not capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        if entry.user_id != request.user.pk and not capabilities.has_capability(
            request.user, capabilities.EFFORT_VIEW_TEAM
        ):
            raise PermissionDenied("Puoi modificare o eliminare solo le tue registrazioni effort.")

    def update(self, request, *args, **kwargs) -> Response:
        entry = self.get_object()
        self._check_entry_write(request, entry)
        data = request.data.copy()
        data.pop("expected_version", None)
        payload = EffortEntryUpdateSerializer(data=data)
        payload.is_valid(raise_exception=True)
        updated = effort_domain.update_effort_entry(entry, request.user, payload.validated_data)
        self._etag_instance = updated
        return Response(EffortEntrySerializer(updated).data)

    def perform_destroy(self, instance: EffortEntry) -> None:
        self._check_entry_write(self.request, instance)
        effort_domain.delete_effort_entry(instance, self.request.user)


class ProjectEffortView(APIView):
    """GET/PUT /api/v1/projects/:id/effort — aggregato stime/consuntivo e stima per attività."""

    def get_permissions(self):
        if self.request.method == "PUT":
            return [IsAuthenticatedRole()]
        return [CanViewAggregateEffort()]

    def get(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        date_from = _parse_date(request.query_params.get("from"), "from")
        date_to = _parse_date(request.query_params.get("to"), "to")
        summary = effort_domain.project_effort_summary(project, date_from=date_from, date_to=date_to)
        can_team = capabilities.has_capability(request.user, capabilities.EFFORT_VIEW_TEAM)
        if can_team:
            entries_qs = project.effort_entries.select_related("user")
        elif capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN):
            entries_qs = project.effort_entries.filter(user=request.user).select_related("user")
        else:
            entries_qs = project.effort_entries.none()
        return Response(
            {
                **summary,
                "entries": EffortEntrySerializer(entries_qs[:50], many=True).data,
                "can_log": capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN),
                "can_edit_estimates": can_edit_project(request.user, project)
                and capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN),
            }
        )

    def put(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        if not (
            capabilities.has_capability(request.user, capabilities.EFFORT_LOG_OWN)
            and can_edit_project(request.user, project)
        ):
            raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
        payload = EffortEstimateUpsertSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        effort_domain.upsert_effort_estimate(project, request.user, **payload.validated_data)
        return Response(effort_domain.project_effort_summary(project))


class TeamEffortView(APIView):
    """GET /api/v1/effort/team — carico fattuale per persona (SOLO Lead/Admin, IL-043)."""

    permission_classes = [CanViewTeamEffort]

    def get(self, request) -> Response:
        date_from = _parse_date(request.query_params.get("from"), "from")
        date_to = _parse_date(request.query_params.get("to"), "to")
        return Response(effort_domain.team_workload_summary(date_from=date_from, date_to=date_to))
