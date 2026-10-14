// Single source of truth for the team-creation wizard's DRAFT state.
//
// Before this, ~8 useState fields (phase, agents, graph, …) were written from 7+
// scattered call sites with divergent merge rules — the root of the F-30/F-31
// drift bugs. This pure reducer is the ONE writer: every transition is an action,
// every merge rule lives here, and it is unit-testable in isolation. The wizard
// component holds only trivial UI state (loading, open panels, form inputs) in
// useState and dispatches into this reducer for everything durable.
//
// See docs/specs/teams-new-state-single-source-of-truth.html (R-C3).

import type { AgentSpec } from '@/types/agent-spec';
import type { Unresolved } from '@/lib/api';
// The trial slice: the trial fields of DraftState + every rule that writes them.
// The reducer below stays the ONE writer and delegates to these pure transitions.
// Re-exported so the split is invisible to callers — every existing importer keeps
// reading the trial types/helpers from './draftReducer' (no call-site churn).
import { initialTrialSlice, hydrateTrialSlice, recordTrialRun, resetTrialForNewProposal, type TrialSlice, type TrialHydrateInput, type TrialAction } from './draftTrialSlice';
export { allRealPass, sampleStagePass, evaluatePublishGate, initialTrialSlice, hydrateTrialSlice, recordTrialRun, resetTrialForNewProposal } from './draftTrialSlice';
export type { TrialResult, TrialMode, TrialSlice, TrialModeSummary, BackendTrialStatus, TrialHydrateInput, TrialAction, PublishGate, PublishGateReason } from './draftTrialSlice';

// intake-resolvable-inputs R-4: a user's PICK for one resolvable gap, keyed in
// `DraftState.resolutions` by the gap's `transform_index`. A discriminated union on the
// `field` the resolution writes back into `intake.transforms[transform_index]`:
//   • source_choice → `from_ref` (the chosen source display-name).
//   • op_param(union) → `union_columns` (aligned [left, right]) + an optional `as` output.
// Type-only (no runtime dep) so the pure reducer stays HTTP-client-free; the container
// applies it onto the intake + re-submits, then dispatches the shrunk `unresolved`.
export type Resolution =
  | { field: 'from_ref'; from_ref: string }
  | { field: 'union_columns'; union_columns: string[]; as?: string }
  // join_inputs (spec intake-branch-wiring-trial-gate R-2): a 2-input op names BOTH branches
  // → writes transforms[i].left_ref + transforms[i].right_ref (the builder resolves each).
  | { field: 'join_refs'; left_ref: string; right_ref: string }
  // sheet_choice (spec excel-multi-sheet-selection R-3): a workbook SOURCE's chosen sheet(s) →
  // writes sources[i].sheets (+ confirmed period patterns). Recorded under -(source_index + 1).
  | { field: 'sheets'; sheets: string[]; sheet_patterns?: Record<string, string> };

export const PHASES = ['recruit', 'propose', 'orchestrate', 'trial', 'activate'] as const;
export type Phase = (typeof PHASES)[number];

// teams-unified-flow R-13: the funnel dimension that REPLACED the dropped binary
// entry-mode. Step 1 of the unified flow accepts BOTH a natural-language description
// AND an optional source upload at once, so the meaningful funnel cut is now "what
// kind of input did the user give at step 1" rather than "which entry door". Used
// only as a telemetry tag (kept a local literal union so the reducer has no runtime
// dependency on the HTTP client).
//   • 'text'   — description only (no source uploaded)
//   • 'upload' — a source uploaded, no description
//   • 'both'   — both a description and an uploaded source
export type Step1InputType = 'text' | 'upload' | 'both';

export interface AgentData {
  id: string;
  name: string;
  archetype: string;
  mission: string;
  config_draft: Record<string, unknown>;
  activity_backed?: boolean; activity?: string;
  delegation_level?: number;
  // The executable spec the /propose response embeds per agent (R-6). Carries
  // `operations[]` so the proposal card can render a concrete, plain-Vietnamese
  // "Thao tác" (operations) list without a second fetch. Optional + read-only on
  // the card — editing flows through the existing agent-spec edit endpoint
  // (AgentProfilePanel → teamSpecEdit). Absent when the LLM spec-gen lagged.
  agent_spec?: AgentSpec;
}
export interface GraphData {
  // `position` + `type` are load-bearing for the interactive orchestration editor
  // (drag-to-reposition + node-kind styling). The reducer used to DROP them, so a
  // dragged node snapped back on the next render; they now ROUND-TRIP through
  // GRAPH_UPDATE / HYDRATE so current_graph.nodes is self-describing. `needs_spec`
  // marks an editor-added node with no executable agent_spec yet (surfaced at
  // activate so it can never silently no-op).
  nodes: Array<{ id: string; label: string; type?: string; position?: { x: number; y: number }; needs_spec?: boolean; parallel_group?: string }>;
  edges: Array<{ source: string; target: string }>;
  parallel_groups?: string[][];
}

export interface Analysis {
  // The HEADLINE "Độ tin cậy" — GROUNDED in the actual extracted result (named data
  // sources + a buildable op-chain), NOT the LLM's free-floating self-report. The
  // backend now points `confidence` at the grounded number; `grounded_confidence`
  // carries it explicitly (preferred when present), and `llm_self_confidence` keeps
  // the model's raw gut-feel for audit (the value that read 20% for a faithful uc10).
  confidence: number;
  /** Grounded analyze confidence (structure-derived). Preferred for the badge; falls
   * back to `confidence` on older resumed drafts that predate this field. */
  grounded_confidence?: number;
  /** The LLM's raw self-reported confidence — DEMOTED, audit-only, never drives UX. */
  llm_self_confidence?: number;
  requirements: string[];
  domain: string;
  suggested_agents: string[];
  clarification_needed: string[];
  summary: string;
  data_sources: Array<{ name: string; description: string }>;
  human_gates: Array<{ role: string; required_action: string }>;
  required_sessions?: Array<{ source_system: string; display_name: string; login_url?: string | null; matched: boolean; suggest_add?: boolean }>;
}

export interface ActivationResult { workflow_id: string; next_run?: string; schedule_mode?: string }
export interface RuleCoverage { status: 'covered' | 'uncovered' | 'ambiguous'; covered: string[]; uncovered: string[]; ambiguous: string[] }

// Extends TrialSlice (./draftTrialSlice): trialResults / lastTrialMode /
// trialModeGreen / sampleAvailable / publishGateEnforced — same flat shape as before.
export interface DraftState extends TrialSlice {
  sessionId: string | null;
  phase: Phase;
  name: string;
  analysis: Analysis | null;
  agents: AgentData[];
  graph: GraphData;
  activationResult: ActivationResult | null;
  ruleCoverage: RuleCoverage;
  // Idempotency flag: the proposal (agents + graph) is STALE relative to the
  // current analysis and must be (re)generated by the next /propose. Set true
  // whenever the proposal's inputs change (a fresh ANALYZE, a domain override, a
  // chat refine via SET_ANALYSIS); cleared by PROPOSE once the LLM regenerates.
  // The codebase rule is "return cached unless inputs changed" — this flag is the
  // FE half of that contract, so re-entering recruit and clicking Tiếp with
  // unchanged analysis does NOT discard directive edits made in steps 2/3.
  proposeStale: boolean;
  // The furthest phase the user has actually reached this session (W2 T-2.5). The
  // pills let the user jump FORWARD freely to any visited phase (not just back),
  // so "lùi xem rồi muốn tiến lại" no longer means clicking Tiếp through every
  // step. `phase` is the CURRENT view; `furthestPhase` is the high-water mark.
  furthestPhase: Phase;
  // intake-resolvable-inputs (R-1/R-4/R-5): the resolvable gaps the deterministic
  // build DEGRADED to instead of dead-ending — a DRAFT is viewable/editable but
  // activation is BLOCKED while this is non-empty (R-5). The SINGLE SoT (INV-1) for the
  // block: fed from the intake build/confirm/get responses (SET_UNRESOLVED), restored on
  // resume via HYDRATE, and it shrinks toward [] as each gap is resolved + the build
  // re-runs. NO parallel useState mirrors this.
  unresolved: Unresolved[];
  // intake-resolvable-inputs (R-4): the user's picks for the gaps above, keyed by
  // `transform_index`. Durable (survives resume) so a partly-resolved draft keeps the
  // choices already made. The container reads a pick, patches the intake, re-submits,
  // and dispatches the shrunk `unresolved` — this map is the audit of what was chosen.
  resolutions: Record<number, Resolution>;
}

export const initialDraftState: DraftState = {
  sessionId: null,
  phase: 'recruit',
  name: '',
  analysis: null,
  agents: [],
  graph: { nodes: [], edges: [], parallel_groups: [] },
  // Trial defaults come from initialTrialSlice, spelled out key by key to keep this
  // literal's shape and key order exactly as before. The two object-valued defaults are
  // COPIED, not aliased: initialTrialSlice is an exported module constant and
  // SESSION_GONE spreads this literal shallowly, so sharing the instances would put a
  // module-level mutable value into live state. Values defined once; instances not shared.
  trialResults: [...initialTrialSlice.trialResults],
  activationResult: null,
  ruleCoverage: { status: 'covered', covered: [], uncovered: [], ambiguous: [] },
  proposeStale: false,
  furthestPhase: 'recruit',
  lastTrialMode: initialTrialSlice.lastTrialMode,
  trialModeGreen: { ...initialTrialSlice.trialModeGreen },
  sampleAvailable: initialTrialSlice.sampleAvailable,
  publishGateEnforced: initialTrialSlice.publishGateEnforced,
  unresolved: [],
  resolutions: {},
};

// ── Shared SoT helpers ───────────────────────────────────────────────────────

// "Đã dạy" is a DERIVED fact, not a stored flag: an agent is taught iff it has a
// recording_id. (Was a brittle `'taught'` sentinel string stamped into state.)
export function isTaught(a: { config_draft?: Record<string, unknown> | null } | null | undefined): boolean {
  const rid = a?.config_draft?.recording_id;
  // A `rec_pending_*` placeholder (set when the source is switched to recording but the
  // recording is NOT yet taught) does NOT count as taught — otherwise the proceed gate
  // would let an un-taught recording agent through (the read-time hydration stamps the
  // op's pending recording_id into config_draft, mirroring fetch_sources.is_pending_recording).
  return typeof rid === 'string' && rid.length > 0 && !rid.startsWith('rec_pending_');
}

// The canonical fetch-source enum (mirrors operation_kinds.schema.json
// params_fetch.source + FetchSourcePicker's SOURCES). A fetch op with no explicit
// source defaults to 'upload' (the BE's canonical default).
export type FetchSource = 'recording' | 'upload' | 'live' | 'api';

// The data SOURCE of an agent's FETCH operation — the single fact EVERY fetch
// affordance keys off (the detail panel block, the teach button, the proceed gate,
// the propose-card badge). Reads the FIRST operation whose kind === 'fetch' from
// the embedded executable spec and returns its params.source. Returns null when the
// agent has no fetch op at all (so a non-fetch agent never shows a source affordance).
// A fetch op present but with no source set defaults to 'upload' (BE canonical).
export function fetchSource(
  a: { agent_spec?: { operations?: Array<{ kind?: string; params?: Record<string, unknown> }> } | null } | null | undefined,
): FetchSource | null {
  const ops = a?.agent_spec?.operations;
  if (!ops) return null;
  const fetchOp = ops.find((op) => op?.kind === 'fetch');
  if (!fetchOp) return null;
  const src = fetchOp.params?.source;
  return (typeof src === 'string' && src ? src : 'upload') as FetchSource;
}

// The EFFECTIVE source a fetch agent's affordances key off. Same as fetchSource,
// but a fetch-archetype agent that carries no embedded fetch op yet (e.g. a resumed
// proposal or one the LLM spec-gen lagged on) falls back to 'upload' — the SAME
// default the source dropdown shows and the BE canonicalizes to. Teaching is OPT-IN
// (the user picks 'recording'); it must NEVER be the sticky default, otherwise the
// teach button + "Cần dạy" gate cling to a fetch agent even after it is switched to
// upload (the "fix mù" bug). A non-fetch agent stays null (no source affordance).
export function effectiveFetchSource(
  a: { archetype?: string; agent_spec?: { operations?: Array<{ kind?: string; params?: Record<string, unknown> }> } | null } | null | undefined,
): FetchSource | null {
  const src = fetchSource(a);
  if (src) return src;
  return a?.archetype === 'fetch' ? 'upload' : null;
}

// A fetch agent needs teaching ONLY when its (effective) source is browser-recording
// AND it has not been taught yet. upload/api/live fetch agents NEVER need teaching,
// so they never block the proceed gate (root cause of "không đi tiếp được": every
// fetch agent was treated as needing a recording regardless of its source).
export function needsTeaching(
  a: { archetype?: string; config_draft?: Record<string, unknown> | null; agent_spec?: { operations?: Array<{ kind?: string; params?: Record<string, unknown> }> } | null } | null | undefined,
): boolean {
  // Key off the fetch OP's source (the single fact the panel affordance also uses),
  // NOT the archetype label — an agent with a recording fetch op needs teaching
  // regardless of how the LLM labelled its archetype, so the gate and the panel can
  // never disagree. effectiveFetchSource === 'recording' ⟺ the agent has a recording
  // fetch op (the upload fallback never equals 'recording').
  return effectiveFetchSource(a) === 'recording' && !isTaught(a);
}

// Merge an incoming agents list over the previous one, PRESERVING a recording_id
// already known locally. The team_proposal snapshot and graph-node syncs may not
// carry the binding — it lives authoritatively in agents.config_json (hydrated at
// read time, F-31) — so a blind overwrite reverts a just-taught agent to the
// upload form. The ONE merge rule, shared by HYDRATE / RELOAD / GRAPH_UPDATE.
export function mergeAgents(prev: AgentData[], next: AgentData[]): AgentData[] {
  const prevById = new Map(prev.map((a) => [a.id, a]));
  return next.map((a) => {
    const recordingId = (a.config_draft?.recording_id as string | undefined)
      ?? (prevById.get(a.id)?.config_draft?.recording_id as string | undefined);
    return recordingId
      ? { ...a, config_draft: { ...a.config_draft, recording_id: recordingId } }
      : a;
  });
}

// ── R-13 publish gate ────────────────────────────────────────────────────────
// allRealPass / sampleStagePass / evaluatePublishGate live in ./draftTrialSlice and
// are re-exported above, so every reader still shares the SAME gate logic.

// intake-resolvable-inputs (R-5): activation is BLOCKED while ANY resolvable gap is open.
// A pure predicate (the SoT for the block) so the activate button + its tests read the
// SAME logic — mirrors evaluatePublishGate's pure-helper pattern. A degraded draft is
// viewable/editable but NEVER activatable until `unresolved` shrinks to [] (finance-safety:
// never ship a silently-wrong reconcile). Independent of the publish gate — BOTH must pass.
export function activateBlockedByUnresolved(unresolved: Unresolved[] | null | undefined): boolean {
  return (unresolved?.length ?? 0) > 0;
}

function phaseIndex(p: string | undefined | null): number {
  return p ? (PHASES as readonly string[]).indexOf(p) : -1;
}

// The furthest phase a resumed draft ACTUALLY reached. The stored `phase` field can
// be stale (a persistence race could leave it 'recruit' though a full proposal
// exists), so take the max of the stored phase and the phase the data implies —
// agents ⇒ at least 'propose', activation ⇒ 'activate' (F-30). Self-heals on save.
export function resumePhase(storedPhase: string | undefined, hasAgents: boolean, hasActivation: boolean): Phase {
  let dataIdx = 0; // recruit (analysis only)
  if (hasAgents) dataIdx = PHASES.indexOf('propose');
  if (hasActivation) dataIdx = PHASES.indexOf('activate');
  return PHASES[Math.max(phaseIndex(storedPhase), dataIdx, 0)];
}

// The later of two phases (used to advance the furthest-reached high-water mark).
export function maxPhase(a: Phase, b: Phase): Phase {
  return PHASES[Math.max(phaseIndex(a), phaseIndex(b), 0)];
}

// teams-unified-flow R-03: decouple an AI-driven advance from "yanking the view".
// With one clickable step-tab nav (R-02) the tabs unlock as the AI builds, but a
// user parked on an earlier tab must NOT be dragged forward when an async advance
// (auto-propose after Phân tích, or a chat build_team via SSE) lands. The rule:
// only MOVE the current view to `target` when the user is sitting at the leading
// edge (`state.phase === state.furthestPhase`); otherwise keep them where they are.
// Either way the caller ALWAYS bumps `furthestPhase` (so the tab unlocks). This is
// the ONE place that rule lives, so PROPOSE and TEAM_BUILT can never disagree.
export function advancePhase(state: { phase: Phase; furthestPhase: Phase }, target: Phase): Phase {
  return state.phase === state.furthestPhase ? target : state.phase;
}

// ── Actions ──────────────────────────────────────────────────────────────────

// Extends TrialHydrateInput (./draftTrialSlice): trialResults / trialStatus /
// sampleAvailable / publishGateEnabled.
export interface HydratePayload extends TrialHydrateInput {
  session_id: string;
  name?: string | null;
  analysis?: Analysis | null;
  agents?: AgentData[];
  graph?: GraphData;
  activation?: ActivationResult | null;
  ruleCoverage?: RuleCoverage;
  phase?: string;
  // intake-resolvable-inputs (R-4/R-5): the persisted resolvable gaps + prior picks so a
  // resumed degraded draft re-shows them and keeps activation blocked. Sourced from GET
  // /intake (`spec.unresolved`) — team-detail does not carry them — so the resume effect
  // folds the intake-spec read into this HYDRATE payload. Absent ⇒ [] / {} (a clean draft).
  unresolved?: Unresolved[];
  resolutions?: Record<number, Resolution>;
}

// A directive graph update normalised by the component into agent-sync rows.
export interface GraphSyncNode { id: string; name?: string; archetype?: string; mission?: string; config?: Record<string, unknown> }

export type DraftAction =
  | { type: 'HYDRATE'; payload: HydratePayload }
  | { type: 'ANALYZE'; sessionId: string; analysis: Analysis }
  // Async analyze slow path: bind the just-created session id into the SoT BEFORE
  // any analysis exists, so the SSE subscription (keyed on sessionId) connects.
  | { type: 'SET_SESSION_ID'; sessionId: string }
  | { type: 'PROPOSE'; agents: AgentData[]; graph: GraphData }
  | { type: 'TEAM_BUILT'; agents: AgentData[]; graph?: GraphData; navigation?: 'background' | 'explicit' }
  | { type: 'RELOAD'; agents?: AgentData[]; graph?: GraphData; ruleCoverage?: RuleCoverage }
  | { type: 'GRAPH_UPDATE'; graph: GraphData; nodes: GraphSyncNode[] }
  | { type: 'STAMP_RECORDING'; agentId: string; recordingId: string | null }
  | { type: 'SET_PHASE'; phase: Phase }
  | { type: 'SET_NAME'; name: string }
  | { type: 'SET_ANALYSIS'; analysis: Analysis }
  | { type: 'SET_DOMAIN_OVERRIDE'; domain: string }
  // SET_TRIAL / SET_SAMPLE_AVAILABLE / SET_PUBLISH_GATE_ENFORCED — declared with
  // their transitions in ./draftTrialSlice.
  | TrialAction
  | { type: 'SET_ACTIVATION'; activation: ActivationResult }
  // intake-resolvable-inputs (R-1/R-4): replace the resolvable-gap list from an intake
  // build/confirm/get response (the SoT for the activation block). Shrinks toward [] as
  // gaps get resolved; [] ⇒ activation unblocked (subject to the other gates).
  | { type: 'SET_UNRESOLVED'; unresolved: Unresolved[] }
  // intake-resolvable-inputs (R-4): record a user's pick for one gap (by transform_index).
  // The container then patches the intake + re-submits + dispatches the shrunk SET_UNRESOLVED.
  | { type: 'SET_RESOLUTION'; transformIndex: number; resolution: Resolution }
  | { type: 'SESSION_GONE' };

// Apply a directive graph's nodes onto the agents list, preserving a known
// recording_id (config from a node never carries the binding — same class as F-31).
function syncAgentsFromGraph(prev: AgentData[], nodes: GraphSyncNode[]): AgentData[] {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const syncConfig = (nodeConfig: Record<string, unknown> | undefined, prevDraft: Record<string, unknown>): Record<string, unknown> => {
    if (!nodeConfig) return prevDraft;
    const rid = prevDraft?.recording_id;
    return rid ? { ...nodeConfig, recording_id: rid } : nodeConfig;
  };
  const updated = prev
    .filter((a) => byId.has(a.id))
    .map((a) => {
      const n = byId.get(a.id)!;
      return { ...a, name: n.name || a.name, archetype: n.archetype || a.archetype, mission: n.mission || a.mission, config_draft: syncConfig(n.config, a.config_draft) };
    });
  for (const n of nodes) {
    if (!updated.find((a) => a.id === n.id)) {
      updated.push({ id: n.id, name: n.name || n.id, archetype: n.archetype || 'transform', mission: n.mission || '', config_draft: n.config || {} });
    }
  }
  return updated;
}

export function draftReducer(state: DraftState, action: DraftAction): DraftState {
  switch (action.type) {
    case 'HYDRATE': {
      const p = action.payload;
      // A resumed draft that already carries a proposal (agents) is NOT stale —
      // re-entering propose loads the cached team without an LLM round-trip. A
      // draft with only an analysis (no agents yet) is stale: the first /propose
      // must still generate.
      return {
        ...state,
        sessionId: p.session_id,
        name: typeof p.name === 'string' ? p.name : state.name,
        analysis: p.analysis ?? state.analysis,
        agents: p.agents?.length ? mergeAgents(state.agents, p.agents) : state.agents,
        graph: p.graph?.nodes?.length ? p.graph : state.graph,
        activationResult: p.activation ?? state.activationResult,
        ruleCoverage: p.ruleCoverage ?? state.ruleCoverage,
        phase: resumePhase(p.phase, Boolean(p.agents?.length), Boolean(p.activation)),
        furthestPhase: resumePhase(p.phase, Boolean(p.agents?.length), Boolean(p.activation)),
        proposeStale: !p.agents?.length,
        // R-13: restore the publish-gate inputs from the backend's PERSISTED per-mode
        // verdict only (see hydrateTrialSlice — including absent vs present-empty).
        ...hydrateTrialSlice(state, p),
        // intake-resolvable-inputs (R-4/R-5): restore the resolvable gaps + prior picks so a
        // resumed degraded draft re-shows them and keeps activation blocked regardless of
        // which phase the user resumes at (the gate reads this SoT, not a mounted panel).
        unresolved: Array.isArray(p.unresolved) ? p.unresolved : state.unresolved,
        resolutions: p.resolutions && typeof p.resolutions === 'object' ? p.resolutions : state.resolutions,
      };
    }
    case 'ANALYZE':
      // A genuine (re-)analyze produces a new analysis → the proposal is stale.
      return { ...state, sessionId: action.sessionId, analysis: action.analysis, proposeStale: true };
    case 'SET_SESSION_ID':
      // Async analyze slow path (R-1/R-3): the fresh session exists server-side (POST
      // returned status="analyzing") but no analysis is dispatched yet. Bind its id
      // into the SoT so the SSE subscription effect (keyed on sessionId) connects NOW
      // and the phase_complete{analysis} event hydrates at ~LLM-finish — instead of
      // the user waiting the full FE deadline safety-net. No other state changes.
      return state.sessionId === action.sessionId
        ? state
        : { ...state, sessionId: action.sessionId };
    case 'PROPOSE':
      // The LLM just (re)generated the proposal for the current analysis → no
      // longer stale; re-entering recruit + Tiếp will reuse this cached team.
      // resetTrialForNewProposal voids the PREVIOUS team's trial evidence.
      // R-03: ALWAYS bump furthestPhase (unlock the Đề xuất tab) but only MOVE the
      // view to 'propose' when the user is at the leading edge — an auto-propose
      // fired while the user is parked on Tuyển dụng must not yank them forward.
      return { ...state, agents: action.agents, graph: action.graph, phase: advancePhase(state, 'propose'), proposeStale: false, ...resetTrialForNewProposal(), furthestPhase: maxPhase(state.furthestPhase, 'propose') };
    // Fix C: a team that BECAME non-empty out-of-band (chat build_team tool, an intake
    // build observed via draft_updated) — surface the agents AND unlock the đề xuất so
    // the user is never stranded on recruit with a silent draft change. Mirrors PROPOSE
    // (agents+graph+clear stale+bump furthest+reset trial high-water marks — the new
    // team must be trialed fresh). Graph is OPTIONAL (a draft_updated payload may omit a
    // full graph) — keep the prior graph then.
    // R-03: like PROPOSE, this ALWAYS bumps furthestPhase (unlocking the Đề xuất tab)
    // but only MOVES the view to 'propose' when the user sits at the leading edge — a
    // chat-driven build that lands while the user is reviewing an earlier tab unlocks
    // it without yanking them forward (and a cross-tab graph edit of an already-built
    // team, where phase is already past recruit, likewise never pulls them back).
    case 'TEAM_BUILT':
      // A "build" with zero agents is not a real team: never advance to — nor clear
      // the existing roster into — an empty propose view. Call sites already guard on
      // agents.length > 0 before dispatching; this centralises that invariant in the
      // SoT reducer as defense-in-depth (an explicit navigation must not force-forward
      // onto nothing).
      if (action.agents.length === 0) return state;
      return {
        ...state,
        agents: action.agents,
        graph: action.graph?.nodes ? action.graph : state.graph,
        phase: action.navigation === 'explicit' ? 'propose' : advancePhase(state, 'propose'),
        proposeStale: false,
        ...resetTrialForNewProposal(),
        furthestPhase: maxPhase(state.furthestPhase, 'propose'),
      };
    case 'RELOAD':
      return {
        ...state,
        agents: action.agents ? mergeAgents(state.agents, action.agents) : state.agents,
        graph: action.graph?.nodes ? action.graph : state.graph,
        ruleCoverage: action.ruleCoverage ?? state.ruleCoverage,
      };
    case 'GRAPH_UPDATE':
      return { ...state, graph: action.graph, agents: syncAgentsFromGraph(state.agents, action.nodes) };
    case 'STAMP_RECORDING':
      if (!action.recordingId) return state;
      return {
        ...state,
        agents: state.agents.map((a) => (a.id === action.agentId
          ? { ...a, config_draft: { ...a.config_draft, recording_id: action.recordingId } }
          : a)),
      };
    case 'SET_PHASE':
      return { ...state, phase: action.phase, furthestPhase: maxPhase(state.furthestPhase, action.phase) };
    case 'SET_NAME':
      return { ...state, name: action.name };
    case 'SET_ANALYSIS':
      // A chat refine rewrites the analysis → the proposal's inputs changed, so it
      // is stale and the next /propose must regenerate.
      return { ...state, analysis: action.analysis, proposeStale: true };
    // User override of the LLM-detected domain. Stored on the same Analysis blob
    // (the SoT for `domain`) so every reader — the activate payload, the badge,
    // resume — sees the corrected value with no parallel field to drift. No-op if
    // there is no analysis yet (the picker only renders once analysis exists).
    // A domain change alters a propose input → mark the proposal stale.
    case 'SET_DOMAIN_OVERRIDE':
      if (!state.analysis) return state;
      return { ...state, analysis: { ...state.analysis, domain: action.domain }, proposeStale: true };
    case 'SET_TRIAL':
      // Record the run + its per-mode green mark (R-13): rule on recordTrialRun.
      return { ...state, ...recordTrialRun(state, action.results, action.mode) };
    case 'SET_SAMPLE_AVAILABLE':
      return { ...state, sampleAvailable: action.available };
    case 'SET_PUBLISH_GATE_ENFORCED':
      return { ...state, publishGateEnforced: action.enforced };
    case 'SET_ACTIVATION':
      return { ...state, activationResult: action.activation };
    // intake-resolvable-inputs (R-1): the intake build/confirm/get reported the current
    // resolvable-gap list. Replace wholesale — it is the authoritative shrinking list; []
    // unblocks activation (subject to the publish + contract gates).
    case 'SET_UNRESOLVED':
      return { ...state, unresolved: action.unresolved };
    // intake-resolvable-inputs (R-4): record ONE gap's pick (by transform_index). This is
    // the durable audit of choices; the container applies it onto the intake, re-submits,
    // and dispatches the shrunk SET_UNRESOLVED (so `unresolved` — not this map — gates).
    case 'SET_RESOLUTION':
      return { ...state, resolutions: { ...state.resolutions, [action.transformIndex]: action.resolution } };
    case 'SESSION_GONE':
      return { ...initialDraftState };
    default:
      return state;
  }
}
