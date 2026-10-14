// The TRIAL slice of the team-creation draft: the trial fields of `DraftState`
// plus every rule that writes them. Extracted verbatim from draftReducer.ts.
//
// This is NOT a second store, NOT a hook and NOT React state. `draftReducer` stays
// the ONE durable writer for the wizard (teams-wizard-architecture INV-2): each
// trial-touching case delegates to a pure transition here and spreads the returned
// fields into the single `DraftState` object. Nothing in this module holds state,
// touches React, or persists anything — same inputs, same output, always.
//
// Behaviour was unchanged by the 3A.2 extraction; Package 3B then made HYDRATE
// presence-aware (a wire field that is PRESENT-BUT-EMPTY now CLEARS the state it owns,
// while an ABSENT field keeps the prior value). src/__tests__/draftTrialSlice.test.ts
// pins each transition and records, per test, which pin 3B moved and why.

export interface TrialResult {
  agent_name: string;
  // The executable spec agent_id (R-13). Carried so a session-error row's bind-session CTA
  // can target the right step. Optional: older resumed drafts / the legacy preview path
  // may omit it (the CTA falls back to the error_meta agent_id when present).
  agent_id?: string;
  status: string;
  duration_ms: number;
  output_summary: string;
  // The per-agent execution mode (R-13). The backend tags HOW this row was produced:
  //  • 'sample'    — ran the op-chain on the user's uploaded sample (Mode A, logic check).
  //  • 'real' / 'executed' — ran the real flow end-to-end (Mode B), real result.
  //  • 'simulated' — the agent's fetch/LLM data genuinely could not run, so this is a
  //                  synthetic placeholder. NEVER a real pass — it does NOT satisfy the
  //                  publish gate and renders with a distinct amber "Mô phỏng" chip.
  mode?: string;
  acceptance?: Array<{ id: string; kind: string; passed: boolean | null; detail?: string }>;
  // Display-only friendly-error envelope for a failed/simulated op (see lib/trial-errors).
  // The engine still fails loud; this lets the UI render a friendly message + a CTA.
  error_meta?: {
    error_code?: string | null;
    op_id?: string | null;
    available_columns?: string[] | null;
    did_you_mean?: string | null;
    detail?: string | null;
    // A Mode-B recording-replay failure overlays the failing step's identity (session /
    // recording_replay) so the bind-session CTA targets the right agent.
    agent_id?: string | null;
    recording_id?: string | null;
    // spec derive-date-format R-7 / OQ-1: the TEXT date column(s) a derive read that still
    // need a declared format — surfaced so the friendly error names the exact column(s).
    missing_date_formats?: string[] | null;
  } | null;
}

// R-13: the two trial modes. Mode A runs the op-chain on the uploaded SAMPLE data
// (fast logic check, no browser fetch); Mode B runs the REAL flow end-to-end (real
// browser replay + real transforms). Mirrors the POST /trial `mode` field shape the
// routes lane matches ('sample' | 'real'). Kept as a local literal union so the
// reducer has no runtime dependency on the HTTP client.
export type TrialMode = 'sample' | 'real';

// The durable trial fields of `DraftState` (which extends this interface, so the
// state object shape is exactly what it was before the extraction — a flat draft,
// no nested `trial` bag). Kept as an interface so there is ONE declaration of the
// trial half of the SoT that both the state and these transitions type against.
export interface TrialSlice {
  trialResults: TrialResult[];
  // R-13: which trial mode produced the CURRENT trialResults. The publish gate keys
  // off this so a green from Mode A (sample-logic) can NEVER be mistaken for the
  // real Mode B end-to-end pass the gate actually requires. null = no trial run yet
  // (or results predate the two-mode split — treated as not-real for the gate).
  lastTrialMode: TrialMode | null;
  // R-13: the high-water green status of EACH mode this session. A Mode A green must
  // persist after a subsequent Mode B run replaces `trialResults` (so the two-stage
  // gate "Mode A green THEN Mode B green" can be evaluated without re-running A). Set
  // true on a clean real-pass run of that mode; reset whenever the proposal changes
  // (PROPOSE clears trialResults — the recorded greens belong to the old team).
  trialModeGreen: { sample: boolean; real: boolean };
  // R-13: whether the session has user-provided SAMPLE data. When true, the publish
  // gate additionally requires a green Mode A run BEFORE Mode B (the two-stage "cho
  // chắc ăn"). Sourced from the backend (trial/analysis); false ⇒ Mode A is optional
  // and the gate rests on Mode B alone. The sample-upload UI itself lives in the
  // intake layer (another lane) — this flag is the only fact the gate needs here.
  sampleAvailable: boolean;
  // R-13: whether THIS tenant enforces the publish gate (the backend's per-tenant
  // ``teams.publish_gate`` flag, surfaced on GET detail + POST /trial). The FE
  // disables the activate button ONLY when the backend would actually 409 — keeping
  // the two gates in lock-step. Default false = the backend's opt-in back-compat
  // (one-click teams keep publishing); the server stays authoritative either way.
  publishGateEnforced: boolean;
}

// The trial half of `initialDraftState` (which reads its trial defaults from here,
// so "no trial has run" is defined in exactly one place).
export const initialTrialSlice: TrialSlice = {
  trialResults: [],
  lastTrialMode: null,
  trialModeGreen: { sample: false, real: false },
  sampleAvailable: false,
  publishGateEnforced: false,
};

// ── R-13 publish gate ────────────────────────────────────────────────────────
// The publish/activate button is GATED on an HONEST real pass. These pure helpers
// are the single source of truth for the gate so the button, the reason text, and
// any test all read the SAME logic (no green is ever fabricated here).

// A 'simulated' status (or a row tagged mode:'simulated') is a synthetic placeholder
// for an agent whose fetch/LLM data could not actually run — it NEVER counts as a
// real pass. Anything that is not a clean 'pass' (fail/error/warning/running) also
// fails the gate. The gate is satisfied ONLY when every row is a real 'pass'.
function isSimulated(r: TrialResult): boolean {
  return r.mode === 'simulated' || r.status === 'simulated';
}

// spec trial-sample-grounding R-4: this agent was never run at all, because a step it
// depends on produced no result. Like 'simulated' it is NOT a pass (nothing was verified),
// and it only ever appears BENEATH a simulated/errored row — so the row that caused it is
// what the stage rules judge.
function isSkipped(r: TrialResult): boolean {
  return r.mode === 'skipped' || r.status === 'skipped';
}

// All rows are a genuine, real (non-simulated) pass. Empty results never pass —
// "nothing ran" is not a green. This is the Mode B (real) green: the ONLY thing
// that can open the publish gate.
export function allRealPass(results: TrialResult[]): boolean {
  if (results.length === 0) return false;
  return results.every((r) => r.status === 'pass' && !isSimulated(r));
}

// Mode A (sample) stage green: NO failures. Mode A is fetch-free BY DESIGN, so a
// recording/LLM-backed agent always reports 'simulated' there — those rows are
// EXPECTED and must not fail the sample stage (demanding zero-simulated would make
// the stage permanently un-passable for recording-backed teams). The honest
// simulated-never-green invariant is enforced where it matters: the Mode B real
// green above. Mirrors the backend gate (overall_status in {'pass','simulated'}).
//
// A 'skipped' row (spec trial-sample-grounding R-4) counts the same way, because the
// backend already rolls it up that way: `trial_verdict._gate_status` maps
// pass+simulated+skipped → 'simulated', which BOTH the server activate gate
// (`_teams_gates.py`) and the resume path (`greensFromTrialStatus` below) accept for stage 1.
// Judging it as a failure HERE made the same run answer differently depending on how the FE
// learned about it: blocked with reason 'sample_first' right after the POST, then unblocked
// after an F5. It never widens the real gate — `allRealPass` above still rejects a skipped row.
export function sampleStagePass(results: TrialResult[]): boolean {
  if (results.length === 0) return false;
  return results.every((r) => r.status === 'pass' || isSimulated(r) || isSkipped(r));
}

export type PublishGateReason =
  | 'no_real_run'      // Mode B has not produced a real green yet
  | 'sample_first'     // sample data exists but Mode A green is still required first
  | 'ready';           // gate open — Mode B real-green (and Mode A green if sample exists)

export interface PublishGate {
  canPublish: boolean;
  reason: PublishGateReason;
}

// Decide whether publish is allowed (R-13) from the per-mode green high-water marks
// (`trialModeGreen`) the reducer maintains. Rules:
//   • Publish requires a REAL green from Mode B (`greens.real`) — set ONLY by a
//     clean, zero-simulated real run (SET_TRIAL mode 'real') or hydrated from the
//     backend's persisted `real_pass`. A 'simulated' row NEVER satisfies it.
//   • When sample data exists, a Mode A stage-pass is ALSO required first.
// High-water (not "last run") on BOTH stages, symmetric: re-running Mode A after a
// Mode B green must not close the gate, and vice versa. PROPOSE/HYDRATE reset the
// marks when the team they were earned against is replaced.
export function evaluatePublishGate(
  greens: { sample: boolean; real: boolean },
  sampleAvailable: boolean,
): PublishGate {
  if (sampleAvailable && !greens.sample) {
    return { canPublish: false, reason: 'sample_first' };
  }
  if (!greens.real) {
    return { canPublish: false, reason: 'no_real_run' };
  }
  return { canPublish: true, reason: 'ready' };
}

// R-13: the backend's persisted per-mode trial summary (routes_teams trial_status).
// Structurally mirrors _summarize_trial; only the gate-relevant fields are typed.
export interface TrialModeSummary {
  overall_status?: string;
  mode?: string;          // 'sample' | 'real_end_to_end'
  real_pass?: boolean;
  any_simulated?: boolean;
}
export interface BackendTrialStatus {
  latest?: TrialModeSummary;
  mode_a?: TrialModeSummary;
  mode_b?: TrialModeSummary;
}

// R-13: hydrate the per-mode green high-water marks from the backend's persisted
// verdict — the SAME facts the server-side activate gate reads, never inferred from
// row tags. Mode B green = the backend's real_pass (zero-simulated real run only);
// Mode A green = the backend's stage rule (overall 'pass' OR clean 'simulated').
function greensFromTrialStatus(ts: BackendTrialStatus | null | undefined): { sample: boolean; real: boolean } {
  const a = ts?.mode_a;
  const b = ts?.mode_b;
  return {
    sample: !!a && (a.overall_status === 'pass' || a.overall_status === 'simulated'),
    real: !!b?.real_pass,
  };
}

// The mode of the most recent persisted run ('real_end_to_end' ⇒ 'real').
function lastModeFromTrialStatus(ts: BackendTrialStatus | null | undefined): TrialMode | null {
  const m = ts?.latest?.mode;
  if (!m) return null;
  return m === 'sample' ? 'sample' : 'real';
}

// The trial fields of the HYDRATE payload (`HydratePayload` extends this), i.e. the
// only trial facts a resume is allowed to carry into the SoT.
export interface TrialHydrateInput {
  // Package 3B: PRESENT (even `[]`) replaces the rows — the atomic not-ready transition
  // reports zero rows and the stale table must go. ABSENT keeps whatever is on screen.
  trialResults?: TrialResult[];
  // R-13: the backend's persisted per-mode trial verdict (GET detail `trial_status`)
  // + whether the session carries sample data, so the publish gate survives
  // F5/resume. When PRESENT but carrying no per-mode verdict (`{}`, `null`, or the
  // `not_ready` latest-only shape) the gate hydrates CLOSED — per-agent row tags
  // ('executed'/'simulated') cannot tell a Mode A run from a Mode B run, so inferring a
  // real green from them would BE the false green this lane removes. A lost legit green
  // just means one Mode B re-run; safe. When ABSENT the payload asserts nothing about
  // the verdict, so the prior marks stand (on a fresh load those are the initial closed
  // ones, so a legacy/pre-R-13 resume still hydrates CLOSED).
  trialStatus?: BackendTrialStatus | null;
  sampleAvailable?: boolean;
  // R-13: the per-tenant enforcement bit (GET detail `publish_gate_enabled`).
  publishGateEnabled?: boolean;
}

// The trial members of `DraftAction` (which unions this in), so the action shapes
// and the transitions that consume them stay in one file.
export type TrialAction =
  // R-13: a trial run settled. `mode` is the mode it ran in (Mode A 'sample' / Mode
  // B 'real'); the reducer records the per-mode green high-water mark used by the
  // publish gate. `mode` is optional for back-compat (a legacy run with no mode is
  // recorded as a non-real run — it can never open the real-green gate).
  | { type: 'SET_TRIAL'; results: TrialResult[]; mode?: TrialMode }
  | { type: 'SET_SAMPLE_AVAILABLE'; available: boolean }
  // R-13: the backend reported whether this tenant enforces the publish gate
  // (POST /trial response) — arms/disarms the FE-side activate block mid-flow.
  | { type: 'SET_PUBLISH_GATE_ENFORCED'; enforced: boolean };

// ── Transitions ──────────────────────────────────────────────────────────────
// One pure function per trial rule. `draftReducer` calls these and spreads the
// result into the single DraftState it returns — they never see the whole state
// and can never write anything outside the five fields above.

// The trial half of HYDRATE (resume). ABSENT and PRESENT-BUT-EMPTY are DIFFERENT inputs
// (Package 3B — the rule the atomic not-ready transition needs), per field:
//   • trialResults — ABSENT keeps the prior rows; PRESENT (including `[]`) REPLACES them,
//     so a server that reports "no rows" CLEARS a stale table.
//   • trialStatus  — ABSENT keeps the prior gate marks; PRESENT re-derives them from the
//     verdict, so `{}` / `null` / a `not_ready` latest with no per-mode entry all DROP
//     the earned greens. A green survives only while the server keeps asserting it.
//   • sampleAvailable / publishGateEnabled — ABSENT keeps the prior flag; a present
//     `false` OVERWRITES it.
// Pinned by draftTrialSlice.test.ts and traced end-to-end (wire → typed API → here) by
// trialLifecycleHydration.test.ts.
//
// PRESENCE IS `undefined`-VERSUS-VALUE, NOT the `in` operator. The repo does not enable
// `exactOptionalPropertyTypes`, so an optional property may legally hold an explicit
// `undefined`; TypeScript's own conformance baselines are explicit that `in` tests key
// EXISTENCE and does not narrow on an `undefined` value. The only writer of this payload
// (`pages-next/TeamCreation.tsx`) spreads the projection field-by-field, which turns an
// omitted wire key into a present key holding `undefined` — so `in` would read "present"
// for a field the server never sent, wiping state on every legacy resume. `=== undefined`
// agrees with both spellings, which is why the boundary normalises `null` to a real empty
// value (lib/trialApi) and keeps `undefined` for "carried nothing".
export function hydrateTrialSlice(prev: TrialSlice, p: TrialHydrateInput): TrialSlice {
  const rows = p.trialResults;
  const status = p.trialStatus;
  // `null` is a PRESENT empty verdict (the JSONB tolerance the boundary mirrors), so it
  // clears; only `undefined` means the payload carried no verdict at all.
  const statusPresent = status !== undefined;
  return {
    trialResults: rows !== undefined ? rows : prev.trialResults,
    lastTrialMode: statusPresent ? lastModeFromTrialStatus(status) : prev.lastTrialMode,
    trialModeGreen: statusPresent ? greensFromTrialStatus(status) : prev.trialModeGreen,
    sampleAvailable: typeof p.sampleAvailable === 'boolean' ? p.sampleAvailable : prev.sampleAvailable,
    publishGateEnforced: typeof p.publishGateEnabled === 'boolean' ? p.publishGateEnabled : prev.publishGateEnforced,
  };
}

// SET_TRIAL: record the mode this run produced + set the per-mode green mark (R-13).
// Mode B (real) green = allRealPass: every row a clean, NON-simulated pass —
// the only thing that can open the publish gate (no false-green). Mode A
// (sample) green = sampleStagePass: no failures; by-design 'simulated' rows
// (recording fetch / mocked LLM are fetch-free in Mode A) are tolerated,
// matching the backend stage rule — else recording-backed teams could never
// pass the sample stage. A green already earned for the OTHER mode is kept.
// An empty `results` list is a settled run too (the not-ready path dispatches one):
// it clears the rows and REVOKES that mode's green, because neither gate helper
// counts "nothing ran" as a pass.
export function recordTrialRun(
  prev: TrialSlice,
  results: TrialResult[],
  runMode?: TrialMode,
): Pick<TrialSlice, 'trialResults' | 'lastTrialMode' | 'trialModeGreen'> {
  const mode = runMode ?? null;
  const green = mode === 'sample' ? sampleStagePass(results) : allRealPass(results);
  const trialModeGreen = mode
    ? { ...prev.trialModeGreen, [mode]: green }
    : prev.trialModeGreen;
  return { trialResults: results, lastTrialMode: mode, trialModeGreen };
}

// PROPOSE / TEAM_BUILT: the proposal was (re)generated, so the trial evidence is void.
// CLEAR trialResults: they belonged to the PREVIOUS team and would otherwise
// show stale pass/fail rows against agents that no longer exist (F-05) — a
// user could activate a team whose displayed trial never ran on it.
// R-13: the recorded per-mode greens + last mode belong to the PREVIOUS team
// (the one whose trialResults we just cleared). Reset them so the publish gate
// cannot be satisfied by a green that was earned against agents which no longer
// exist — the new team must be trialed fresh.
export function resetTrialForNewProposal(): Pick<TrialSlice, 'trialResults' | 'lastTrialMode' | 'trialModeGreen'> {
  return { trialResults: [], lastTrialMode: null, trialModeGreen: { sample: false, real: false } };
}
