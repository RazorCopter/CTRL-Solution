"""Autenticazione di sessione.

Nessun logout automatico lato client: se la sessione scade l'API risponde 401 con
`code=session_expired` e il frontend mostra un modale di re-login che conserva il lavoro
in corso e ritenta la richiesta.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core import capabilities, roles
from core.auth.providers import get_auth_provider
from core.models import AdminAuditEvent, UserRedmineSettings
from core.permissions import IsAuthenticatedRole
from core.secrets import decrypt_secret, encrypt_secret
from core.throttles import LoginRateThrottle

READ_ONLY_CAPABILITIES = {
    capabilities.PORTFOLIO_READ,
    capabilities.GENERATE_REPORTS,
    capabilities.EXPORT_DATA,
    capabilities.EFFORT_VIEW_AGGREGATE,
    capabilities.EFFORT_VIEW_TEAM,
}


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(style={"input_type": "password"}, trim_whitespace=False)


class SessionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    full_name = serializers.CharField()
    email = serializers.EmailField(allow_blank=True)
    roles = serializers.ListField(child=serializers.CharField())
    capabilities = serializers.ListField(child=serializers.CharField())
    is_admin = serializers.BooleanField()
    can_write = serializers.BooleanField()


def session_payload(user) -> dict:
    user_roles = sorted(roles.roles_of(user))
    caps = capabilities.capabilities_for(user)
    return {
        "id": user.pk,
        "username": user.username,
        "full_name": user.get_full_name() or user.username,
        "email": user.email or "",
        "roles": user_roles,
        "capabilities": sorted(caps),
        "is_admin": roles.is_admin(user),
        "can_write": bool(caps - READ_ONLY_CAPABILITIES),
    }


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]
    throttle_scope = "login"
    serializer_class = LoginSerializer

    @extend_schema(request=LoginSerializer, responses={200: SessionSerializer})
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        provider = get_auth_provider()
        result = provider.login(request, **serializer.validated_data)
        if not result.ok:
            return Response(
                {
                    "type": "https://archgate.local/errors/credenziali-non-valide",
                    "title": "Autenticazione necessaria",
                    "status": status.HTTP_401_UNAUTHORIZED,
                    "code": "credenziali-non-valide",
                    "detail": result.detail or "Credenziali non valide.",
                },
                status=status.HTTP_401_UNAUTHORIZED,
                content_type="application/problem+json",
            )
        AdminAuditEvent.record(
            "auth.login",
            "user",
            result.user.pk,
            result.user.username,
            actor=result.user,
        )
        response = Response(session_payload(result.user))
        response["X-CSRFToken"] = get_token(request)
        return response


class LogoutView(APIView):
    # `IsAuthenticatedRole` (non il semplice `IsAuthenticated` di DRF) perché controlla anche
    # `is_active`: un utente disattivato non deve poter nemmeno chiamare il proprio logout come
    # se la sessione fosse ancora valida (M5 B2.2).
    permission_classes = [IsAuthenticatedRole]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        AdminAuditEvent.record(
            "auth.logout",
            "user",
            request.user.pk,
            request.user.username,
            actor=request.user,
        )
        get_auth_provider().logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionView(APIView):
    """Stato della sessione corrente: usata all'avvio del frontend."""

    # M5 B2.2: `IsAuthenticatedRole` -> un utente disattivato con una sessione già aperta riceve
    # 403 qui (non 200 con i suoi vecchi dati): la disattivazione si applica immediatamente, non
    # solo ai nuovi login.
    permission_classes = [IsAuthenticatedRole]

    @extend_schema(responses={200: SessionSerializer})
    def get(self, request):
        get_token(request)  # assicura il cookie CSRF
        return Response(session_payload(request.user))


class UserRedmineSettingsSerializer(serializers.Serializer):
    base_url = serializers.URLField(max_length=300, required=False, allow_blank=True)
    api_key = serializers.CharField(
        max_length=256, required=False, allow_blank=True, write_only=True, trim_whitespace=True
    )
    clear_api_key = serializers.BooleanField(required=False, default=False, write_only=True)
    has_api_key = serializers.BooleanField(read_only=True)
    api_key_last4 = serializers.CharField(read_only=True)
    sa_project = serializers.CharField(max_length=120, required=False, allow_blank=True)
    sa_tracker_id = serializers.CharField(max_length=30, required=False, allow_blank=True)
    debt_project = serializers.CharField(max_length=120, required=False, allow_blank=True)
    debt_tracker_id = serializers.CharField(max_length=30, required=False, allow_blank=True)
    connection_mode = serializers.ChoiceField(
        choices=UserRedmineSettings.ConnectionMode.values, required=False
    )
    updated_at = serializers.DateTimeField(read_only=True)


def _serialize_redmine_settings(obj: UserRedmineSettings) -> dict:
    return {
        "base_url": obj.base_url,
        "has_api_key": bool(obj.api_key_encrypted),
        "api_key_last4": obj.api_key_last4,
        "sa_project": obj.sa_project,
        "sa_tracker_id": obj.sa_tracker_id,
        "debt_project": obj.debt_project,
        "debt_tracker_id": obj.debt_tracker_id,
        "connection_mode": obj.connection_mode,
        "updated_at": obj.updated_at,
    }


class RedmineSettingsView(APIView):
    """Impostazioni personali di integrazione Redmine dell'utente corrente."""

    permission_classes = [IsAuthenticatedRole]

    @extend_schema(responses={200: UserRedmineSettingsSerializer})
    def get(self, request):
        obj, _ = UserRedmineSettings.objects.get_or_create(user=request.user)
        return Response(_serialize_redmine_settings(obj))

    @extend_schema(request=UserRedmineSettingsSerializer, responses={200: UserRedmineSettingsSerializer})
    def put(self, request):
        obj, _ = UserRedmineSettings.objects.get_or_create(user=request.user)
        serializer = UserRedmineSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        for field in (
            "base_url",
            "sa_project",
            "sa_tracker_id",
            "debt_project",
            "debt_tracker_id",
            "connection_mode",
        ):
            if field in data:
                val = data[field]
                if field == "base_url" and val:
                    val = val.rstrip("/")
                setattr(obj, field, val)

        if data.get("clear_api_key"):
            obj.api_key_encrypted = ""
            obj.api_key_last4 = ""
        elif data.get("api_key"):
            raw_key = data["api_key"].strip()
            obj.api_key_encrypted = encrypt_secret(raw_key)
            obj.api_key_last4 = raw_key[-4:] if len(raw_key) >= 4 else "****"

        obj.save()
        AdminAuditEvent.record(
            "user.redmine_settings_updated",
            "UserRedmineSettings",
            obj.pk,
            request.user.username,
            {"base_url": obj.base_url, "connection_mode": obj.connection_mode, "has_api_key": bool(obj.api_key_encrypted)},
            actor=request.user,
        )
        return Response(_serialize_redmine_settings(obj))


class RedmineSettingsTestView(APIView):
    """Verifica connessione diretta lato server verso Redmine (utile quando l'app gira in intranet)."""

    permission_classes = [IsAuthenticatedRole]

    @extend_schema(request=None, responses={200: dict})
    def post(self, request):
        obj, _ = UserRedmineSettings.objects.get_or_create(user=request.user)
        if not obj.base_url:
            return Response({"ok": False, "detail": "URL Redmine non configurato."}, status=200)
        url = f"{obj.base_url.rstrip('/')}/users/current.json"
        headers = {"Accept": "application/json"}
        if obj.api_key_encrypted:
            try:
                headers["X-Redmine-API-Key"] = decrypt_secret(obj.api_key_encrypted)
            except ValueError:
                return Response(
                    {"ok": False, "detail": "API Key salvata non decifrabile: reinserirla."},
                    status=200,
                )
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                u = body.get("user", body)
                name = " ".join(x for x in (u.get("firstname"), u.get("lastname")) if x) or u.get("login", "")
                return Response({"ok": True, "user": name, "id": u.get("id")})
        except urllib.error.HTTPError as exc:
            return Response(
                {"ok": False, "detail": f"Redmine ha risposto HTTP {exc.code}: {exc.reason}"},
                status=200,
            )
        except Exception as exc:
            return Response(
                {
                    "ok": False,
                    "detail": f"Server non raggiungibile direttamente da questo backend ({exc}). Usa l'estensione Chrome/Edge Redmine Bridge.",
                },
                status=200,
            )
