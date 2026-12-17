"""API v1 · RAID Log, Verbali Riunioni & Timeline Progetto (M7.B3)."""

from __future__ import annotations

import os
from typing import Any

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from api.concurrency import OptimisticLockMixin
from api.project_views import ALLOWED_EVIDENCE_EXTENSIONS
from core import capabilities
from core.exceptions import RuleViolation
from core.models import AdminAuditEvent
from core.permissions import CanReadPortfolio, IsAuthenticatedRole, can_manage_raid
from domain import sessions as session_domain
from domain import timeline as timeline_domain
from lifecycle.models import MeetingMinute, RaidItem
from projects.models import Project
from registry.models import Person

_RAID_PREFIX = {
    RaidItem.Kind.RISK: "R",
    RaidItem.Kind.ACTION: "A",
    RaidItem.Kind.ISSUE: "I",
    RaidItem.Kind.DEPENDENCY: "D",
}


def _next_raid_code(project: Project, kind: str) -> str:
    prefix = f"{_RAID_PREFIX.get(kind, 'X')}-"
    last = (
        project.raid_items.filter(code__startswith=prefix)
        .order_by("-code")
        .values_list("code", flat=True)
        .first()
    )
    if last:
        try:
            num = int(last.rsplit("-", 1)[1]) + 1
        except (IndexError, ValueError):
            num = project.raid_items.filter(kind=kind).count() + 1
    else:
        num = 1
    return f"{prefix}{num:03d}"


def _require_raid_manage(user, project: Project) -> None:
    if not can_manage_raid(user, project):
        raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation("R5", "Il progetto è chiuso: RAID e verbali non sono modificabili.")


class RaidItemSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.full_name", read_only=True, default=None)
    source_minute_title = serializers.CharField(
        source="source_minute.title", read_only=True, default=None
    )

    class Meta:
        model = RaidItem
        fields = (
            "id", "project", "kind", "code", "title", "description", "severity", "status",
            "owner", "owner_name", "due_date", "mitigation_plan", "source_minute",
            "source_minute_title", "created_at", "version",
        )  # fmt: skip
        read_only_fields = ("id", "project", "created_at", "version")
        extra_kwargs = {"code": {"required": False, "allow_blank": True}}


class MeetingMinuteSerializer(serializers.ModelSerializer):
    file_name = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    actions_count = serializers.SerializerMethodField()

    class Meta:
        model = MeetingMinute
        fields = (
            "id", "project", "meeting_date", "title", "attendees", "summary", "external_url",
            "file", "file_name", "download_url", "actions_count", "created_at", "version",
        )  # fmt: skip
        read_only_fields = ("id", "project", "created_at", "version")

    def get_file_name(self, obj) -> str | None:
        return os.path.basename(obj.file.name) if obj.file else None

    def get_download_url(self, obj) -> str | None:
        return f"/api/v1/minutes/{obj.pk}/download" if obj.file else None

    def get_actions_count(self, obj) -> int:
        return obj.actions.count()

    def validate_file(self, upload):
        if upload is None:
            return upload
        if len(upload.name) > 200:
            raise serializers.ValidationError("Nome file troppo lungo (massimo 200 caratteri).")
        ext = os.path.splitext(upload.name)[1].lower()
        if ext not in ALLOWED_EVIDENCE_EXTENSIONS:
            raise serializers.ValidationError(
                f"Tipo di file non ammesso ({ext or 'senza estensione'})."
            )
        if upload.size == 0:
            raise serializers.ValidationError("Il file è vuoto.")
        if upload.size > settings.MAX_UPLOAD_BYTES:
            raise serializers.ValidationError("File troppo grande.")
        return upload


class MinuteCreateActionSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=250)
    description = serializers.CharField(allow_blank=True, required=False, default="")
    severity = serializers.ChoiceField(
        choices=RaidItem.Severity.choices, required=False, default=RaidItem.Severity.MEDIA
    )
    owner = serializers.PrimaryKeyRelatedField(
        queryset=Person.objects.filter(active=True), allow_null=True, required=False
    )
    due_date = serializers.DateField(allow_null=True, required=False)


# ── Views: RAID ────────────────────────────────────────────────────────────


class ProjectRaidListCreateView(APIView):
    permission_classes = [IsAuthenticatedRole]

    def get(self, request, project_id) -> Response:
        if not capabilities.has_capability(request.user, capabilities.PORTFOLIO_READ):
            raise PermissionDenied()
        project = get_object_or_404(Project, pk=project_id)
        qs = project.raid_items.select_related("owner", "source_minute")
        kind = request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return Response(RaidItemSerializer(qs, many=True).data)

    def post(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        _require_raid_manage(request.user, project)
        serializer = RaidItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = (serializer.validated_data.get("code") or "").strip()
        if not code:
            code = _next_raid_code(project, serializer.validated_data["kind"])
        item = serializer.save(project=project, code=code)
        session_domain.mark_managed(project)
        AdminAuditEvent.record(
            "raid.created",
            "RaidItem",
            item.pk,
            str(item),
            {"project": project.code, "kind": item.kind, "code": item.code},
            actor=request.user,
        )
        return Response(RaidItemSerializer(item).data, status=status.HTTP_201_CREATED)


class RaidItemViewSet(
    OptimisticLockMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = RaidItem.objects.select_related("project", "owner", "source_minute")
    serializer_class = RaidItemSerializer
    permission_classes = [IsAuthenticatedRole]
    http_method_names = ["patch", "delete", "head", "options"]

    def perform_update(self, serializer) -> None:
        _require_raid_manage(self.request.user, serializer.instance.project)
        item = serializer.save()
        session_domain.mark_managed(item.project)
        AdminAuditEvent.record(
            "raid.updated",
            "RaidItem",
            item.pk,
            str(item),
            {"project": item.project.code, "status": item.status},
            actor=self.request.user,
        )

    def perform_destroy(self, instance: RaidItem) -> None:
        _require_raid_manage(self.request.user, instance.project)
        project = instance.project
        instance.delete()
        session_domain.mark_managed(project)


# ── Views: Verbali ─────────────────────────────────────────────────────────


class ProjectMinuteListCreateView(APIView):
    permission_classes = [IsAuthenticatedRole]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request, project_id) -> Response:
        if not capabilities.has_capability(request.user, capabilities.PORTFOLIO_READ):
            raise PermissionDenied()
        project = get_object_or_404(Project, pk=project_id)
        qs = project.minutes.prefetch_related("actions")
        return Response(MeetingMinuteSerializer(qs, many=True).data)

    def post(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        _require_raid_manage(request.user, project)
        serializer = MeetingMinuteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        minute = serializer.save(project=project)
        session_domain.mark_managed(project)
        AdminAuditEvent.record(
            "minute.created",
            "MeetingMinute",
            minute.pk,
            str(minute),
            {"project": project.code, "meeting_date": minute.meeting_date.isoformat()},
            actor=request.user,
        )
        return Response(MeetingMinuteSerializer(minute).data, status=status.HTTP_201_CREATED)


class MeetingMinuteViewSet(
    OptimisticLockMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = MeetingMinute.objects.select_related("project").prefetch_related("actions")
    serializer_class = MeetingMinuteSerializer
    permission_classes = [IsAuthenticatedRole]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def perform_update(self, serializer) -> None:
        _require_raid_manage(self.request.user, serializer.instance.project)
        minute = serializer.save()
        session_domain.mark_managed(minute.project)

    def perform_destroy(self, instance: MeetingMinute) -> None:
        _require_raid_manage(self.request.user, instance.project)
        project = instance.project
        if instance.file:
            instance.file.delete(save=False)
        instance.delete()
        session_domain.mark_managed(project)

    @action(detail=True, methods=["post"], url_path="create-action")
    def create_action(self, request, pk=None) -> Response:
        minute = get_object_or_404(self.get_queryset(), pk=pk)
        _require_raid_manage(request.user, minute.project)
        payload = MinuteCreateActionSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data: dict[str, Any] = payload.validated_data
        code = _next_raid_code(minute.project, RaidItem.Kind.ACTION)
        item = RaidItem.objects.create(
            project=minute.project,
            kind=RaidItem.Kind.ACTION,
            code=code,
            title=data["title"],
            description=data.get("description", ""),
            severity=data.get("severity", RaidItem.Severity.MEDIA),
            owner=data.get("owner"),
            due_date=data.get("due_date"),
            source_minute=minute,
        )
        session_domain.mark_managed(minute.project)
        AdminAuditEvent.record(
            "raid.created",
            "RaidItem",
            item.pk,
            str(item),
            {"project": minute.project.code, "kind": item.kind, "source_minute": str(minute.pk)},
            actor=request.user,
        )
        return Response(RaidItemSerializer(item).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        if not capabilities.has_capability(request.user, capabilities.PORTFOLIO_READ):
            raise PermissionDenied()
        minute = get_object_or_404(self.get_queryset(), pk=pk)
        if not minute.file:
            raise Http404("Nessun file associato.")
        response = FileResponse(
            minute.file.open("rb"),
            as_attachment=True,
            filename=os.path.basename(minute.file.name),
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


# ── View: Timeline Progetto ────────────────────────────────────────────────


class ProjectTimelineView(APIView):
    """GET /api/v1/projects/:id/timeline — feed cronologico unificato (solo whitelist)."""

    permission_classes = [CanReadPortfolio]

    def get(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        try:
            limit = max(1, min(int(request.query_params.get("limit", 100)), 500))
        except ValueError:
            limit = 100
        events = timeline_domain.build_project_timeline(project, limit=limit)
        return Response({"project_id": str(project.pk), "events": events})
