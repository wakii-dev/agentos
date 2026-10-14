/**
 * RunNew types + hidden-input constant (MR !394 Package 2A.3 split).
 *
 * Moved verbatim out of the pre-split RunNew.tsx owner; the added `export` keyword is
 * the only edit. Shapes are unchanged, so no wire/contract behavior moves with them.
 */

// ── Types ────────────────────────────────────────────────────────────────

export interface WorkflowDef {
  id: string;
  name: string;
  description?: string;
  inputs: Array<{ name: string; type: string; required?: boolean; default?: unknown; values?: unknown[]; format?: string; description?: string; accept?: string | string[]; source?: string }>;
  /** External login-sessions the run requires, derived server-side from the
   *  workflow definition. Empty/absent → generic workflow (no session gate). */
  required_sessions?: Array<{ source_system: string; entity?: string | null }>;
  /** Browser-recording fetch agents whose recording is NOT YET taught (a
   *  ``rec_pending_*`` placeholder). The run cannot replay these until the recording
   *  is captured, so the run form surfaces a teach gate per untaught agent. Derived
   *  server-side by get_workflow. Empty/absent → no untaught recordings to gate on.
   *  FE degrades gracefully if the BE has not yet shipped this field. */
  pending_recordings?: Array<{ step_id?: string | null; agent_id?: string | null; recording_id?: string | null }>;
}

/** A normalized untaught-recording row the run form gates on. ``agentId`` is required
 *  to build the teach CTA (``/builder/agents/<id>/recording-studio``); rows without it
 *  are dropped (no agent to teach). */
export interface PendingRecording {
  stepId: string | null;
  agentId: string;
  recordingId: string | null;
}

export interface SessionRow {
  session_id?: string;
  key?: string;
  source_system: string;
  entity?: string | null;
  status: string;
  expires_in_days?: number | null;
  name?: string;
}

export interface PreviewFileInfo {
  columns?: string[];
  [key: string]: unknown;
}

export interface PreviewData {
  suggested_mapping?: { cqt?: Record<string, string>; bi?: Record<string, string> };
  detected?: { cqt_files?: PreviewFileInfo[] };
  targets?: { cqt?: string[] };
  [key: string]: unknown;
}

// ── Constants ────────────────────────────────────────────────────────────

export const HIDDEN_INPUTS = new Set([
  "session_key", "cqt_session_key", "cqt_session_keys",
  "bi_session_key", "einvoice_session_key", "live_mode", "date_range", "column_map",
]);

export interface RequiredSession {
  source_system: string;
  entity: string | null;
  label: string;
}

// The per-entity session prerequisites are NO LONGER hardcoded. They are derived
// at render time from (a) the workflow's declared `required_sessions` (source_system
// granularity, from the backend) intersected with (b) each source_system's entity
// set from the /portal-catalog DB SoT (e.g. CQT → HNI/HCM/DAG). Built by
// `buildActiveRequiredSessions` (./runNewDerivations) and consumed by
// `useRunNewSessionGate`. CRITICAL: the whole session-gated flow only
// activates when the workflow declares non-empty `required_sessions`; generic
// workflows skip it and run unblocked.

/** One declared run input (element of {@link WorkflowDef.inputs}) — prop typing only. */
export type RunInputDef = WorkflowDef["inputs"][number];

/** The offline (upload) column-mapping state. Same structural shape as before the split. */
export interface ColumnMap {
  cqt: Record<string, string>;
  bi: Record<string, string>;
}
