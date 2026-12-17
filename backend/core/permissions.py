"""Permessi applicati a livello di API (non solo di interfaccia)."""

from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission

from core import capabilities, roles


class IsAuthenticatedRole(BasePermission):
    message = "Operazione non consentita per il tuo ruolo."

    def has_permission(self, request, view) -> bool:
        # M5 B2.2: `is_authenticated` da solo non basta - un utente disattivato mantiene una
        # sessione Django valida (il cookie non viene invalidato dalla sola disattivazione).
        # Qui si nega l'accesso subito, da qualunque richiesta già autenticata nella sessione:
        # la disattivazione si applica anche alle sessioni già aperte, non solo ai nuovi login.
        return bool(request.user and request.user.is_authenticated and request.user.is_active)


class HasCapability(IsAuthenticatedRole):
    """Base per permission server-side associate a una capability canonica."""

    capability = ""

    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and capabilities.has_capability(
            request.user, self.capability
        )


class ReadOrHasCapability(IsAuthenticatedRole):
    """Lettura con `portfolio.read`; scrittura con la capability indicata nella view."""

    read_capability = capabilities.PORTFOLIO_READ

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return capabilities.has_capability(request.user, self.read_capability)
        needed = getattr(view, "write_capability", None)
        return bool(needed) and capabilities.has_capability(request.user, needed)


class CanReadPortfolio(HasCapability):
    capability = capabilities.PORTFOLIO_READ


class CanManageUsers(HasCapability):
    capability = capabilities.MANAGE_USERS


class CanManagePrivileges(HasCapability):
    capability = capabilities.MANAGE_PRIVILEGES


class CanManageRegistry(HasCapability):
    capability = capabilities.MANAGE_REGISTRY


class CanManageCatalog(HasCapability):
    capability = capabilities.MANAGE_CATALOG


class CanRunImports(HasCapability):
    capability = capabilities.RUN_IMPORTS


class CanExport(HasCapability):
    capability = capabilities.EXPORT_DATA


class CanGenerateReports(HasCapability):
    capability = capabilities.GENERATE_REPORTS


class CanManageBackups(HasCapability):
    """M5 B2.2 Blocco B: pagina "Database & Backup" (stato, backup applicativo, verifica
    integrità, piano di ripristino) — riservata, solo Admin."""

    capability = capabilities.MANAGE_BACKUPS


class IsAdminOnly(IsAuthenticatedRole):
    """Riservato esclusivamente al ruolo amministratore (es. registro di Audit)."""

    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and roles.is_admin(request.user)


# ── Progetti e sessioni (M2a) ──────────────────────────────────────────────


def is_project_member(user, project) -> bool:
    """Owner o co-architetto del progetto."""
    if not getattr(user, "pk", None):
        return False
    return project.owner_id == user.pk or project.co_architects.filter(pk=user.pk).exists()


def can_edit_project(user, project) -> bool:
    """`projects.edit_any`, oppure `projects.edit_own` sui propri progetti."""
    if capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT):
        return True
    return capabilities.has_capability(user, capabilities.EDIT_OWN_PROJECTS) and is_project_member(
        user, project
    )


def can_execute_sessions(user, project) -> bool:
    """`sessions.execute_own` sui propri progetti; chi può modificare ogni progetto, su tutti."""
    if not capabilities.has_capability(user, capabilities.EXECUTE_OWN_SESSIONS):
        return False
    return capabilities.has_capability(
        user, capabilities.EDIT_ANY_PROJECT
    ) or is_project_member(user, project)


def project_of(obj):
    """Risale al progetto da progetto, sessione, esito o evidenza."""
    for path in (
        (),
        ("project",),
        ("session", "project"),
        ("assessment", "session", "project"),
    ):
        target = obj
        try:
            for attr in path:
                target = getattr(target, attr)
        except AttributeError:
            continue
        if target.__class__.__name__ == "Project":
            return target
    raise ValueError(f"Nessun progetto per {obj!r}")


class ProjectWritePermission(IsAuthenticatedRole):
    """Lettura con `portfolio.read`; scrittura per capability + appartenenza al progetto.

    * creazione progetto: `projects.create`;
    * `view.action_permissions` ({azione: funzione(user, progetto)}) prevale su tutto il resto;
    * azioni elencate in `view.session_actions` e viste su sessioni/esiti/evidenze:
      `sessions.execute_own` (+ appartenenza);
    * ogni altra modifica: `projects.edit_own` (+ appartenenza) oppure `projects.edit_any`.
    """

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return capabilities.has_capability(request.user, capabilities.PORTFOLIO_READ)
        if getattr(view, "action", None) == "create" and getattr(view, "creates_project", False):
            return capabilities.has_capability(request.user, capabilities.CREATE_PROJECTS)
        return True  # il controllo vero è per oggetto

    def has_object_permission(self, request, view, obj) -> bool:
        if request.method in SAFE_METHODS:
            return True
        project = project_of(obj)
        checker = getattr(view, "action_permissions", {}).get(getattr(view, "action", None))
        if checker is not None:
            return bool(checker(request.user, project))
        if getattr(view, "action", None) in getattr(view, "session_actions", ()):
            return can_execute_sessions(request.user, project)
        return can_edit_project(request.user, project)

def can_manage_debts(user, project) -> bool:
    """`debts.manage` sui propri progetti (membro) o su tutti (`projects.edit_any`)."""
    return capabilities.has_capability(user, capabilities.MANAGE_DEBTS) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT) or is_project_member(user, project)
    )


def can_record_board(user, project) -> bool:
    return capabilities.has_capability(user, capabilities.RECORD_BOARD) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT) or is_project_member(user, project)
    )


def can_decide_board(user, project) -> bool:
    """IL-030: la decisione del Board la registra/modifica solo il Lead (`board.decide`)."""
    return capabilities.has_capability(user, capabilities.DECIDE_BOARD)


def can_request_closure(user, project) -> bool:
    return capabilities.has_capability(user, capabilities.REQUEST_CLOSURE) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT) or is_project_member(user, project)
    )


def can_approve_closure(user, project) -> bool:
    return capabilities.has_capability(user, capabilities.APPROVE_CLOSURE)


def can_delete_project(user, project) -> bool:
    """M5 B2.2: eliminazione/archiviazione, riservata all'Admin applicativo (capability riservata)."""
    return capabilities.has_capability(user, capabilities.PROJECTS_DELETE)


def can_reopen_project(user, project) -> bool:
    """Riapertura di un progetto CHIUSO, riservata all'Admin applicativo (capability riservata)."""
    return capabilities.has_capability(user, capabilities.REOPEN_PROJECT)


# ── Ciclo di vita E2E (M6+) ────────────────────────────────────────────────


class CanSubmitIntake(HasCapability):
    capability = capabilities.INTAKE_SUBMIT


class CanTriageIntake(HasCapability):
    capability = capabilities.INTAKE_TRIAGE


class CanOverrideGates(HasCapability):
    capability = capabilities.GATES_OVERRIDE


class CanLogOwnEffort(HasCapability):
    capability = capabilities.EFFORT_LOG_OWN


class CanViewAggregateEffort(HasCapability):
    capability = capabilities.EFFORT_VIEW_AGGREGATE


class CanViewTeamEffort(HasCapability):
    capability = capabilities.EFFORT_VIEW_TEAM


class CanApproveDeliverables(HasCapability):
    capability = capabilities.DELIVERABLES_APPROVE


def can_advance_lifecycle(user, project) -> bool:
    """`lifecycle.advance` sui propri progetti (membro) o su tutti (`projects.edit_any`)."""
    return capabilities.has_capability(user, capabilities.LIFECYCLE_ADVANCE) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT)
        or is_project_member(user, project)
    )


def can_manage_deliverables(user, project) -> bool:
    return capabilities.has_capability(user, capabilities.DELIVERABLES_MANAGE) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT)
        or is_project_member(user, project)
    )


def can_manage_raid(user, project) -> bool:
    return capabilities.has_capability(user, capabilities.RAID_MANAGE) and (
        capabilities.has_capability(user, capabilities.EDIT_ANY_PROJECT)
        or is_project_member(user, project)
    )

