"""Catalogo canonico e risoluzione persistente delle capability per ruolo (Discovery §5.2)."""

from __future__ import annotations

from typing import Final

from core import roles

PORTFOLIO_READ: Final = "portfolio.read"
CREATE_PROJECTS: Final = "projects.create"
EDIT_OWN_PROJECTS: Final = "projects.edit_own"
EDIT_ANY_PROJECT: Final = "projects.edit_any"
EXECUTE_OWN_SESSIONS: Final = "sessions.execute_own"
MANAGE_DEBTS: Final = "debts.manage"
RECORD_BOARD: Final = "board.record"  # richiedere l'escalation al Board
DECIDE_BOARD: Final = "board.decide"  # registrare/modificare la decisione del Board (IL-030)
REQUEST_CLOSURE: Final = "closure.request"
APPROVE_CLOSURE: Final = "closure.approve"
MANAGE_CATALOG: Final = "catalog.manage"
GENERATE_REPORTS: Final = "reports.generate"
EXPORT_DATA: Final = "exports.run"
MANAGE_REGISTRY: Final = "registry.manage"
RUN_IMPORTS: Final = "imports.run"
MANAGE_USERS: Final = "users.manage"
MANAGE_PRIVILEGES: Final = "privileges.manage"
PROJECTS_DELETE: Final = "projects.delete"  # M5 B2.2: elimina/archivia un progetto, solo Admin
MANAGE_BACKUPS: Final = "backups.manage"  # M5 B2.2: avvia un backup e vede lo storico, solo Admin
REOPEN_PROJECT: Final = "projects.reopen"  # riapre un progetto CHIUSO, solo Admin
# M6+: ciclo di vita E2E, intake, gate, effort (IL-043), deliverable e RAID
INTAKE_SUBMIT: Final = "intake.submit"
INTAKE_TRIAGE: Final = "intake.triage"
LIFECYCLE_ADVANCE: Final = "lifecycle.advance"
GATES_OVERRIDE: Final = "gates.override"
EFFORT_LOG_OWN: Final = "effort.log_own"
EFFORT_VIEW_AGGREGATE: Final = "effort.view_aggregate"
EFFORT_VIEW_TEAM: Final = "effort.view_team"
DELIVERABLES_MANAGE: Final = "deliverables.manage"
DELIVERABLES_APPROVE: Final = "deliverables.approve"
RAID_MANAGE: Final = "raid.manage"

ALL_CAPABILITIES: Final = frozenset(
    {
        PORTFOLIO_READ,
        CREATE_PROJECTS,
        EDIT_OWN_PROJECTS,
        EDIT_ANY_PROJECT,
        EXECUTE_OWN_SESSIONS,
        MANAGE_DEBTS,
        RECORD_BOARD,
        DECIDE_BOARD,
        REQUEST_CLOSURE,
        APPROVE_CLOSURE,
        MANAGE_CATALOG,
        GENERATE_REPORTS,
        EXPORT_DATA,
        MANAGE_REGISTRY,
        RUN_IMPORTS,
        MANAGE_USERS,
        MANAGE_PRIVILEGES,
        PROJECTS_DELETE,
        MANAGE_BACKUPS,
        REOPEN_PROJECT,
        INTAKE_SUBMIT,
        INTAKE_TRIAGE,
        LIFECYCLE_ADVANCE,
        GATES_OVERRIDE,
        EFFORT_LOG_OWN,
        EFFORT_VIEW_AGGREGATE,
        EFFORT_VIEW_TEAM,
        DELIVERABLES_MANAGE,
        DELIVERABLES_APPROVE,
        RAID_MANAGE,
    }
)

_ARCHITECT_BASE: Final = frozenset(
    {
        PORTFOLIO_READ,
        CREATE_PROJECTS,
        EDIT_OWN_PROJECTS,
        EXECUTE_OWN_SESSIONS,
        MANAGE_DEBTS,
        RECORD_BOARD,
        REQUEST_CLOSURE,
        GENERATE_REPORTS,
        EXPORT_DATA,
        INTAKE_SUBMIT,
        LIFECYCLE_ADVANCE,
        EFFORT_LOG_OWN,
        EFFORT_VIEW_AGGREGATE,
        DELIVERABLES_MANAGE,
        RAID_MANAGE,
    }
)

ROLE_DEFAULTS: Final = {
    roles.ADMIN: ALL_CAPABILITIES,
    roles.LEAD_SOLUTION: _ARCHITECT_BASE
    | frozenset(
        {
            EDIT_ANY_PROJECT,
            DECIDE_BOARD,
            APPROVE_CLOSURE,
            MANAGE_CATALOG,
            MANAGE_REGISTRY,
            INTAKE_TRIAGE,
            GATES_OVERRIDE,
            EFFORT_VIEW_TEAM,
            DELIVERABLES_APPROVE,
        }
    ),
    roles.SOLUTION_ARCHITECT: _ARCHITECT_BASE,
    roles.MONITORAGGIO: frozenset(
        {PORTFOLIO_READ, GENERATE_REPORTS, EXPORT_DATA, EFFORT_VIEW_AGGREGATE}
    ),
}

RESERVED_CAPABILITIES: Final = frozenset(
    {RUN_IMPORTS, MANAGE_USERS, MANAGE_PRIVILEGES, PROJECTS_DELETE, MANAGE_BACKUPS, REOPEN_PROJECT}
)
"""Riservate ad Admin: non assegnabili agli altri ruoli nemmeno via override."""


def capabilities_for_role(role: str) -> set[str]:
    """Legge gli override dal DB a ogni richiesta; in assenza usa i default canonici."""
    if role == roles.ADMIN:
        return set(ALL_CAPABILITIES)
    defaults = set(ROLE_DEFAULTS.get(role, ()))
    from core.models import RoleCapabilityOverride

    overrides = RoleCapabilityOverride.objects.filter(role=role).values_list(
        "capability", "enabled"
    )
    for capability, enabled in overrides:
        if capability in RESERVED_CAPABILITIES or capability not in ALL_CAPABILITIES:
            continue
        if enabled:
            defaults.add(capability)
        else:
            defaults.discard(capability)
    return defaults - set(RESERVED_CAPABILITIES)


def capabilities_for(user) -> set[str]:
    """Restituisce l'unione delle capability effettive dei ruoli correnti."""
    effective: set[str] = set()
    for role in roles.roles_of(user):
        effective.update(capabilities_for_role(role))
    return effective


def has_capability(user, capability: str) -> bool:
    return capability in capabilities_for(user)
