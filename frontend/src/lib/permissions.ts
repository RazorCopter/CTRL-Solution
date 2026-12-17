import type { Session } from "@/features/auth/session";

/** Capability canoniche, specchio di `backend/core/capabilities.py` (Discovery §5.2). */
export const CAPABILITIES = {
  PORTFOLIO_READ: "portfolio.read",
  CREATE_PROJECTS: "projects.create",
  EDIT_OWN_PROJECTS: "projects.edit_own",
  EDIT_ANY_PROJECT: "projects.edit_any",
  EXECUTE_OWN_SESSIONS: "sessions.execute_own",
  MANAGE_DEBTS: "debts.manage",
  RECORD_BOARD: "board.record",
  DECIDE_BOARD: "board.decide",
  REQUEST_CLOSURE: "closure.request",
  APPROVE_CLOSURE: "closure.approve",
  MANAGE_CATALOG: "catalog.manage",
  GENERATE_REPORTS: "reports.generate",
  EXPORT_DATA: "exports.run",
  MANAGE_REGISTRY: "registry.manage",
  RUN_IMPORTS: "imports.run",
  MANAGE_USERS: "users.manage",
  MANAGE_PRIVILEGES: "privileges.manage",
  PROJECTS_DELETE: "projects.delete",
  MANAGE_BACKUPS: "backups.manage",
  REOPEN_PROJECT: "projects.reopen",
  INTAKE_SUBMIT: "intake.submit",
  INTAKE_TRIAGE: "intake.triage",
  LIFECYCLE_ADVANCE: "lifecycle.advance",
  GATES_OVERRIDE: "gates.override",
  EFFORT_LOG_OWN: "effort.log_own",
  EFFORT_VIEW_AGGREGATE: "effort.view_aggregate",
  EFFORT_VIEW_TEAM: "effort.view_team",
  DELIVERABLES_MANAGE: "deliverables.manage",
  DELIVERABLES_APPROVE: "deliverables.approve",
  RAID_MANAGE: "raid.manage",
} as const;

export type Capability = (typeof CAPABILITIES)[keyof typeof CAPABILITIES];

/** La GUI usa le capability di sessione solo per visibilità/abilitazione: l'enforcement è nel backend. */
export function hasCapability(session: Session | null, capability: Capability): boolean {
  return session?.capabilities.includes(capability) ?? false;
}

export const canReadPortfolio = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.PORTFOLIO_READ);
export const canManageRegistry = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.MANAGE_REGISTRY);
export const canManageCatalog = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.MANAGE_CATALOG);
export const canRunImports = (s: Session | null) => hasCapability(s, CAPABILITIES.RUN_IMPORTS);
export const canManageUsers = (s: Session | null) => hasCapability(s, CAPABILITIES.MANAGE_USERS);
export const canAdminister = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.MANAGE_PRIVILEGES);
export const canCreateProjects = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.CREATE_PROJECTS);
export const canEditAnyProject = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.EDIT_ANY_PROJECT);
export const canExecuteSessions = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.EXECUTE_OWN_SESSIONS);
export const canDecideBoard = (s: Session | null) => hasCapability(s, CAPABILITIES.DECIDE_BOARD);
export const canGenerateReports = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.GENERATE_REPORTS);
export const canDeleteProjects = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.PROJECTS_DELETE);
export const canManageBackups = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.MANAGE_BACKUPS);
export const canReopenProject = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.REOPEN_PROJECT);
export const canSubmitIntake = (s: Session | null) => hasCapability(s, CAPABILITIES.INTAKE_SUBMIT);
export const canTriageIntake = (s: Session | null) => hasCapability(s, CAPABILITIES.INTAKE_TRIAGE);
export const canAdvanceLifecycle = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.LIFECYCLE_ADVANCE);
export const canOverrideGates = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.GATES_OVERRIDE);
export const canLogOwnEffort = (s: Session | null) => hasCapability(s, CAPABILITIES.EFFORT_LOG_OWN);
export const canViewAggregateEffort = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.EFFORT_VIEW_AGGREGATE);
export const canViewTeamEffort = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.EFFORT_VIEW_TEAM);
export const canManageDeliverables = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.DELIVERABLES_MANAGE);
export const canApproveDeliverables = (s: Session | null) =>
  hasCapability(s, CAPABILITIES.DELIVERABLES_APPROVE);
export const canManageRaid = (s: Session | null) => hasCapability(s, CAPABILITIES.RAID_MANAGE);
