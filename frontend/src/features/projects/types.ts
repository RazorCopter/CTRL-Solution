import type { NextVerificationState, Outcome } from "@/lib/sessions";

export interface NextVerification {
  date: string | null;
  state: NextVerificationState;
}

export interface ProjectRow {
  id: string;
  code: string;
  demand_id: string;
  name: string;
  status: string;
  lifecycle_phase?: LifecyclePhase;
  triage_status?: TriageStatus;
  change_office: string | null;
  change_office_name: string | null;
  pm: string | null;
  pm_name: string | null;
  owner: number | null;
  owner_name: string | null;
  catalog_version_code: string;
  legacy_sheet_name: string;
  managed_in_app: boolean;
  golive_planned_date: string | null;
  next_verification: NextVerification;
  last_verification_date: string | null;
  sessions_executed: number;
  archived: boolean;
  archived_at: string | null;
  archived_reason: string;
  distinta_sd_id?: number | null;
  distinta_sd_url?: string;
  subproject_name?: string;
  redmine_project_id?: string;
}

export interface ProjectControl {
  id: string;
  definition: string;
  code: string;
  title: string;
  full_text: string;
  scope: string;
  priority: string;
  procedure_ref: string;
  evidence_required: boolean;
  applicable: boolean;
  na_reason: string;
}

export interface ProjectLink {
  id?: string;
  kind: string;
  label: string;
  url: string;
}

/** CI associato al progetto in CTRL ma assente dal Solution Design Distinta (mai rimosso in automatico). */
export interface DistintaOrphanCI {
  id: string;
  code: string;
  name: string;
  /** true se il CI era stato creato da una sincronizzazione Distinta, false se censito a mano. */
  from_distinta: boolean;
}

/** Esito della sincronizzazione CI da Distinta, presente nella risposta del PATCH progetto. */
export interface DistintaSyncResult {
  synced: number;
  created: number;
  orphans: DistintaOrphanCI[];
}

/** Voce CI inviata a `distinta_cis`: id Distinta (se noto) e nome. */
export interface DistintaCIInput {
  id?: number;
  name: string;
}

export interface ProjectDetail extends ProjectRow {
  description: string;
  type: string;
  start_date: string | null;
  end_planned_date: string | null;
  catalog_version: string;
  co_architects: { id: number; name: string }[];
  suppliers: { id: string; name: string }[];
  applications?: { id: string; code: string; name: string; criticality: string }[];
  sponsor?: string | null;
  sponsor_name?: string | null;
  intake_requester?: string;
  intake_requested_at?: string | null;
  intake_reason?: string;
  intake_priority?: string;
  triage_notes?: string;
  links: ProjectLink[];
  controls: ProjectControl[];
  iaa: string | null;
  last_session: { id: string; seq: number; date: string } | null;
  can_edit: boolean;
  can_execute: boolean;
  can_delete: boolean;
  delete_blockers: string[];
  closure: {
    status: "RICHIESTA" | "APPROVATA" | "RESPINTA";
    outcome: ClosureOutcome;
    requested_at: string | null;
    approved_at: string | null;
  } | null;
  version: number;
}

export type ClosureOutcome = "CERTIFICATO" | "CHIUSO_CON_DEBITI" | "CHIUSO_CON_DEROGA";

export interface ChecklistItem {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
  /** false = avviso informativo (non impedisce il passaggio di gate); assente = bloccante. */
  blocking?: boolean;
}

export interface ClosureChecklist {
  session: { id: string; seq: number; date: string } | null;
  items: ChecklistItem[];
  blocking: string[];
  proposed_outcome: ClosureOutcome | null;
  proposed_debts: { control: string; title: string }[];
  warnings: string[];
  can_close: boolean;
}

export interface ClosureState {
  project_status: string;
  checklist: ClosureChecklist | null;
  closure: {
    status: "RICHIESTA" | "APPROVATA" | "RESPINTA";
    outcome: ClosureOutcome;
    notes: string;
    decision_notes: string;
    requested_at: string | null;
    approved_at: string | null;
    requested_by: string | null;
    approved_by: string | null;
  } | null;
  can_request: boolean;
  can_decide: boolean;
  /** Chiusura diretta in un passo (v1.2): sostituisce il flusso richiesta/approvazione in UI. */
  can_close: boolean;
  /** Riapertura di un progetto CHIUSO, riservata all'Admin (`projects.reopen`). */
  can_reopen: boolean;
}

export type LifecyclePhase =
  | "INTAKE"
  | "ANALISI"
  | "SOLUTION_DESIGN"
  | "REALIZZAZIONE"
  | "TEST"
  | "GO_LIVE"
  | "CHIUSURA";

export type TriageStatus = "DA_VALUTARE" | "ACCETTATA" | "RIFIUTATA" | "IN_ATTESA";

export interface ApplicationCI {
  id: string;
  code: string;
  name: string;
  domain_area: string;
  criticality: "ALTA" | "MEDIA" | "BASSA";
  active: boolean;
  version: number;
}

export interface ProjectStakeholderRow {
  id: string;
  project: string;
  person: string;
  person_name: string;
  person_email: string;
  role: string;
  notes: string;
  version: number;
}

export interface PhaseTransitionRow {
  id: string;
  from_phase: string;
  to_phase: string;
  transitioned_at: string;
  transitioned_by: number | null;
  transitioned_by_name: string | null;
  gate_outcome: string;
  notes: string;
}

export interface GateEvaluationResult {
  gate_code: string;
  target_phase?: LifecyclePhase;
  can_pass: boolean;
  overridable: boolean;
  items: ChecklistItem[];
  blocking: string[];
}

export interface AssignmentHistoryRow {
  id: string;
  previous_owner: number | null;
  previous_owner_name: string | null;
  new_owner: number | null;
  new_owner_name: string | null;
  co_architects_snapshot: { id: number; username: string; name: string }[];
  reason: string;
  changed_by: number | null;
  changed_by_name: string | null;
  changed_at: string;
}

export interface ProjectLifecycleDetail {
  project_id: string;
  lifecycle_phase: LifecyclePhase;
  triage_status: TriageStatus;
  version: number;
  next_gate: GateEvaluationResult | null;
  can_advance: boolean;
  can_override_gates: boolean;
  transitions: PhaseTransitionRow[];
  gates: {
    id: string;
    gate_code: string;
    status: string;
    evaluated_at: string | null;
    evaluated_by_name: string | null;
    notes: string;
  }[];
  assignments: AssignmentHistoryRow[];
}

export interface SolutionDesignRow {
  id: string;
  project: string;
  version_label: string;
  title: string;
  status: string;
  document_url: string;
  file_name: string | null;
  download_url: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  notes: string;
  created_at: string;
  version: number;
}

export interface AdrRow {
  id: string;
  project: string;
  code: string;
  title: string;
  status: string;
  context: string;
  options_considered: string;
  decision: string;
  consequences: string;
  decided_at: string | null;
  decided_by_name: string | null;
  created_at: string;
  version: number;
}

export interface IntegrationRow {
  id: string;
  project: string;
  source_system: string;
  target_system: string;
  protocol: string;
  direction: string;
  status: string;
  description: string;
  version: number;
}

export interface DerogationRow {
  id: string;
  project: string;
  standard_ref: string;
  title: string;
  rationale: string;
  risk_mitigation: string;
  /** Stato effettivo: una deroga approvata con scadenza passata è `SCADUTA` (calcolo lazy). */
  status: string;
  stored_status?: string;
  is_expired?: boolean;
  expiry_date: string | null;
  version: number;
}

export interface RaidItemRow {
  id: string;
  project: string;
  kind: "RISK" | "ACTION" | "ISSUE" | "DEPENDENCY";
  code: string;
  title: string;
  description: string;
  severity: string;
  status: string;
  owner: string | null;
  owner_name: string | null;
  due_date: string | null;
  mitigation_plan: string;
  source_minute: string | null;
  source_minute_title: string | null;
  version: number;
}

export interface MeetingMinuteRow {
  id: string;
  project: string;
  meeting_date: string;
  title: string;
  attendees: string;
  summary: string;
  external_url: string;
  file_name: string | null;
  download_url: string | null;
  actions_count: number;
  version: number;
}

export interface TimelineEventRow {
  id: string;
  category: string;
  title: string;
  detail: string;
  occurred_at: string;
  actor: string | null;
  badge: string;
}

export type SessionStatus = "PIANIFICATA" | "ESEGUITA" | "ANNULLATA";

export interface SessionSummary {
  id: string;
  seq: number;
  status: SessionStatus;
  planned_date: string | null;
  executed_date: string | null;
  architect: number | null;
  architect_name: string | null;
  pm_name: string | null;
  change_office_name: string | null;
  next_verification_date: string | null;
  summary: string;
  copied_from_seq: number | null;
  counts: Record<Outcome, number>;
  changed_count: number;
  iaa: string | null;
  version: number;
}

export interface Evidence {
  id: string;
  kind: "LINK" | "FILE";
  title: string;
  url: string;
  file_name: string | null;
  download_url: string | null;
  uploaded_by_name: string | null;
  created_at: string;
}

export interface Assessment {
  id: string;
  code: string;
  title: string;
  full_text: string;
  scope: string;
  priority: string;
  evidence_required: boolean;
  applicable: boolean;
  outcome: Outcome;
  previous_outcome: Outcome | null;
  note: string;
  action_owner: string | null;
  action_owner_name: string | null;
  due_date: string | null;
  changed_vs_previous: boolean;
  evidences: Evidence[];
  debt: {
    id: string;
    external_id: string;
    status: string;
    due_date: string | null;
    owner_name: string | null;
  } | null;
  board: {
    id: string;
    status: string;
    reference: string;
    decision_date: string | null;
  } | null;
  version: number;
}

export interface SessionDetail extends SessionSummary {
  project: { id: string; code: string; name: string; status: string };
  assessments: Assessment[];
  can_execute: boolean;
  can_attach: boolean;
  evidence_removal: "none" | "free" | "reason";
  r4_gaps: { assessment: string; code: string; need: "board" | "debito" }[];
}

export interface MatrixCell {
  outcome: Outcome;
  note: string;
  changed: boolean;
}

export interface MatrixData {
  sessions: {
    id: string;
    seq: number;
    status: SessionStatus;
    date: string | null;
    iaa: string | null;
  }[];
  controls: {
    code: string;
    title: string;
    full_text: string;
    scope: string;
    priority: string;
    applicable: boolean;
    na_reason: string;
  }[];
  cells: Record<string, Record<string, MatrixCell>>;
}

export interface Office {
  id: string;
  name: string;
  kind: "INTERNO" | "FORNITORE";
  supplier_name: string | null;
  active: boolean;
}
export interface PersonRef {
  id: string;
  full_name: string;
  kind: string;
  active: boolean;
}
export interface SupplierRef {
  id: string;
  name: string;
  active: boolean;
}
export interface Architect {
  id: number;
  username: string;
  full_name: string;
}
export interface CatalogDefinition {
  id: string;
  code: string;
  title: string;
  full_text: string;
  scope: string;
  priority: string;
  procedure_ref: string;
  evidence_required: boolean;
  sort_order: number;
}
export interface CatalogVersionRef {
  id: string;
  code: string;
  status: string;
  definitions: CatalogDefinition[];
}
