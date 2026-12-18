"""M5 B2.2 Blocco B: "Database & Backup" — sola visibilità/richiesta di operazioni sicure.

Nessun endpoint qui esegue un ripristino o un reset: quelle operazioni restano procedure CLI
separate (`deploy/scripts/restore.sh`, `manage.py reset_test_environment`), per disegno (vedi
`domain/system_admin.py`). Tutto riservato a `backups.manage` (solo Admin, capability riservata).
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import CanManageBackups
from domain import system_admin


class SystemStatusView(APIView):
    """Stato database, MEDIA_ROOT, ultimo backup, report, ultimo import, ambiente."""

    permission_classes = [CanManageBackups]

    def get(self, request) -> Response:
        return Response(
            {
                "database": system_admin.database_status(),
                "media_root": system_admin.media_root_status(),
                "last_backup": system_admin.last_backup(),
                "backups_count": len(system_admin.list_backups()),
                "reports": system_admin.reports_summary(),
                "last_import_batch": system_admin.last_import_batch_info(),
                "environment": system_admin.environment_info(),
            }
        )


class BackupListView(APIView):
    """GET: storico backup applicativi. POST: ne crea uno nuovo (sincrono, riusa `manage.py
    backup`: nessuna reimplementazione di pg_dump/manifest/SHA-256)."""

    permission_classes = [CanManageBackups]

    def get(self, request) -> Response:
        return Response({"results": system_admin.list_backups()})

    def post(self, request) -> Response:
        result = system_admin.create_backup(user=request.user)
        code = status.HTTP_201_CREATED if result.get("status") == "READY" else status.HTTP_502_BAD_GATEWAY
        return Response(result, status=code)


class BackupVerifyView(APIView):
    """Verifica di integrità (SHA-256 contro il manifest): non esegue mai un ripristino."""

    permission_classes = [CanManageBackups]

    def post(self, request, backup_id: str) -> Response:
        return Response(system_admin.verify_backup(backup_id, user=request.user))


class BackupRestorePlanView(APIView):
    """Nessuna esecuzione: solo le informazioni e il comando CLI per l'operatore (M5 B2)."""

    permission_classes = [CanManageBackups]

    def get(self, request, backup_id: str) -> Response:
        return Response(system_admin.restore_plan(backup_id))


class PurgeProjectsView(APIView):
    """Elimina tutti i progetti (riservato Admin con `backups.manage`, conferma esplicita)."""

    permission_classes = [CanManageBackups]

    def post(self, request) -> Response:
        confirm = str(request.data.get("confirm") or "").strip().upper()
        if confirm != "ELIMINA TUTTI I PROGETTI":
            return Response(
                {
                    "detail": 'Digita esattamente "ELIMINA TUTTI I PROGETTI" per confermare.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        reason = str(request.data.get("reason") or "")
        result = system_admin.purge_all_projects(user=request.user, reason=reason)
        return Response(result, status=status.HTTP_200_OK)
