"""API di dominio: anagrafiche, import (catalogo: `catalog_views`). Progetti e sessioni: `project_views`."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.response import Response

from api.concurrency import OptimisticLockMixin
from core import capabilities
from core.models import AdminAuditEvent
from core.permissions import CanRunImports, ReadOrHasCapability
from imports.models import ImportAnomaly
from registry.models import ApplicationCI, ChangeOffice, Person, Supplier

# ── Anagrafiche ────────────────────────────────────────────────────────────


def registry_references(instance) -> list[str]:
    """M5 B2.2: dove è usato un record di anagrafica (FK dirette e M2M), per decidere se è
    eliminabile o va solo disattivato. Scansione generica: nessuna lista di modelli da
    mantenere a mano quando si aggiungono nuove relazioni."""
    model = type(instance)
    labels: list[str] = []
    for related in model._meta.related_objects:
        accessor = related.get_accessor_name()
        if not accessor:
            continue
        manager = getattr(instance, accessor, None)
        if manager is None or not hasattr(manager, "all"):
            continue
        count = manager.all().count()
        if count:
            verbose = related.related_model._meta.verbose_name_plural or related.related_model.__name__
            labels.append(f"{count} {verbose}")
    return labels


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ("id", "name", "active", "version")
        read_only_fields = ("id", "version")


class ChangeOfficeSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)

    class Meta:
        model = ChangeOffice
        fields = (
            "id", "name", "kind", "supplier", "supplier_name", "aliases", "active",
            "legacy_label", "version",
        )  # fmt: skip
        read_only_fields = ("id", "version", "legacy_label")


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = ("id", "full_name", "email", "user", "kind", "active", "version")
        read_only_fields = ("id", "version")


class ApplicationCISerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationCI
        fields = ("id", "code", "name", "domain_area", "criticality", "active", "version")
        read_only_fields = ("id", "version")


class RegistryViewSet(OptimisticLockMixin, viewsets.ModelViewSet):
    """Lettura con `portfolio.read`, scrittura con `registry.manage`.

    M5 B2.2: `DELETE` elimina davvero il record **solo se non è referenziato da nulla**
    (progetti, sessioni, fornitori...); se lo è, si disattiva (`active=False`) come già avveniva,
    e la risposta lo segnala con i riferimenti trovati (la UI mostra "dove" prima di decidere).
    """

    permission_classes = [ReadOrHasCapability]
    write_capability = capabilities.MANAGE_REGISTRY
    search_fields = ("name",)

    def destroy(self, request, *args, **kwargs) -> Response:
        instance = self.get_object()
        references = registry_references(instance)
        label = str(instance)
        if references:
            instance.active = False
            instance.save()
            AdminAuditEvent.record(
                "registry.deactivated", type(instance).__name__, instance.pk, label,
                {"references": references},
            )  # fmt: skip
            return Response(
                {"deleted": False, "deactivated": True, "references": references}, status=200
            )
        AdminAuditEvent.record("registry.deleted", type(instance).__name__, instance.pk, label, {})
        instance.delete()
        return Response({"deleted": True, "deactivated": False, "references": []}, status=200)

    def perform_create(self, serializer) -> None:
        instance = serializer.save()
        AdminAuditEvent.record("registry.created", type(instance).__name__, instance.pk, str(instance))


class SupplierViewSet(RegistryViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    filterset_fields = ("active",)
    pagination_class = None


class ChangeOfficeViewSet(RegistryViewSet):
    queryset = ChangeOffice.objects.select_related("supplier")
    serializer_class = ChangeOfficeSerializer
    filterset_fields = ("kind", "active", "supplier")
    pagination_class = None


class PersonViewSet(RegistryViewSet):
    queryset = Person.objects.all()
    serializer_class = PersonSerializer
    filterset_fields = ("kind", "active")
    search_fields = ("full_name",)
    pagination_class = None


class ApplicationCIViewSet(RegistryViewSet):
    queryset = ApplicationCI.objects.all()
    serializer_class = ApplicationCISerializer
    filterset_fields = ("criticality", "active")
    search_fields = ("code", "name", "domain_area")
    pagination_class = None


# ── Import ─────────────────────────────────────────────────────────────────


class ImportAnomalySerializer(serializers.ModelSerializer):
    requires_decision = serializers.BooleanField(read_only=True)

    class Meta:
        model = ImportAnomaly
        fields = (
            "id", "batch", "sheet", "cell", "rule", "severity", "message", "proposed_fix",
            "requires_decision", "decision", "decision_note", "decided_at", "version",
        )  # fmt: skip
        read_only_fields = (
            "id", "batch", "sheet", "cell", "rule", "severity", "message", "proposed_fix",
            "decided_at", "version",
        )  # fmt: skip


class ImportAnomalyViewSet(
    OptimisticLockMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Elenco delle anomalie; l'unica scrittura consentita è la decisione (PATCH)."""

    permission_classes = [CanRunImports]
    queryset = ImportAnomaly.objects.all()
    serializer_class = ImportAnomalySerializer
    http_method_names = ["get", "patch", "head", "options"]
    filterset_fields = ("batch", "rule", "severity", "decision", "sheet")
    search_fields = ("message", "sheet")

    def perform_update(self, serializer) -> None:
        instance = serializer.save(decided_by=self.request.user, decided_at=timezone.now())
        AdminAuditEvent.record(
            "import.anomaly_decision",
            "ImportAnomaly",
            instance.pk,
            f"{instance.rule} {instance.sheet}",
            {"decision": instance.decision},
        )
