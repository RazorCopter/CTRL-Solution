"""API M3: cruscotto KPI e parametri KPI (Discovery §5.4/§5.5-A, `docs/M3_KPI.md`).

`GET /kpi/dashboard` serializza `domain.kpi.compute_dashboard` (nessuna formula qui): gli indici
sono già percentuali con due decimali, le date ISO, gli id stringhe. I filtri restringono il
calcolo (A9); `to` = `as_of` per tutto, `from` solo per trend, effort e flussi (A8).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import ControlDefinition
from core import capabilities
from core.exceptions import PreconditionRequired, RuleViolation, StaleResource
from core.models import AdminAuditEvent, KpiSettings
from core.permissions import CanManagePrivileges, CanReadPortfolio
from domain import kpi, lifecycle_kpi
from domain.kpi_present import applied_payload, present
from projects.models import Project

PRESETS = {"30": 30, "90": 90, "365": 365}
DEFAULT_PRESET = "365"


# ── Filtri ─────────────────────────────────────────────────────────────────


class DashboardQuery(serializers.Serializer):
    as_of = serializers.DateField(required=False)
    preset = serializers.ChoiceField(choices=[*PRESETS, "ytd", "custom"], required=False)
    date_from = serializers.DateField(required=False)
    office = serializers.ListField(child=serializers.UUIDField(), required=False)
    architect = serializers.ListField(child=serializers.IntegerField(), required=False)
    status = serializers.ListField(child=serializers.ChoiceField(choices=Project.Status.choices), required=False)
    scope = serializers.ListField(child=serializers.ChoiceField(choices=ControlDefinition.Scope.choices), required=False)
    priority = serializers.ListField(
        child=serializers.ChoiceField(choices=ControlDefinition.Priority.choices), required=False
    )


def parse_query(params) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key in ("as_of", "preset"):
        if params.get(key):
            data[key] = params[key]
    if params.get("from"):
        data["date_from"] = params["from"]
    for key in ("office", "architect", "status", "scope", "priority"):
        raw = params.get(key)
        if raw:
            data[key] = [item for item in raw.split(",") if item]
    serializer = DashboardQuery(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def resolve_period(q: dict[str, Any]) -> tuple[dt.date, dt.date, str]:
    today = timezone.localdate()
    as_of = q.get("as_of", today)
    if as_of > today:
        raise RuleViolation("R1", "La data di riferimento non può essere futura: le sessioni future non contano (R1).", field="as_of")
    preset = q.get("preset") or ("custom" if "date_from" in q else DEFAULT_PRESET)
    if preset == "custom":
        if "date_from" not in q:
            raise RuleViolation("KPI", "Per il periodo personalizzato indica la data iniziale.", field="from")
        start = q["date_from"]
    elif preset == "ytd":
        start = dt.date(as_of.year, 1, 1)
    else:
        start = as_of - dt.timedelta(days=PRESETS[preset])
    if start > as_of:
        raise RuleViolation("KPI", "La data iniziale non può seguire la data di riferimento.", field="from")
    return as_of, start, preset


def build_filters(q: dict[str, Any]) -> kpi.Filters:
    return kpi.Filters(
        statuses=frozenset(q["status"]) if q.get("status") else kpi.DEFAULT_STATUSES,
        offices=frozenset(q.get("office", ())),
        architects=frozenset(q.get("architect", ())),
        scopes=frozenset(q.get("scope", ())),
        priorities=frozenset(q.get("priority", ())),
    )


def settings_payload(s: KpiSettings) -> dict[str, Any]:
    return {
        "weight_blocking": s.weight_blocking,
        "weight_non_blocking": s.weight_non_blocking,
        "readiness_days": s.readiness_days,
        "coverage_days": s.coverage_days,
        "version": s.version,
        "updated_at": s.updated_at,
        "updated_by": (s.updated_by.get_full_name() or s.updated_by.username) if s.updated_by else None,
    }


class DashboardView(APIView):
    """KPI del cruscotto a una data di riferimento, con filtri globali e drill-down."""

    permission_classes = [CanReadPortfolio]
    pagination_class = None

    def get(self, request) -> Response:
        q = parse_query(request.query_params)
        as_of, start, preset = resolve_period(q)
        filters = build_filters(q)
        params = kpi.KpiParams.from_settings()
        portfolio = kpi.load_portfolio()
        out = kpi.compute_dashboard(
            portfolio, as_of=as_of, date_from=start, filters=filters, params=params, board=kpi.load_board()
        )
        body = present(out)
        body["applied"] = applied_payload(preset, filters, params)
        options = kpi.filter_options(portfolio, as_of)
        body["options"] = {
            "offices": [{**o, "id": str(o["id"])} for o in options["offices"]],
            "architects": options["architects"],
            "statuses": [{"id": v, "name": label} for v, label in Project.Status.choices],
            "scopes": [{"id": v, "name": label} for v, label in ControlDefinition.Scope.choices],
            "priorities": [{"id": v, "name": label} for v, label in ControlDefinition.Priority.choices],
        }
        return Response(body)


class SettingsWriteSerializer(serializers.Serializer):
    weight_blocking = serializers.IntegerField(min_value=1, max_value=10, required=False)
    weight_non_blocking = serializers.IntegerField(min_value=1, max_value=10, required=False)
    readiness_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    coverage_days = serializers.IntegerField(min_value=1, max_value=365, required=False)
    expected_version = serializers.IntegerField(required=False)


class SettingsView(APIView):
    """Parametri KPI: lettura per tutti, modifica solo Admin (`privileges.manage`), con lock e audit.

    Un cambio ricalcola retroattivamente i KPI (nessuno snapshot fino a M4).
    """

    def get_permissions(self):
        return [CanManagePrivileges() if self.request.method == "PATCH" else CanReadPortfolio()]

    def get(self, request) -> Response:
        return Response(settings_payload(KpiSettings.get_solo()))

    def patch(self, request) -> Response:
        payload = SettingsWriteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = dict(payload.validated_data)
        expected = data.pop("expected_version", None)
        if expected is None:
            raise PreconditionRequired()
        current = KpiSettings.get_solo()
        if expected != current.version:
            raise StaleResource()
        before = {k: getattr(current, k) for k in data}
        for name, value in data.items():
            setattr(current, name, value)
        changed = {k: (before[k], v) for k, v in data.items() if before[k] != v}
        if changed:
            current.save()
            AdminAuditEvent.record(
                "kpi.settings_changed", "KpiSettings", current.pk, "Parametri KPI",
                {"changes": {k: {"from": a, "to": b} for k, (a, b) in changed.items()}},
            )  # fmt: skip
        return Response(settings_payload(current))


class LifecycleDashboardView(APIView):
    """GET /api/v1/kpi/lifecycle — pipeline fasi, scadenze, effort aggregato e carico team (M8.B2)."""

    permission_classes = [CanReadPortfolio]

    def get(self, request) -> Response:
        q = parse_query(request.query_params)
        as_of, date_from, _preset = resolve_period(q)
        offices = q.get("office") or []
        office_id = str(offices[0]) if offices else None
        include_team = capabilities.has_capability(request.user, capabilities.EFFORT_VIEW_TEAM)
        body = lifecycle_kpi.compute_lifecycle_dashboard(
            as_of=as_of,
            date_from=date_from,
            office_id=office_id,
            include_team=include_team,
        )
        return Response(body)
