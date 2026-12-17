"""Autenticazione di sessione.

Nessun logout automatico lato client: se la sessione scade l'API risponde 401 con
`code=session_expired` e il frontend mostra un modale di re-login che conserva il lavoro
in corso e ritenta la richiesta.
"""

from __future__ import annotations

from django.middleware.csrf import get_token
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core import capabilities, roles
from core.auth.providers import get_auth_provider
from core.models import AdminAuditEvent
from core.permissions import IsAuthenticatedRole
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
