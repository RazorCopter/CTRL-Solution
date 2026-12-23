"""API v1 · Deliverable Architetturali (M7.B1): Solution Design, ADR, Integrazioni, Deroghe."""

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

from api.concurrency import OptimisticLockMixin, check_expected_version
from api.project_views import ALLOWED_EVIDENCE_EXTENSIONS, user_label
from core import capabilities
from core.exceptions import RuleViolation
from core.permissions import (
    CanApproveDeliverables,
    IsAuthenticatedRole,
    can_manage_deliverables,
)
from domain import deliverables as deliv_domain
from lifecycle.models import (
    ArchitecturalDecision,
    ProjectIntegration,
    SolutionDesign,
    StandardDerogation,
)
from projects.models import Project

# ── Serializers ────────────────────────────────────────────────────────────


class SolutionDesignSerializer(serializers.ModelSerializer):
    approved_by_name = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = SolutionDesign
        fields = (
            "id", "project", "version_label", "title", "status", "document_url", "file",
            "file_name", "download_url", "approved_by", "approved_by_name", "approved_at",
            "notes", "created_at", "version",
        )  # fmt: skip
        read_only_fields = (
            "id", "project", "status", "approved_by", "approved_by_name", "approved_at",
            "created_at", "version",
        )  # fmt: skip

    def get_approved_by_name(self, obj) -> str | None:
        return user_label(obj.approved_by)

    def get_file_name(self, obj) -> str | None:
        return os.path.basename(obj.file.name) if obj.file else None

    def get_download_url(self, obj) -> str | None:
        return f"/api/v1/designs/{obj.pk}/download" if obj.file else None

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


class DesignApproveSerializer(serializers.Serializer):
    approve = serializers.BooleanField(default=True)
    notes = serializers.CharField(allow_blank=True, required=False, default="")


class ArchitecturalDecisionSerializer(serializers.ModelSerializer):
    decided_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ArchitecturalDecision
        fields = (
            "id", "project", "code", "title", "status", "context", "options_considered",
            "decision", "consequences", "decided_at", "decided_by", "decided_by_name",
            "created_at", "version",
        )  # fmt: skip
        read_only_fields = ("id", "project", "decided_by", "decided_by_name", "created_at", "version")
        extra_kwargs = {"code": {"required": False, "allow_blank": True}}

    def get_decided_by_name(self, obj) -> str | None:
        return user_label(obj.decided_by)


class ProjectIntegrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectIntegration
        fields = (
            "id", "project", "source_system", "target_system", "protocol", "direction",
            "status", "description", "created_at", "version",
        )  # fmt: skip
        read_only_fields = ("id", "project", "created_at", "version")


class StandardDerogationSerializer(serializers.ModelSerializer):
    """`status` in lettura è lo stato *effettivo*: una deroga APPROVATA con scadenza passata è
    esposta come SCADUTA (calcolo lazy, M12 · Task 3). Lo stato persistito è in `stored_status`."""

    is_expired = serializers.SerializerMethodField()
    stored_status = serializers.CharField(source="status", read_only=True)

    class Meta:
        model = StandardDerogation
        fields = (
            "id", "project", "standard_ref", "title", "rationale", "risk_mitigation",
            "status", "stored_status", "is_expired", "expiry_date", "board_decision",
            "created_at", "version",
        )  # fmt: skip
        read_only_fields = ("id", "project", "status", "created_at", "version")

    def get_is_expired(self, obj) -> bool:
        return deliv_domain.derogation_is_expired(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["status"] = deliv_domain.derogation_effective_status(instance)
        return data


class DerogationDecideSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            StandardDerogation.Status.APPROVATA,
            StandardDerogation.Status.RESPINTA,
            StandardDerogation.Status.RIENTRATA,
            StandardDerogation.Status.SCADUTA,
        ]
    )
    notes = serializers.CharField(allow_blank=True, required=False, default="")


# ── Helpers permessi ───────────────────────────────────────────────────────


def _require_read(user) -> None:
    if not capabilities.has_capability(user, capabilities.PORTFOLIO_READ):
        raise PermissionDenied("Operazione non consentita per il tuo ruolo.")


def _require_manage(user, project: Project) -> None:
    if not can_manage_deliverables(user, project):
        raise PermissionDenied("Operazione non consentita per il tuo ruolo.")
    if project.status == Project.Status.CHIUSO:
        raise RuleViolation("R5", "Il progetto è chiuso: i deliverable non sono modificabili.")


class _BaseProjectChildListCreateView(APIView):
    permission_classes = [IsAuthenticatedRole]
    model = None
    serializer_class = None
    audit_created = ""

    def get(self, request, project_id) -> Response:
        _require_read(request.user)
        project = get_object_or_404(Project, pk=project_id)
        qs = self.model.objects.filter(project=project)
        return Response(self.serializer_class(qs, many=True).data)

    def post(self, request, project_id) -> Response:
        project = get_object_or_404(Project, pk=project_id)
        _require_manage(request.user, project)
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = self._save(serializer, project, request.user)
        deliv_domain.mark_deliverable_change(project, self.audit_created, instance, request.user)
        return Response(self.serializer_class(instance).data, status=status.HTTP_201_CREATED)

    def _save(self, serializer, project: Project, user: Any):
        return serializer.save(project=project)


class _BaseDeliverableDetailViewSet(
    OptimisticLockMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticatedRole]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    audit_updated = ""
    audit_deleted = ""

    def perform_update(self, serializer) -> None:
        _require_manage(self.request.user, serializer.instance.project)
        instance = serializer.save()
        deliv_domain.mark_deliverable_change(
            instance.project, self.audit_updated, instance, self.request.user
        )

    def perform_destroy(self, instance) -> None:
        _require_manage(self.request.user, instance.project)
        project = instance.project
        deliv_domain.mark_deliverable_change(
            project, self.audit_deleted, instance, self.request.user
        )
        if getattr(instance, "file", None):
            instance.file.delete(save=False)
        instance.delete()


# ── Views specifiche ───────────────────────────────────────────────────────


class ProjectSolutionDesignListCreateView(_BaseProjectChildListCreateView):
    model = SolutionDesign
    serializer_class = SolutionDesignSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    audit_created = "deliverable.design_created"


class SolutionDesignViewSet(_BaseDeliverableDetailViewSet):
    queryset = SolutionDesign.objects.select_related("project", "approved_by")
    serializer_class = SolutionDesignSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    audit_updated = "deliverable.design_updated"
    audit_deleted = "deliverable.design_deleted"

    def perform_update(self, serializer) -> None:
        design = serializer.instance
        _require_manage(self.request.user, design.project)
        # M12 · Task 3: la modifica di un SD approvato ne invalida l'approvazione (dominio).
        deliv_domain.update_solution_design(design, serializer.validated_data, self.request.user)
        deliv_domain.mark_deliverable_change(
            design.project, self.audit_updated, design, self.request.user
        )

    @action(
        detail=True,
        methods=["post"],
        url_path="approve",
        permission_classes=[CanApproveDeliverables],
    )
    def approve(self, request, pk=None) -> Response:
        design = get_object_or_404(self.get_queryset(), pk=pk)
        check_expected_version(request, design)
        payload = DesignApproveSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = deliv_domain.approve_solution_design(
            design, request.user, **payload.validated_data
        )
        return Response(SolutionDesignSerializer(updated).data)

    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        _require_read(request.user)
        design = get_object_or_404(self.get_queryset(), pk=pk)
        if not design.file:
            raise Http404("Nessun file associato.")
        response = FileResponse(
            design.file.open("rb"),
            as_attachment=True,
            filename=os.path.basename(design.file.name),
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class ProjectAdrListCreateView(_BaseProjectChildListCreateView):
    model = ArchitecturalDecision
    serializer_class = ArchitecturalDecisionSerializer
    audit_created = "deliverable.adr_created"

    def _save(self, serializer, project: Project, user: Any):
        code = (serializer.validated_data.get("code") or "").strip()
        if not code:
            code = deliv_domain.next_adr_code(project)
        # M12 · Task 3: lo stato non è liberamente scrivibile, passa dal dominio.
        requested = serializer.validated_data.pop("status", None)
        status_fields = deliv_domain.resolve_adr_status(user, current=None, requested=requested)
        return serializer.save(project=project, code=code, **status_fields)


class ArchitecturalDecisionViewSet(_BaseDeliverableDetailViewSet):
    queryset = ArchitecturalDecision.objects.select_related("project", "decided_by")
    serializer_class = ArchitecturalDecisionSerializer
    audit_updated = "deliverable.adr_updated"
    audit_deleted = "deliverable.adr_deleted"

    def perform_update(self, serializer) -> None:
        instance = serializer.instance
        _require_manage(self.request.user, instance.project)
        requested = serializer.validated_data.pop("status", None)
        status_fields = deliv_domain.resolve_adr_status(
            self.request.user, current=instance.status, requested=requested
        )
        instance = serializer.save(**status_fields)
        deliv_domain.mark_deliverable_change(
            instance.project, self.audit_updated, instance, self.request.user
        )


class ProjectIntegrationListCreateView(_BaseProjectChildListCreateView):
    model = ProjectIntegration
    serializer_class = ProjectIntegrationSerializer
    audit_created = "deliverable.integration_created"


class ProjectIntegrationViewSet(_BaseDeliverableDetailViewSet):
    queryset = ProjectIntegration.objects.select_related("project")
    serializer_class = ProjectIntegrationSerializer
    audit_updated = "deliverable.integration_updated"
    audit_deleted = "deliverable.integration_deleted"


class ProjectDerogationListCreateView(_BaseProjectChildListCreateView):
    model = StandardDerogation
    serializer_class = StandardDerogationSerializer
    audit_created = "deliverable.derogation_created"


class StandardDerogationViewSet(_BaseDeliverableDetailViewSet):
    queryset = StandardDerogation.objects.select_related("project", "board_decision")
    serializer_class = StandardDerogationSerializer
    audit_updated = "deliverable.derogation_updated"
    audit_deleted = "deliverable.derogation_deleted"

    @action(
        detail=True,
        methods=["post"],
        url_path="decide",
        permission_classes=[CanApproveDeliverables],
    )
    def decide(self, request, pk=None) -> Response:
        derogation = get_object_or_404(self.get_queryset(), pk=pk)
        check_expected_version(request, derogation)
        payload = DerogationDecideSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = deliv_domain.decide_derogation(
            derogation, request.user, **payload.validated_data
        )
        return Response(StandardDerogationSerializer(updated).data)
