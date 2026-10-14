/**
 * Typed FE mirror of the session liveness + remediation contracts (MR !394 package 2B,
 * operation 5).
 *
 * Producers (backend, one per shape):
 * - `services/runtime/session_probe_types.py`  → `ProbeOutcome` (6 required fields)
 * - `services/runtime/session_run_outcome.py`  → `RunSessionOutcome` (+ routing)
 * - `services/runtime/session_remediation.py`  → `SessionRemediation` (12 fields)
 * - `services/api/_session_remediation_apply.py` → the apply result
 *
 * Two rules make this module the ONE consumer-side boundary:
 *
 * 1. **Closed enums, exhaustively typed.** Every classification field is a literal
 *    union built from a `const` array, so a value the backend does not emit cannot be
 *    constructed here and a value it *adds* fails the parser loudly instead of leaking
 *    through as `string`. The arrays are also asserted against the Python enums by
 *    `services/tests/test_session_contract_ui_parity.py`.
 * 2. **Allow-list parsing (redaction by construction).** Every parser copies exactly
 *    the declared fields out of the wire object and drops everything else, so no
 *    encrypted target blob, `storage_state`, cookie, token or secret can reach a
 *    component even if a future server response carried one. The UI can only ever see
 *    the redacted classification (`status`/`reason`/`target_source`/`evidence_kind`)
 *    plus opaque identifiers.
 *
 * There is deliberately **no** `alive` boolean: a two-valued field cannot express
 * `unknown`, which is exactly the state the old FE misread as "alive".
 */

// ─── Closed enums ────────────────────────────────────────────────────────────

export const PROBE_STATUSES = ['alive', 'dead', 'unknown'] as const;
export type ProbeStatus = (typeof PROBE_STATUSES)[number];

export const PROBE_REASONS = [
  'VERIFIED', 'REVOKED', 'EXPIRED', 'AUTH_REQUIRED', 'TIMEOUT',
  'PROBE_UNAVAILABLE', 'NAVIGATION_ERROR', 'SETTLE_CAP_EXHAUSTED',
  'INVALID_POLICY', 'UNPROBEABLE', 'NOT_AUTH_GATED',
] as const;
export type ProbeReason = (typeof PROBE_REASONS)[number];

export const TARGET_SOURCES = ['catalog', 'explicit', 'captured', 'none'] as const;
export type TargetSource = (typeof TARGET_SOURCES)[number];

export const EVIDENCE_KINDS = [
  'success_pattern', 'metadata', 'auth_url', 'auth_dom', 'infra', 'auth_delta', 'none',
] as const;
export type EvidenceKind = (typeof EVIDENCE_KINDS)[number];

export const RECOMMENDED_ACTIONS = ['rebind', 'relogin', 'retry', 'configure'] as const;
export type RecommendedAction = (typeof RECOMMENDED_ACTIONS)[number];

/** The subset of actions a server-side descriptor can exist for. */
export const REMEDIATION_ACTIONS = ['rebind', 'relogin'] as const;
export type RemediationAction = (typeof REMEDIATION_ACTIONS)[number];

export const REMEDIATION_STATES = ['pending', 'applied', 'expired'] as const;
export type RemediationState = (typeof REMEDIATION_STATES)[number];

export const OWNER_KINDS = ['recording', 'workflow', 'agent'] as const;
export type OwnerKind = (typeof OWNER_KINDS)[number];

export const WORKFLOW_SCOPES = ['draft', 'published'] as const;
export type WorkflowScope = (typeof WORKFLOW_SCOPES)[number];

/** Frozen error codes of the remediation lifecycle (the FE switches on `code`). */
export const REMEDIATION_ERROR_CODES = [
  'VALIDATION_ERROR', 'REMEDIATION_NOT_FOUND', 'REMEDIATION_FORBIDDEN',
  'REMEDIATION_EXPIRED', 'REMEDIATION_ALREADY_APPLIED', 'SESSION_NOT_READY',
  'SOURCE_SYSTEM_MISMATCH', 'REMEDIATION_STALE', 'REMEDIATION_CONTEXT_MISSING',
  'REMEDIATION_APPLY_FAILED',
] as const;
export type RemediationErrorCode = (typeof REMEDIATION_ERROR_CODES)[number];

// ─── Wire shapes ─────────────────────────────────────────────────────────────

/** `POST /sessions/{id}/probe` → `data`. Six required, non-null fields. */
export interface ProbeOutcome {
  session_key: string;
  status: ProbeStatus;
  reason: ProbeReason;
  checked_at: string;
  target_source: TargetSource;
  evidence_kind: EvidenceKind;
}

/** One blocking row of a 409 run/trial/apply refusal: `ProbeOutcome` + routing. */
export interface RunSessionOutcome extends ProbeOutcome {
  remediation_id: string | null;
  recommended_action: RecommendedAction;
}

export interface RecordingTarget { owner_kind: 'recording'; recording_id: string }
export interface DraftWorkflowTarget {
  owner_kind: 'workflow'; workflow_scope: 'draft';
  team_session_id: string; agent_id: string; recording_id: string | null;
}
export interface PublishedWorkflowTarget {
  owner_kind: 'workflow'; workflow_scope: 'published';
  workflow_id: string; agent_id: string; recording_id: string | null;
}
export interface DirectAgentTarget {
  owner_kind: 'agent'; agent_id: string; service_eligible: boolean;
  authorized_by: string | null; bound_by: string | null;
}
export type BindingTarget =
  | RecordingTarget | DraftWorkflowTarget | PublishedWorkflowTarget | DirectAgentTarget;

/** `GET /session-remediations/{id}` → `data`. Field order = the frozen wire order. */
export interface SessionRemediation {
  remediation_id: string;
  action: RemediationAction;
  state: RemediationState;
  tenant_id: string;
  owner_subject: string;
  source_session_key: string;
  source_system: string;
  binding_targets: BindingTarget[];
  return_to: string;
  created_at: string;
  /** Audit/forensic marker only; never render as a validity deadline. */
  expires_at: string;
  target_set_hash: string;
}

export interface RemediationTargetCounts {
  recordings: number;
  workflow_bindings: number;
  agent_bindings: number;
}

/** `POST /session-remediations/{id}/apply` → `data`. */
export interface RemediationApplyResult {
  remediation_id: string;
  state: 'applied';
  destination_session_key: string;
  updated: RemediationTargetCounts;
  return_to: string;
}

/** `POST /sessions/{id}/revoke` → `data`. `remediation_id` is null for a zero-owner row. */
export interface SessionRevokeResult {
  status: string;
  session_key: string;
  remediation_id: string | null;
}

// ─── Parsers (allow-list; unknown/extra fields are dropped) ──────────────────

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function member<T extends string>(options: readonly T[], value: unknown): T | null {
  return typeof value === 'string' && (options as readonly string[]).includes(value)
    ? (value as T)
    : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function nullableText(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function count(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : 0;
}

/** A wire object → `ProbeOutcome`, or `null` when any required field is missing or
 *  carries a value outside its closed enum (never a partial/loose object). */
export function parseProbeOutcome(value: unknown): ProbeOutcome | null {
  if (!isRecord(value)) return null;
  const session_key = text(value.session_key);
  const status = member(PROBE_STATUSES, value.status);
  const reason = member(PROBE_REASONS, value.reason);
  const checked_at = text(value.checked_at);
  const target_source = member(TARGET_SOURCES, value.target_source);
  const evidence_kind = member(EVIDENCE_KINDS, value.evidence_kind);
  if (!session_key || !status || !reason || !checked_at || !target_source || !evidence_kind) {
    return null;
  }
  return { session_key, status, reason, checked_at, target_source, evidence_kind };
}

/** A wire object → `RunSessionOutcome`. `remediation_id` is kept only for a remediable
 *  action, mirroring the producer's own invariant. */
export function parseRunSessionOutcome(value: unknown): RunSessionOutcome | null {
  const outcome = parseProbeOutcome(value);
  if (!outcome || !isRecord(value)) return null;
  const recommended_action = member(RECOMMENDED_ACTIONS, value.recommended_action);
  if (!recommended_action) return null;
  const id = nullableText(value.remediation_id);
  return {
    ...outcome,
    recommended_action,
    remediation_id: id && isRemediableAction(recommended_action) ? id : null,
  };
}

/**
 * The typed rows of a run/trial/apply refusal: the REQUIRED top-level
 * `session_outcomes` extension of the canonical 409 `application/problem+json`.
 *
 * Returns `[]` for any other error body — there is no `dead_sessions` fallback: that
 * lossy shape (name/owner/bound_agents, no status/evidence) no longer exists.
 */
export function extractSessionOutcomes(error: unknown): RunSessionOutcome[] {
  if (!isRecord(error)) return [];
  const body = (error as { body?: unknown }).body;
  if (!isRecord(body) || !Array.isArray(body.session_outcomes)) return [];
  return body.session_outcomes.flatMap((row) => {
    const parsed = parseRunSessionOutcome(row);
    return parsed ? [parsed] : [];
  });
}

function parseTarget(value: unknown): BindingTarget | null {
  if (!isRecord(value)) return null;
  const kind = member(OWNER_KINDS, value.owner_kind);
  if (kind === 'recording') {
    const recording_id = text(value.recording_id);
    return recording_id ? { owner_kind: 'recording', recording_id } : null;
  }
  if (kind === 'workflow') {
    const scope = member(WORKFLOW_SCOPES, value.workflow_scope);
    const agent_id = text(value.agent_id);
    if (!scope || !agent_id) return null;
    const recording_id = nullableText(value.recording_id);
    if (scope === 'draft') {
      const team_session_id = text(value.team_session_id);
      return team_session_id
        ? { owner_kind: 'workflow', workflow_scope: 'draft', team_session_id, agent_id, recording_id }
        : null;
    }
    const workflow_id = text(value.workflow_id);
    return workflow_id
      ? { owner_kind: 'workflow', workflow_scope: 'published', workflow_id, agent_id, recording_id }
      : null;
  }
  if (kind === 'agent') {
    const agent_id = text(value.agent_id);
    return agent_id
      ? {
        owner_kind: 'agent',
        agent_id,
        service_eligible: value.service_eligible === true,
        authorized_by: nullableText(value.authorized_by),
        bound_by: nullableText(value.bound_by),
      }
      : null;
  }
  return null;
}

/** A wire object → `SessionRemediation`, or `null` when the snapshot is unusable. */
export function parseSessionRemediation(value: unknown): SessionRemediation | null {
  if (!isRecord(value)) return null;
  const remediation_id = text(value.remediation_id);
  const action = member(REMEDIATION_ACTIONS, value.action);
  const state = member(REMEDIATION_STATES, value.state);
  const tenant_id = text(value.tenant_id);
  const owner_subject = text(value.owner_subject);
  const source_session_key = text(value.source_session_key);
  const source_system = text(value.source_system);
  const created_at = text(value.created_at);
  const expires_at = text(value.expires_at);
  const target_set_hash = text(value.target_set_hash);
  const targets = Array.isArray(value.binding_targets)
    ? value.binding_targets.flatMap((t) => {
      const parsed = parseTarget(t);
      return parsed ? [parsed] : [];
    })
    : [];
  if (
    !remediation_id || !action || !state || !tenant_id || !owner_subject
    || !source_session_key || !source_system || !created_at || !expires_at
    || !target_set_hash || targets.length === 0
  ) return null;
  return {
    remediation_id, action, state, tenant_id, owner_subject, source_session_key,
    source_system, binding_targets: targets, return_to: safeReturnTo(value.return_to),
    created_at, expires_at, target_set_hash,
  };
}

export function parseRemediationApplyResult(value: unknown): RemediationApplyResult | null {
  if (!isRecord(value)) return null;
  const remediation_id = text(value.remediation_id);
  const destination_session_key = text(value.destination_session_key);
  if (!remediation_id || !destination_session_key || value.state !== 'applied') return null;
  const updated = isRecord(value.updated) ? value.updated : {};
  return {
    remediation_id,
    state: 'applied',
    destination_session_key,
    updated: {
      recordings: count(updated.recordings),
      workflow_bindings: count(updated.workflow_bindings),
      agent_bindings: count(updated.agent_bindings),
    },
    return_to: safeReturnTo(value.return_to),
  };
}

export function parseSessionRevokeResult(value: unknown): SessionRevokeResult | null {
  if (!isRecord(value)) return null;
  const session_key = text(value.session_key);
  const status = text(value.status);
  if (!session_key || !status) return null;
  return { status, session_key, remediation_id: nullableText(value.remediation_id) };
}

// ─── Derivations ─────────────────────────────────────────────────────────────

/** Only these two actions can carry a server-side descriptor (producer invariant). */
export function isRemediableAction(action: RecommendedAction): boolean {
  return action === 'rebind' || action === 'relogin';
}

/** The ONE resume condition: a destination is usable only when the harness verified it. */
export function isVerifiedAlive(outcome: ProbeOutcome | null | undefined): boolean {
  return !!outcome && outcome.status === 'alive' && outcome.reason === 'VERIFIED';
}

/** Per-surface counts of a snapshot's target set (same shape as the apply result). */
export function targetCounts(targets: readonly BindingTarget[]): RemediationTargetCounts {
  const counts: RemediationTargetCounts = { recordings: 0, workflow_bindings: 0, agent_bindings: 0 };
  for (const target of targets) {
    if (target.owner_kind === 'recording') counts.recordings += 1;
    else if (target.owner_kind === 'agent') counts.agent_bindings += 1;
    else counts.workflow_bindings += 1;
  }
  return counts;
}

/**
 * Defence in depth for the server-derived resume route: the API already normalizes
 * `return_to` to a same-origin relative path, and the client never supplies one — this
 * re-checks it so a compromised/misconfigured response cannot become an open redirect.
 */
export function safeReturnTo(raw: unknown): string {
  const fallback = '/sessions';
  if (typeof raw !== 'string') return fallback;
  const value = raw.trim();
  if (!value || value.length > 512) return fallback;
  if (/[\s\\]/.test(value) || /[\u0000-\u001f]/.test(value)) return fallback;
  if (!value.startsWith('/') || value.startsWith('//')) return fallback;
  if (value.split(/[?#]/, 1)[0].includes(':')) return fallback;
  return value;
}

// ─── Routing (one builder, so the CTA can only ever carry the opaque id) ─────

/** The single query parameter the remediation flow is addressed by. */
export const REMEDIATION_PARAM = 'remediation';

/**
 * The ONE remediation CTA / deep-link URL. It carries strictly the opaque
 * `remediation_id`: no action, no return route, no owner and no target hint — those are
 * read from the server snapshot, so a caller cannot choose what gets re-pointed, cannot
 * redirect the browser, and cannot repair something it does not own.
 */
export function remediationPath(remediationId: string): string {
  return `/sessions?${REMEDIATION_PARAM}=${encodeURIComponent(remediationId)}`;
}

// ─── i18n keys (one place, so producer values and copy cannot drift) ─────────

export const probeStatusKey = (status: ProbeStatus): string => `sessionOutcome.status.${status}`;
export const probeReasonKey = (reason: ProbeReason): string => `sessionOutcome.reason.${reason}`;
export const evidenceKindKey = (kind: EvidenceKind): string => `sessionOutcome.evidence.${kind}`;
export const recommendedActionKey = (action: RecommendedAction): string =>
  `sessionOutcome.action.${action}`;
