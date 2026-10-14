// Response types for AgentOps API — derived from BE schemas (services/api/app.py, runtime/store.py)

/**
 * Server-side pagination envelope (Phase-1 list pages: /runs, /workflows,
 * /v1/teams, /audit). Mirrors the BE contract `{items, page, page_size, total}`
 * (repos/tasks.py:list_tasks, repos/policy_decisions.py:list_decisions). `total`
 * is the EXACT post-filter (tenant-scoped) row count, so a pager can compute the
 * last page; `items.length <= page_size`.
 */
export interface Paginated<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

export type RunStatus = 'pending' | 'running' | 'completed' | 'succeeded' | 'failed' | 'cancelled' | 'awaiting_approval';

export interface Run {
  run_id: string;
  workflow_id: string;
  workflow_version: string;
  status: RunStatus;
  started_at: string;
  finished_at?: string;
  inputs?: Record<string, unknown>;
  outputs?: Record<string, unknown>;
  error?: string;
  workspace: string;
  initiator?: string;
  steps?: RunStep[];
  artifacts?: Artifact[];
  audit?: AuditEvent[];
  approvals?: Approval[];
}

export interface RunStep {
  id: string | number;
  run_id: string;
  step_id: string;
  step_type: string;
  status: string;
  started_at: string;
  finished_at?: string;
  outputs?: Record<string, unknown>;
  error?: string;
}

export type ApprovalStatus = 'pending' | 'approved' | 'rejected';

export interface Approval {
  approval_id: string;
  /** Components may reference .id — same value as approval_id at runtime */
  id: string;
  run_id: string;
  step_id: string;
  approver_role?: string;
  status: ApprovalStatus;
  payload?: Record<string, unknown>;
  decided_by?: string;
  decided_at?: string;
  comment?: string;
  created_at: string;
  reason_category?: string;
  reason_note?: string;
  /** Governance quorum: distinct approvers required for terminal approve (≥1). */
  required_approvers?: number;
  /** Governance quorum: distinct approvals collected so far. */
  approvals?: number;
  /** Governance: amount ≥ escalation_threshold → senior review required. */
  escalated?: boolean;
  /** Governance: declared amount resolved from the step's amount_expr. */
  amount?: number;
}

/**
 * Response shape of `POST /approvals/{id}/decide`.
 *
 * A terminal decision returns the resolved {@link Approval} object. A PARTIAL
 * approve (quorum not yet met) returns this lighter pending shape instead of a
 * fully-resolved approval — the run is NOT resumed until quorum is reached.
 */
export interface ApprovalPendingDecision {
  status: 'pending';
  approvals: number;
  required: number;
}

export type ApprovalDecisionResult = Approval | ApprovalPendingDecision;

/** Narrows a decide response to the partial (quorum-not-met) pending shape. */
export function isPendingDecision(
  result: ApprovalDecisionResult,
): result is ApprovalPendingDecision {
  return (
    result.status === 'pending' &&
    typeof (result as ApprovalPendingDecision).required === 'number' &&
    typeof (result as ApprovalPendingDecision).approvals === 'number'
  );
}

export interface Workflow {
  id: string;
  name: string;
  description: string;
  version: string;
  domain: string;
  owner_role?: string;
  definition?: WorkflowDefinition;
  status: 'draft' | 'active' | 'archived';
  based_on?: string;
  created_by?: string;
  created_at?: string;
  updated_at?: string;
  published_at?: string;
  steps?: WorkflowStep[];
  inputs?: unknown[];
  input_count?: number;
  step_count?: number;
  /** External login-sessions this workflow's run requires, derived server-side
   *  from the workflow definition (GET /workflows/{id}). Empty/absent → the run
   *  needs NO external sessions (generic team workflow), so RunNew skips the
   *  session-readiness gate + the tax-specific file/mapping steps. Non-empty
   *  (e.g. finance.tax_reconciliation.* → cqt_portal/bi_report/einvoice) → the
   *  session-gated reconciliation flow stays active. NOT a security boundary. */
  required_sessions?: Array<{ source_system: string; entity?: string | null }>;
  /** Whether this workflow has an ENABLED auto schedule row (GET /workflows/{id},
   *  derived server-side: enabled=TRUE AND schedule_mode='auto'). When false the
   *  workflow is manual-only ("Chỉ chạy thủ công") — still runnable from /templates
   *  via run-now, just not auto-triggered. */
  is_scheduled?: boolean;
  [key: string]: unknown;
}

export interface WorkflowDefinition {
  steps?: WorkflowStep[];
  [key: string]: unknown;
}

export interface WorkflowStep {
  id: string;
  type: string;
  title?: string;
  capability?: string;
  config?: Record<string, unknown>;
  depends_on?: string[];
}

export interface WorkflowVersion {
  id: string;
  workflow_id: string;
  version: string;
  definition?: WorkflowDefinition;
  published_by?: string;
  published_at?: string;
  changelog?: string;
}

export interface WorkflowSchedule {
  id: string;
  workflow_id: string;
  cron_expression: string;
  timezone: string;
  enabled: boolean;
  default_inputs?: Record<string, unknown>;
  temporal_schedule_id?: string | null;
  created_by?: string;
  created_at?: string;
}

export interface Agent {
  agent_id: string;
  /** Some components reference .id — alias for agent_id */
  id?: string;
  display_name: string;
  owner_role: string;
  version: string;
  status: 'active' | 'disabled' | 'deprecated';
  risk_level: string;
  config_json?: Record<string, unknown>;
  // ``archetype`` is the agent's archetype (the agents.archetype column = taxonomy
  // SoT; column renamed from ``kind``). /agents returns ``archetype``.
  archetype: string;
  description?: string;
  retry_policy?: RetryPolicy;
  capabilities?: string[];
  created_at?: string;
  updated_at?: string;
}

export interface RetryPolicy {
  max_attempts?: number;
  initial_interval_seconds?: number;
  backoff_coefficient?: number;
  max_interval_seconds?: number;
  [key: string]: unknown;
}

export interface Archetype {
  type_id: string;
  display_name: string;
  description: string;
  config_schema: Record<string, unknown>;
  /** CASAN delegation level (0–5) — present on registry-backed types. */
  delegation_level?: number;
  /** MCP tool allow-list inherited by this archetype (authoring-loop R-A2). */
  default_tools?: string[];
  /** JSON Schema for the archetype's run input — sent by GET /archetypes. */
  input_schema?: Record<string, unknown>;
  /** JSON Schema for the archetype's run output — sent by GET /archetypes. */
  output_schema?: Record<string, unknown>;
  /** Archetype CATEGORY id ("Phòng" level: ingest/transform/assess/…). */
  category?: string;
  /** Editable category ("Phòng") display label (intake-opchain-ux R-5/R-7). */
  category_label?: string;
  category_label_en?: string;
}

// ── Org-chart (Nhân sự Agent): Phòng → Tổ → Nhân viên — GET /org-chart ──────────
/** A "Nhân viên" — either the Tổ's role persona (★ trưởng tổ) or a real agent. */
export interface OrgChartMember {
  persona: string;
  kind: 'role' | 'agent';
  agent_id?: string;
  status?: string;
  capabilities?: string[];
}
/** A "Tổ" (archetype/Team) with its role persona + member roster. */
export interface OrgChartTeam {
  archetype: string;
  display_name: string;
  role_persona: string;
  execution_mode?: string | null;
  member_count: number;
  members: OrgChartMember[];
}
/** A "Phòng" (category/Department) with its Tổ list + counts. */
export interface OrgChartDept {
  category_id: string;
  label: string;
  label_en: string;
  team_count: number;
  member_count: number;
  teams: OrgChartTeam[];
}

/** Read-only GLOBAL capability catalog row from GET /capabilities (and the
 *  admin GET /admin/capabilities). Matches the BE `capabilities_catalog.
 *  list_capabilities` shape — distinct {name, description, risk_level} rows
 *  (DB-backed, with a registry-derived fail-safe). NOT a security boundary. */
export interface Capability {
  name: string;
  description: string;
  risk_level: string;
}

/** MCP tool descriptor from GET /v1/tools (authoring-loop R-A4). */
export interface ToolDescriptor {
  name: string;
  description: string;
  version: string;
  input_schema: Record<string, unknown>;
  output_schema: Record<string, unknown>;
  risk_level: string;
  /** Delegation level as a label, e.g. "L3". */
  delegation_level: string;
  /** Friendly (Vietnamese) display label for the tool — surfaced as the PRIMARY
   *  name in the picker; the raw `name` becomes a secondary technical detail
   *  (teams-new-ux-batch R-5). Backward compatible: absent → fall back to an
   *  i18n map keyed by `name`, then to `name` itself. */
  display_name?: string;
  /** Grouping category (e.g. "data", "security") used to section the picker
   *  (teams-new-ux-batch R-5). Absent → the picker renders one ungrouped list. */
  category?: string;
}

/**
 * A new agent-type the team composer flagged as missing while proposing a team
 * (`/propose` → `new_types_needed`). The backend (team_composer) AUTO-SUBMITS
 * each of these into the /agent-type-proposals review queue, so the UI links the
 * user there. NOTE: the backend returns OBJECTS here (proposed_id + reason +
 * suggested_config_schema) — a previous `string[]` typing rendered the banner as
 * "[object Object]" (F-22). This is the real on-the-wire subset of the full
 * AgentTypeProposal shape carried by the propose response.
 */
export interface ProposedNewType {
  proposed_id: string;
  reason: string;
  suggested_config_schema?: Record<string, unknown>;
}

/** One entry in an agent-type proposal's audit trail. */
export interface AgentTypeProposalHistoryEntry {
  action: 'proposed' | 'approved' | 'rejected' | 'edited' | 'withdrawn' | string;
  by: string;
  at: string;
  reason?: string;
  fields?: string[];
}

/** Agent-type proposal (authoring-loop Gap B — review queue). */
export interface AgentTypeProposal {
  id: string;
  proposed_id: string;
  reason: string;
  suggested_config_schema: Record<string, unknown>;
  proposed_by: string;
  proposed_by_email?: string;
  tenant_id: string;
  status: 'pending' | 'approved' | 'rejected' | 'withdrawn';
  created_at: string;
  approved_by?: string;
  approved_at?: string;
  rejected_by?: string;
  rejection_reason?: string;
  rejected_at?: string;
  withdrawn_by?: string;
  withdrawn_at?: string;
  history: AgentTypeProposalHistoryEntry[];
}

/** Existing archetype facets returned by GET /agent-type-proposals/{id} for diff. */
export interface AgentTypeProposalExistingArchetype {
  display_name: string | null;
  config_schema: Record<string, unknown>;
  delegation_level: number;
  default_tools: string[];
}

/** Reviewer diff payload: the proposal + the archetype it would supersede. */
export interface AgentTypeProposalDetail {
  proposal: AgentTypeProposal;
  existing_archetype: AgentTypeProposalExistingArchetype | null;
}

export interface AuditEvent {
  id: string | number;
  run_id?: string;
  actor?: string;
  event_type: string;
  payload?: Record<string, unknown>;
  created_at: string;
}

export interface Artifact {
  id: string | number;
  run_id: string;
  name: string;
  path: string;
  content_type?: string;
  size_bytes: number;
  created_at: string;
}

export interface Session {
  key: string;
  session_id?: string;
  actor?: string;
  source_system: string;
  entity?: string;
  name?: string;
  target_url?: string;
  success_pattern?: string;
  status: 'active' | 'captured' | 'expired' | 'revoked';
  created_at?: string;
  expires_at?: string;
  ttl_remaining?: number;
  /** Canonical days-until-expiry from the API (UTC math, TD-0016). null/absent = unknown. */
  expires_in_days?: number | null;
  revoked?: boolean;
  expiry_unknown?: boolean;   // user to re-login rather than silently run a possibly-dead session.
  /** Server-DERIVED readiness (TD-0129): false when the session carries no usable probe
   *  policy, so the run gate refuses every run that needs it. Never stored. Superseded by
   *  `policy_state` (3-state, D-4); kept for back-compat. */
  policy_ready?: boolean;
  /** Typed reason behind `policy_ready === false` (e.g. `UNPROBEABLE`). */
  policy_reason?: string | null;
  /** Server-DERIVED 3-state readiness (TD-0129, D-4). `not_configured` (no navigable
   *  target — gate refuses), `ready` (compilable fast-path pattern — runnable-proven),
   *  `verifiable` (navigable but no pattern — only a probe/differential can decide).
   *  Never stored. */
  policy_state?: 'ready' | 'verifiable' | 'not_configured';
  /** Workflows (published scope) currently using this session — for binding display (T6/R-05). */
  bound_workflows?: { workflow_id: string; name: string }[];
  bound_workflow_count?: number;
}

export interface User {
  /** Keycloak user UUID. */
  id: string;
  username: string;
  email?: string;
  name?: string;
  /** Tenant the user belongs to (Keycloak attribute), e.g. fptshop / long_chau. */
  chain?: string;
  department?: string;
  /** App-roles (∩ VALID_ROLES). Multi-role. */
  roles?: string[];
  groups?: string[];
  /** Whether the Keycloak account is enabled (false = soft-deleted/disabled). */
  enabled?: boolean;
}

/** Payload for POST /admin/users (mint a Keycloak user). */
export interface AdminUserCreate {
  username: string;
  email: string;
  name?: string;
  chain: string;
  roles: string[];
  temporary_password?: string;
}

export interface LoginResponse {
  access_token: string;
  user: User;
}

export interface WorkflowDraft {
  id: string;
  template_id: string;
  nodes: unknown[];
  edges: unknown[];
  definition_json?: Record<string, unknown>;
  created_at?: string;
  updated_at?: string;
}

export interface SourceFile {
  name: string;
  size_bytes: number;
  key: string;
}

export interface RerunAgentResponse {
  invocation_id?: string;
  status: string;
  message?: string;
}

export interface Contribution {
  id: number;
  run_id?: string;
  step_id?: string;
  invocation_id?: string;
  agent_id?: string;
  role: string;
  action?: string;
  evidence_uri?: string;
  decided_at?: string;
}

export interface ValidationResult {
  valid: boolean;
  errors?: string[];
  warnings?: string[];
}

export interface DryRunResult {
  success: boolean;
  steps_executed?: number;
  outputs_per_step?: unknown[];
  errors?: string[];
  total_duration_ms?: number;
  steps?: Record<string, unknown>[];
  error?: string;
  [key: string]: unknown;
}

export interface NotificationChannels {
  in_app: boolean;
  email: boolean;
  teams?: boolean;
  zalo?: boolean;
}

/** Org-level status of the platform's REAL delivery channel (FPT Chat). It is an
 *  org integration, not a user pref — the settings page shows it read-only and
 *  truthfully: `enabled` = turned on (per-tenant), `configured` = bot token present
 *  so it can actually deliver. Returned alongside the prefs by GET
 *  /me/notifications/channels. */
export interface FptChatChannelStatus {
  enabled: boolean;
  configured: boolean;
}

/** GET /me/notifications/channels response: the four saved user-pref booleans plus
 *  the read-only FPT Chat org-channel status block. */
export interface NotificationChannelsResponse extends NotificationChannels {
  fptchat: FptChatChannelStatus;
}


// Preserve the canonical @/types/api import surface while keeping each source module small.
export * from './api-platform';
