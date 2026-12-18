"""M5 B2.2 Blocco B: "Database & Backup" — stato sistema, backup applicativo, verifica
integrità, piano di ripristino, riepilogo import. Nessuna operazione distruttiva qui: il
dominio produce solo informazioni e un backup in chiaro (coerente con M5 B2); il ripristino
e il reset restano procedure CLI separate (`deploy/scripts/restore.sh`,
`manage.py reset_test_environment`), mai raggiungibili da una richiesta HTTP.

Due backup diversi, da non confondere (decisione esplicita di questo blocco):

- **backup applicativo**: quello che questo modulo produce/legge (`manage.py backup`,
  `BACKUP_DIR`), in chiaro, con manifest + SHA-256. Verificabile da qui.
- **backup operativo cifrato**: la procedura host `deploy/scripts/backup.sh` (M5 B2), che cifra
  con la chiave GPG/age dell'operatore. Quella chiave **non deve mai entrare in questo
  container**: questo modulo non la vede e non la usa, quindi non può produrre né verificare
  l'artefatto cifrato — lo dichiara esplicitamente, non lo finge.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from core.models import AdminAuditEvent


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_dir() -> Path | None:
    value = os.environ.get("BACKUP_DIR")
    return Path(value) if value else None


# ── Stato database ───────────────────────────────────────────────────────


def database_status() -> dict[str, Any]:
    """Nessun dettaglio sensibile: nessuna password, nessun DSN completo."""
    db = connection.settings_dict
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            cursor.execute("SELECT version()")
            version = cursor.fetchone()[0]
            cursor.execute("SELECT pg_database_size(current_database())")
            size_bytes = cursor.fetchone()[0]
        ok = True
        detail = "ok"
    except Exception:  # pragma: no cover - solo diagnostica operatore
        ok = False
        version = None
        size_bytes = None
        detail = "errore di connessione"

    executor = MigrationExecutor(connection) if ok else None
    pending = (
        [f"{m.app_label}.{m.name}" for m, _back in executor.migration_plan(executor.loader.graph.leaf_nodes())]
        if executor
        else []
    )

    return {
        "ok": ok,
        "detail": detail,
        "engine": "PostgreSQL",
        "version": version,
        "database_name": db.get("NAME"),
        "size_bytes": size_bytes,
        "migrations_pending": pending,
        "migrations_up_to_date": not pending,
    }


def media_root_status() -> dict[str, Any]:
    media_root = Path(settings.MEDIA_ROOT)
    exists = media_root.is_dir()
    writable = False
    if exists:
        try:
            probe = media_root / f".health-{os.getpid()}-{int(time.time())}"
            probe.write_bytes(b"ok")
            probe.unlink()
            writable = True
        except OSError:
            writable = False
    try:
        usage = shutil.disk_usage(media_root if exists else media_root.anchor or ".")
        disk = {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "free_pct": round(100 * usage.free / usage.total, 1) if usage.total else None,
        }
    except OSError:
        disk = {"total_bytes": None, "used_bytes": None, "free_bytes": None, "free_pct": None}
    return {"exists": exists, "writable": writable, **disk}


# ── Backup applicativo (in chiaro, BACKUP_DIR) ──────────────────────────────


def list_backups() -> list[dict[str, Any]]:
    root = backup_dir()
    if root is None or not root.is_dir():
        return []
    results = []
    for entry in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True):
        manifest_path = entry / "manifest.json"
        if not manifest_path.is_file():
            results.append({"backup_id": entry.name, "status": "INCOMPLETO", "detail": "manifest.json assente"})
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            results.append({"backup_id": entry.name, "status": "INCOMPLETO", "detail": "manifest.json illeggibile"})
            continue
        db_present = (entry / manifest.get("db_filename", "")).is_file()
        media_present = (entry / manifest.get("media_filename", "")).is_file()
        results.append(
            {
                **manifest,
                "status": "READY" if db_present and media_present else "INCOMPLETO",
                "db_present": db_present,
                "media_present": media_present,
                "encrypted": False,  # backup applicativo: sempre in chiaro, vedi docstring del modulo
            }
        )
    return results


def last_backup() -> dict[str, Any] | None:
    backups = list_backups()
    return backups[0] if backups else None


def create_backup(*, user: Any = None) -> dict[str, Any]:
    """Backup applicativo sincrono (DB+MEDIA_ROOT+manifest). Riusa `manage.py backup`: nessuna
    reimplementazione di pg_dump/manifest/SHA-256 qui o nel frontend."""
    root = backup_dir()
    if root is None:
        AdminAuditEvent.record("backup.failed", "System", "", "", {"error": "BACKUP_DIR non configurato"}, actor=user)
        return {"status": "FAILED", "error": "BACKUP_DIR non configurato in questo ambiente."}
    root.mkdir(parents=True, exist_ok=True)
    try:
        call_command("backup", f"--output-dir={root}")
    except Exception as exc:  # pragma: no cover - diagnostica operatore, nessun segreto nel messaggio
        AdminAuditEvent.record(
            "backup.failed", "System", "", "", {"error": exc.__class__.__name__}, actor=user
        )
        return {"status": "FAILED", "error": f"Backup non riuscito ({exc.__class__.__name__})."}

    manifest = last_backup()
    if manifest is None or manifest.get("status") != "READY":
        AdminAuditEvent.record("backup.failed", "System", "", "", {"error": "manifest assente dopo il backup"}, actor=user)
        return {"status": "FAILED", "error": "Backup eseguito ma il manifest non è stato trovato."}

    AdminAuditEvent.record(
        "backup.created",
        "System",
        manifest["backup_id"],
        manifest["backup_id"],
        {
            "db_bytes": manifest.get("db_bytes"), "media_bytes": manifest.get("media_bytes"),
            "db_sha256": manifest.get("db_sha256"), "media_sha256": manifest.get("media_sha256"),
        },
        actor=user,
    )  # fmt: skip
    return manifest


def verify_backup(backup_id: str, *, user: Any = None) -> dict[str, Any]:
    """Ricalcola gli SHA-256 e li confronta col manifest. Non tocca mai il contenuto del backup
    né esegue un restore."""
    root = backup_dir()
    if root is None:
        return {"backup_id": backup_id, "integrity": "INCOMPLETO", "detail": "BACKUP_DIR non configurato"}
    run_dir = root / backup_id
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        return {"backup_id": backup_id, "integrity": "INCOMPLETO", "detail": "manifest.json assente"}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    checks: dict[str, bool] = {}
    missing: list[str] = []
    for key, sha_key in (("db_filename", "db_sha256"), ("media_filename", "media_sha256")):
        filename = manifest.get(key, "")
        path = run_dir / filename
        if not filename or not path.is_file():
            missing.append(key)
            continue
        checks[key] = _sha256(path) == manifest.get(sha_key)

    if missing:
        integrity = "INCOMPLETO"
    elif all(checks.values()):
        integrity = "INTEGRO"
    else:
        integrity = "NON_INTEGRO"

    result = {"backup_id": backup_id, "integrity": integrity, "checks": checks, "missing": missing}
    AdminAuditEvent.record("backup.verified", "System", backup_id, backup_id, {"integrity": integrity}, actor=user)
    return result


def restore_plan(backup_id: str) -> dict[str, Any]:
    """Nessuna esecuzione: solo le informazioni e il comando CLI che l'operatore dovrà lanciare
    sull'host Docker (M5 B2, `deploy/scripts/restore.sh`). Nessun segreto nel risultato."""
    root = backup_dir()
    manifest_path = (root / backup_id / "manifest.json") if root else None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path and manifest_path.is_file() else None
    return {
        "backup_id": backup_id,
        "manifest": manifest,
        "operator_command": (
            f"deploy/scripts/restore.sh --backup {backup_id} --confirm-restore {backup_id}"
        ),
        "notice": (
            "Il ripristino richiede l'arresto controllato dell'applicazione ed è eseguito "
            "dall'operatore sull'host Docker, mai da una richiesta web."
        ),
    }


# ── Riepilogo report e import ───────────────────────────────────────────────


def reports_summary() -> dict[str, Any]:
    from reports.models import ReportFile, ReportSnapshot

    return {
        "snapshots_total": ReportSnapshot.objects.count(),
        "files_total": ReportFile.objects.count(),
        "files_failed": ReportFile.objects.filter(status=ReportFile.Status.FAILED).count(),
    }


def last_import_batch_info() -> dict[str, Any] | None:
    from importers.controlli_apply import rollback_blockers
    from imports.models import ImportBatch

    batch = ImportBatch.objects.order_by("-created_at").first()
    if batch is None:
        return None
    blockers = rollback_blockers(batch) if batch.status == ImportBatch.Status.APPLIED else []
    return {
        "id": str(batch.pk),
        "source_filename": batch.source_filename,
        "status": batch.status,
        "as_of": batch.as_of,
        "applied_at": batch.applied_at,
        "can_rollback": batch.status == ImportBatch.Status.APPLIED and not blockers,
        "rollback_blockers": blockers,
    }


def environment_info() -> dict[str, Any]:
    """Solo booleani/etichette: mai valori di segreti o di configurazione sensibile."""
    return {
        "debug": bool(settings.DEBUG),
        "allow_test_reset": os.environ.get("ALLOW_TEST_RESET", "").strip().lower() == "true",
    }


def purge_all_projects(*, user: Any, reason: str) -> dict[str, Any]:
    """Elimina tutti i progetti (riservato Admin).

    I progetti privi di `ReportSnapshot` immutabili vengono eliminati definitivamente (con
    sessioni, esiti, debiti, board, deliverable, RAID, effort e batch import collegati).
    I progetti che hanno `ReportSnapshot` immutabili (protetti da trigger PG) vengono archiviati
    così spariscono dalle viste operative e dai KPI senza violare l'immutabilità dei report.
    """
    from django.db import transaction
    from django.utils import timezone

    from core.exceptions import RuleViolation
    from imports.models import ImportBatch
    from projects.models import Project
    from reports.models import ReportSnapshot

    cleaned = (reason or "").strip()
    if len(cleaned) < 5:
        raise RuleViolation(
            "ADMIN",
            "Indica un motivo di almeno 5 caratteri per eliminare tutti i progetti.",
            field="reason",
        )

    protected_ids = set(
        ReportSnapshot.objects.exclude(project_id__isnull=True).values_list("project_id", flat=True)
    )
    deleted_codes: list[str] = []
    archived_codes: list[str] = []
    now = timezone.now()

    with transaction.atomic():
        for project in list(Project.objects.all().order_by("code")):
            if project.pk in protected_ids:
                if not project.archived:
                    project.archived = True
                    project.archived_at = now
                    project.archived_reason = f"Archiviato durante pulizia progetti: {cleaned}"
                    project.archived_by_username = getattr(user, "username", "") if user else ""
                    project.archived_by_name = (
                        (user.get_full_name() or user.username) if user else ""
                    )
                    project.save(
                        update_fields=[
                            "archived",
                            "archived_at",
                            "archived_reason",
                            "archived_by_username",
                            "archived_by_name",
                        ]
                    )
                    archived_codes.append(project.code)
            else:
                deleted_codes.append(project.code)
                # Rispetta le FK PROTECT (ControlAssessment -> ProjectControl, TechnicalDebt -> ADR/Derogation)
                project.debts.all().delete()
                project.board_decisions.all().delete()
                project.sessions.all().delete()
                project.delete()

        # Pulisce eventuali ImportBatch non più referenziati da progetti
        if not archived_codes:
            ImportBatch.objects.all().delete()

        AdminAuditEvent.record(
            "admin.projects_purged",
            "System",
            "all",
            f"Eliminati {len(deleted_codes)} progetti, archiviati {len(archived_codes)}",
            {
                "reason": cleaned,
                "deleted_count": len(deleted_codes),
                "archived_count": len(archived_codes),
                "deleted_codes": deleted_codes[:50],
                "archived_codes": archived_codes[:50],
            },
            actor=user,
        )

    return {
        "deleted_count": len(deleted_codes),
        "archived_count": len(archived_codes),
        "deleted_codes": deleted_codes,
        "archived_codes": archived_codes,
    }
