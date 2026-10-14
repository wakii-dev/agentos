/**
 * UI Parity Pass-1 — Phase A2 FE DAG types.
 *
 * Shape mirrors the BE response from `GET /runs/:id/agent-work`
 * (`services/api/app.py::get_run_agent_work`). When the BE contract changes,
 * keep both sides in lock-step.
 */
export type AgentStatus =
  | 'pending'
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'skipped'
  | 'cancelled';

export type AgentKindLiteral =
  | 'automation_browser'
  | 'workflow_runtime'
  | 'data_transform'
  | 'ai_reasoning'
  | 'governance_policy'
  | 'api_service'
  | 'human';

export type AgentKind = AgentKindLiteral | string;

/** Accountability role within a step's RACI-style chain (cross-domain runs). */
export type AgentRole = 'contributor' | 'reviewer' | 'accountable';

export interface AgentRef {
  type: 'session' | 'artifact' | 'payload' | 'evidence';
  ref: string;
  filename?: string;
}

export interface AgentWorkNode {
  task_id: string;
  agent_id: string;
  display_name: string;
  kind: AgentKind;
  capability: string;
  capability_label_vi: string;
  status: AgentStatus | string;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  summary?: string;
  input_ref?: AgentRef | null;
  output_ref?: AgentRef | null;
  rerun_count?: number;
  error?: string | null;
  /** Accountability role within the step (cross-domain runs). */
  role?: AgentRole | null;
  /** Domain pack the step ran under — the swimlane bucket. Empty single-domain. */
  domain?: string;
  /**
   * The agent's one-line job (what it is meant to do) — design-time, stable from
   * pending → terminal. Team-built specs carry it; registry agents fall back to a
   * capability description (often empty). Nullable/back-compat: when absent the UI
   * shows `capability_label_vi` instead. BE producer: `_runs_helpers.py` node dict.
   */
  mission?: string;
  /**
   * How many operations the agent is planned to run — drives the "N bước" hint
   * while running. 0 when unresolvable. Nullable/back-compat. BE producer:
   * `_runs_helpers.py` (len of the spec's operations list).
   */
  planned_op_count?: number;
  /** Per-operation execution trace (drives the Log tab). Null for legacy runs. */
  log?: AgentLogEntry[] | null;
}

/** One operation in a step's execution trace (run_steps.log_json). */
export interface AgentLogEntry {
  op_id: string;
  kind: string;
  input_ref?: string | null;
  result?: string;
}

export interface AgentWorkEdge {
  from: string;
  to: string;
  type?: 'control' | 'handoff' | 'cross_domain_handoff' | 'data' | string;
  from_domain?: string | null;
  to_domain?: string | null;
}

export interface AgentWorkPhase {
  id: string;
  label_key?: string;
  label_vi: string;
  agent_ids: string[];
  /** Set when the phase is a cross-domain swimlane bucket. */
  domain?: string;
}

export interface TrustSignalsSummary {
  input_rows?: number | null;
  output_rows?: number | null;
  errors?: number | null;
  amount_at_risk?: number | null;
}

export interface VerifiedByEntry {
  agent_id: string;
  display_name: string;
  duration_ms: number;
  verdict: string;
}

export interface RerunHistoryEntry {
  task_id?: string;
  rerun_count: number;
  last_actor: string | null;
  last_at: string | null;
}

export interface TrustSignals {
  summary?: TrustSignalsSummary;
  verified_by?: VerifiedByEntry[];
  rerun_history?: RerunHistoryEntry[];
}

export interface RunInitiator {
  username: string;
  display_name: string;
}

export interface AgentWorkResponse {
  run_id: string;
  workflow?: { id: string; display_name: string; version: string };
  status?: string;
  started_at?: string | null;
  finished_at?: string | null;
  initiator?: RunInitiator | null;
  phases: AgentWorkPhase[];
  nodes: AgentWorkNode[];
  edges: AgentWorkEdge[];
  trust_signals?: TrustSignals | null;
  handoffs?: unknown[];
  /** Domain packs present in this run (swimlane buckets). Empty single-domain. */
  domains?: string[];
}

/** Terminal states for the run/agent — drive polling stop + rerun gating. */
export const TERMINAL_AGENT_STATUSES: ReadonlySet<string> = new Set([
  'succeeded',
  'failed',
  'cancelled',
  'skipped',
]);

export const TERMINAL_RUN_STATUSES: ReadonlySet<string> = new Set([
  'succeeded',
  'completed',
  'failed',
  'cancelled',
]);
