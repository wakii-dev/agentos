// Trial verdict-lifecycle hydration — the FULL chain, end to end (MR !394 Package 3B).
//
// The Stage-18 exit gate asks for one trace: **GET detail → typed API → HYDRATE →
// DraftState → the publish/activation gate decision.** Every hop below is the REAL
// production code path — no mock of `@/lib/api`, no hand-built projection:
//
//   1. an HTTP JSON body for `GET /v1/teams/{id}`, shaped exactly as the Package-3B
//      backend persists it (`services/api/teams_trial_state.py::not_ready_payload` /
//      `executed_payload`, projected by `routes_teams_drafts.py:260,264,268`), served
//      through a stubbed `fetch`;
//   2. the typed client `api.teamGet` → `lib/trialApi.mapTeamDetailTrial` (the
//      presence-preserving projection);
//   3. the HYDRATE payload spelled EXACTLY as the host spells it
//      (`pages-next/TeamCreation.tsx:852-861`, field-by-field, so an omitted projection
//      key arrives as a present key holding `undefined`);
//   4. `draftReducer` — the ONE durable writer (teams-wizard INV-2), reached through the
//      real HYDRATE case, not the slice transition in isolation;
//   5. `evaluatePublishGate(state.trialModeGreen, state.sampleAvailable)` — the decision
//      that enables/disables the activate button, plus a transcription of the BACKEND
//      activate gate (`services/api/_teams_gates.py::_publish_gate_block_reason`) reading
//      the SAME `trial_status` object, so FE and BE are proven to agree at each step.
//
// The two cases are the spec's own proof for 3B: the not-ready path (seeded stale failed
// rows + a prior green Mode B must BOTH be cleared, both gates stay closed) and a normal
// executed run (nothing regresses — rows and greens restore, both gates open).
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { api } from '@/lib/api';
import { mapTeamDetailTrial, type TeamDetailTrialWire } from '@/lib/trialApi';
import {
  hydrateTrialSlice, initialTrialSlice, type TrialSlice,
} from '@/pages-next/teamCreation/draftTrialSlice';
import {
  draftReducer, initialDraftState, evaluatePublishGate,
  type DraftState, type TrialResult,
} from '@/pages-next/teamCreation/draftReducer';

// ── Harness ──────────────────────────────────────────────────────────────────

/** Stub `fetch` with one JSON body, the way the moved matrix block below expects. */
function stubJson(body: unknown, status = 200) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), {
    status, statusText: 'OK', headers: { 'content-type': 'application/json' },
  })));
}

/** A trial row in the WIRE shape (structurally the reducer's `TrialResult`). */
const row = (status = 'pass'): TrialResult => ({ agent_name: 'An A', status, duration_ms: 1, output_summary: 'ok', mode: 'executed' });

function stubTeamGet(trialWire: Record<string, unknown>) {
  stubJson({
    ok: true,
    data: {
      session_id: 's-3b', name: 'Đối soát', phase: 'trial', status: 'draft',
      analysis: null, team_proposal: null, current_graph: null, activation: null,
      ...trialWire,
    },
  });
}

const failRow = (name = 'An A'): TrialResult => ({ agent_name: name, status: 'fail', duration_ms: 4, output_summary: 'thiếu cột', mode: 'executed' });
const passRow = (name = 'An A'): TrialResult => ({ agent_name: name, status: 'pass', duration_ms: 4, output_summary: 'ok', mode: 'executed' });

/** The draft as the spec's proof seeds it: STALE failed rows on screen and a prior GREEN
 *  Mode B (plus a Mode A green), with tenant enforcement armed. */
const seededStaleGreen = (): DraftState => ({
  ...initialDraftState,
  sessionId: 's-3b',
  phase: 'trial',
  furthestPhase: 'trial',
  trialResults: [failRow()],
  lastTrialMode: 'real',
  trialModeGreen: { sample: true, real: true },
  sampleAvailable: false,
  publishGateEnforced: true,
});

/** Hops 1→4: wire JSON → api.teamGet → the host's HYDRATE spelling → draftReducer. */
async function traceToDraftState(prev: DraftState, trialWire: Record<string, unknown>): Promise<DraftState> {
  stubTeamGet(trialWire);
  const d = await api.teamGet('s-3b');
  return draftReducer(prev, {
    type: 'HYDRATE',
    payload: {
      session_id: d.session_id, name: d.name, analysis: d.analysis,
      agents: d.agents, graph: d.graph, activation: d.activation,
      trialResults: d.trialResults, phase: d.phase,
      trialStatus: d.trialStatus,
      publishGateEnabled: d.publishGateEnabled,
    },
  });
}

/**
 * The BACKEND activate gate, transcribed from
 * `services/api/_teams_gates.py::_publish_gate_block_reason` (stages 1 and 2). It reads
 * the persisted `trial_status` — the very object the wire carries — so running it beside
 * the FE gate on the same fixture proves the two are in lock-step rather than merely
 * both closed by luck.
 *
 * Senior review [P2]: the transcription must mirror PYTHON truthiness, not JavaScript's.
 * The original wrote `status.mode_a ?? undefined`, but the backend writes
 * `status.get("mode_a") or {}` and then tests `if mode_a:` — an EMPTY dict is falsy in
 * Python and truthy in JS, so a `{mode_a: {}}` verdict took a different branch on each
 * side and the "lock-step" claim would have been proved against the wrong rule. `asDict`
 * below reproduces `or {}` + the emptiness test exactly; the pinned fixture
 * `an empty per-mode entry takes the same branch on both sides` is the regression guard.
 */
function backendPublishBlock(trialStatus: Record<string, unknown> | null | undefined): string | null {
  const status = (trialStatus ?? {}) as Record<string, unknown>;
  // Python: `x = status.get(key) or {}` … `if x:` — only a NON-EMPTY object is truthy.
  const asDict = (v: unknown): Record<string, unknown> | null => (
    typeof v === 'object' && v !== null && !Array.isArray(v) && Object.keys(v).length > 0
      ? v as Record<string, unknown>
      : null
  );
  const modeA = asDict(status.mode_a);
  const modeB = asDict(status.mode_b);
  if (modeA && !['pass', 'simulated'].includes(String(modeA.overall_status))) return 'TRIAL_MODE_A_NOT_GREEN';
  if (!modeB) return 'TRIAL_REAL_REQUIRED';
  if (!modeB.real_pass) return 'TRIAL_REAL_NOT_GREEN';
  return null;
}

beforeEach(() => { localStorage.setItem('agentops.token', 'tkn'); });
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

// ── The not-ready path: present-empty CLEARS ─────────────────────────────────

describe('GET → typed API → HYDRATE → DraftState → gate: the not-ready verdict', () => {
  /** The wire after a readiness refusal, exactly as `not_ready_payload` persists it:
   *  `trial_results` emptied and `trial_status` REPLACED by a latest-only refusal, so no
   *  `mode_a`/`mode_b` authority survives for this proposal revision. */
  const notReadyWire = () => ({
    trial_results: [],
    trial_status: {
      latest: {
        overall_status: 'not_ready', mode: 'real_end_to_end',
        real_pass: false, any_simulated: false, not_ready: true, agents: [],
      },
    },
    publish_gate_enabled: true,
  });

  it('clears the stale rows and the stale green, and BOTH gates stay closed', async () => {
    const before = seededStaleGreen();
    // The pre-state really is the dangerous one: stale rows on screen AND a real green.
    expect(before.trialResults).toHaveLength(1);
    expect(evaluatePublishGate(before.trialModeGreen, before.sampleAvailable).canPublish).toBe(true);

    const after = await traceToDraftState(before, notReadyWire());

    // Hop 4 — DraftState: rows cleared (present-empty `trial_results`), both per-mode
    // greens dropped (the per-mode map is gone from the present `trial_status`).
    expect(after.trialResults).toEqual([]);
    expect(after.trialModeGreen).toEqual({ sample: false, real: false });
    expect(after.lastTrialMode).toBe('real');   // display-only: `latest.mode` is real_end_to_end
    expect(after.publishGateEnforced).toBe(true);

    // Hop 5 — the gate decision, on both sides of the boundary.
    expect(evaluatePublishGate(after.trialModeGreen, after.sampleAvailable))
      .toEqual({ canPublish: false, reason: 'no_real_run' });
    expect(backendPublishBlock(notReadyWire().trial_status)).toBe('TRIAL_REAL_REQUIRED');
  });

  it('is the ONLY thing that clears them — the same wire with the keys ABSENT keeps both', async () => {
    // The negative half of the exit-gate clause. An older server that projects no trial
    // keys asserts nothing, so the resume leaves the draft's trial state untouched; the
    // clear above is therefore caused by the PRESENT-EMPTY values, not by hydrating at all.
    const after = await traceToDraftState(seededStaleGreen(), {});
    expect(after.trialResults).toEqual([failRow()]);
    expect(after.trialModeGreen).toEqual({ sample: true, real: true });
    expect(after.publishGateEnforced).toBe(true);
  });

  it('survives a second hydrate of the same not-ready wire (idempotent, no drift)', async () => {
    const once = await traceToDraftState(seededStaleGreen(), notReadyWire());
    const twice = await traceToDraftState(once, notReadyWire());
    expect(twice.trialResults).toEqual([]);
    expect(twice.trialModeGreen).toEqual(once.trialModeGreen);
    expect(evaluatePublishGate(twice.trialModeGreen, twice.sampleAvailable).canPublish).toBe(false);
  });

  it('an empty per-mode entry takes the same branch on both sides', async () => {
    // Senior review [P2]: the transcription guard. `{mode_a: {}, mode_b: {}}` is the shape
    // where Python and JavaScript truthiness disagree — Python's `or {}` + `if x:` treats
    // an empty dict as ABSENT, so the real backend returns TRIAL_REAL_REQUIRED (stage 1
    // skipped, stage 2 has no Mode B). A JS-truthy transcription would have returned
    // TRIAL_MODE_A_NOT_GREEN here: same "blocked" verdict, DIFFERENT rule — exactly the
    // way a transcription test can end up agreeing with itself instead of with the code.
    const wire = { trial_results: [], trial_status: { mode_a: {}, mode_b: {} }, publish_gate_enabled: true };
    expect(backendPublishBlock(wire.trial_status)).toBe('TRIAL_REAL_REQUIRED');

    const after = await traceToDraftState(seededStaleGreen(), wire);
    expect(after.trialModeGreen).toEqual({ sample: false, real: false });
    expect(evaluatePublishGate(after.trialModeGreen, after.sampleAvailable).canPublish).toBe(false);
  });

  it('a no-verdict wire ({} status + [] rows) also clears and closes both gates', async () => {
    // `teams_trial_state.no_verdict_payload` — what every wizard reset (propose, spec
    // edit, graph op, invalidation) persists. Both halves present and empty.
    const wire = { trial_results: [], trial_status: {}, publish_gate_enabled: true };
    const after = await traceToDraftState(seededStaleGreen(), wire);
    expect(after.trialResults).toEqual([]);
    expect(after.trialModeGreen).toEqual({ sample: false, real: false });
    expect(after.lastTrialMode).toBeNull();
    expect(evaluatePublishGate(after.trialModeGreen, after.sampleAvailable).canPublish).toBe(false);
    expect(backendPublishBlock(wire.trial_status)).toBe('TRIAL_REAL_REQUIRED');
  });
});

// ── The executed path: nothing regresses ─────────────────────────────────────

describe('GET → typed API → HYDRATE → DraftState → gate: a normal executed run', () => {
  /** `executed_payload` after a clean Mode-B run over a session that also passed Mode A. */
  const executedWire = () => ({
    trial_results: [passRow(), passRow('An B')],
    trial_status: {
      latest: { overall_status: 'pass', mode: 'real_end_to_end', real_pass: true, any_simulated: false },
      mode_a: { overall_status: 'pass', mode: 'sample', real_pass: false, any_simulated: true },
      mode_b: { overall_status: 'pass', mode: 'real_end_to_end', real_pass: true, any_simulated: false },
    },
    publish_gate_enabled: true,
  });

  it('restores the rows and both greens, and BOTH gates open', async () => {
    const after = await traceToDraftState({ ...initialDraftState }, executedWire());
    expect(after.trialResults).toEqual([passRow(), passRow('An B')]);
    expect(after.trialModeGreen).toEqual({ sample: true, real: true });
    expect(after.lastTrialMode).toBe('real');
    expect(after.publishGateEnforced).toBe(true);
    expect(evaluatePublishGate(after.trialModeGreen, after.sampleAvailable))
      .toEqual({ canPublish: true, reason: 'ready' });
    expect(backendPublishBlock(executedWire().trial_status)).toBeNull();
  });

  it('an executed run with a simulated Mode B restores rows but keeps both gates closed', async () => {
    // The no-false-green rule end to end: `real_pass:false` + `any_simulated:true`.
    const wire = {
      trial_results: [passRow()],
      trial_status: {
        latest: { overall_status: 'simulated', mode: 'real_end_to_end', real_pass: false, any_simulated: true },
        mode_b: { overall_status: 'simulated', mode: 'real_end_to_end', real_pass: false, any_simulated: true },
      },
      publish_gate_enabled: true,
    };
    const after = await traceToDraftState({ ...initialDraftState }, wire);
    expect(after.trialResults).toHaveLength(1);
    expect(after.trialModeGreen.real).toBe(false);
    expect(evaluatePublishGate(after.trialModeGreen, after.sampleAvailable).canPublish).toBe(false);
    expect(backendPublishBlock(wire.trial_status)).toBe('TRIAL_REAL_NOT_GREEN');
  });

  it('an executed run does not resurrect rows the next not-ready refusal clears', async () => {
    // The whole lifecycle in one chain: executed (green, gate open) → readiness refusal
    // (cleared, gate closed) → executed again (green, gate open). Each step is a real
    // GET → mapping → HYDRATE hop over the previous DraftState.
    const green = await traceToDraftState({ ...initialDraftState }, executedWire());
    expect(evaluatePublishGate(green.trialModeGreen, green.sampleAvailable).canPublish).toBe(true);

    const refused = await traceToDraftState(green, {
      trial_results: [],
      trial_status: { latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false, not_ready: true } },
      publish_gate_enabled: true,
    });
    expect(refused.trialResults).toEqual([]);
    expect(evaluatePublishGate(refused.trialModeGreen, refused.sampleAvailable).canPublish).toBe(false);

    const greenAgain = await traceToDraftState(refused, executedWire());
    expect(greenAgain.trialResults).toHaveLength(2);
    expect(evaluatePublishGate(greenAgain.trialModeGreen, greenAgain.sampleAvailable).canPublish).toBe(true);
  });

  it('DraftState stays the only writer: HYDRATE touches no field outside the trial slice', async () => {
    // INV-2 in the trace itself — everything the payload does not carry is untouched, and
    // the trial keys stay FLAT on the state (no nested trial bag, i.e. no second store).
    const before = { ...seededStaleGreen(), name: 'Đối soát', unresolved: [] };
    const after = await traceToDraftState(before, executedWire());
    expect(Object.keys(after)).toEqual(Object.keys(initialDraftState));
    expect('trial' in after).toBe(false);
    expect(after.sessionId).toBe('s-3b');
    expect(after.sampleAvailable).toBe(before.sampleAvailable);  // GET detail never carries it
  });
});

// ── Stage-15 agreement matrix: wire → typed api → reducer ───────────────────
// MOVED here verbatim from `trialApiContract.test.ts` when that boundary file crossed
// the 500-line source gate. Same names, same assertions, same `SUPERSEDES` notes — this
// is the slice-level half of the same chain the traces above exercise end to end.

describe('trial API ↔ reducer agreement (Stage-15 matrix)', () => {
  // A resume of a draft that already has rows on screen and both greens earned.
  const prev = (): TrialSlice => ({
    trialResults: [row()],
    lastTrialMode: 'real',
    trialModeGreen: { sample: true, real: true },
    sampleAvailable: true,
    publishGateEnforced: true,
  });

  /** The exact hop the host performs: teamGet's trial keys become the HYDRATE input. */
  const traceHydrate = async (wireData: Record<string, unknown>): Promise<TrialSlice> => {
    stubJson({ ok: true, data: { session_id: 's1', name: null, phase: 'trial', status: 'draft', analysis: null, team_proposal: null, current_graph: null, activation: null, ...wireData } });
    const d = await api.teamGet('s1');
    return hydrateTrialSlice(prev(), {
      trialResults: d.trialResults,
      trialStatus: d.trialStatus,
      publishGateEnabled: d.publishGateEnabled,
    });
  };

  it('wire trial fields ABSENT → the whole prior trial state is KEPT (nothing is asserted)', async () => {
    // SUPERSEDES 'wire trial fields ABSENT → rows kept, greens reset, enforcement dropped
    // to false'. With the projection presence-preserving, an older server that carries no
    // trial keys no longer silently resets the gate marks or disarms enforcement: the
    // payload asserts nothing, so nothing changes.
    const out = await traceHydrate({});
    expect(out).toEqual(prev());
  });

  it('wire trial_results PRESENT-BUT-EMPTY now CLEARS the rows (absent still keeps them)', async () => {
    // SUPERSEDES 'wire trial_results PRESENT-BUT-EMPTY gives the SAME reducer outcome as
    // absent'. This is the Stage-18 exit-gate clause: the distinction is preserved at the
    // MAPPING layer, so the reducer can act on it.
    const fromAbsent = await traceHydrate({});
    const fromEmpty = await traceHydrate({ trial_results: [] });
    expect(fromAbsent.trialResults).toEqual([row()]);
    expect(fromEmpty.trialResults).toEqual([]);
    expect(fromEmpty).not.toEqual(fromAbsent);
  });

  it('wire trial_status PRESENT-BUT-EMPTY and PRESENT-NULL drop the greens; absent keeps them', async () => {
    // SUPERSEDES 'wire trial_status PRESENT-BUT-EMPTY and PRESENT-NULL match absent, at
    // both layers'. Both empty spellings are a present "no verdict" → gate CLOSED.
    for (const wire of [{ trial_status: {} }, { trial_status: null }]) {
      const out = await traceHydrate(wire);
      expect(out.trialModeGreen).toEqual({ sample: false, real: false });
      expect(out.lastTrialMode).toBeNull();
    }
    const fromAbsent = await traceHydrate({});
    expect(fromAbsent.trialModeGreen).toEqual({ sample: true, real: true });
    expect(fromAbsent.lastTrialMode).toBe('real');
  });

  it('the not-ready wire shape clears the rows AND the stale green in ONE hydrate', async () => {
    // The full Package-3B refusal state on the wire (rows emptied + latest-only status).
    const out = await traceHydrate({
      trial_results: [],
      trial_status: { latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false } },
      publish_gate_enabled: true,
    });
    expect(out.trialResults).toEqual([]);
    expect(out.trialModeGreen).toEqual({ sample: false, real: false });
    expect(out.publishGateEnforced).toBe(true);
  });

  it('a persisted real green survives the whole boundary', async () => {
    const out = await traceHydrate({
      trial_results: [row()],
      trial_status: { latest: { mode: 'real_end_to_end' }, mode_a: { overall_status: 'pass' }, mode_b: { real_pass: true } },
      publish_gate_enabled: true,
    });
    expect(out.trialModeGreen).toEqual({ sample: true, real: true });
    expect(out.lastTrialMode).toBe('real');
    expect(out.publishGateEnforced).toBe(true);
  });

  it('a persisted Mode-B overall pass WITHOUT real_pass stays closed across the boundary', async () => {
    const out = await traceHydrate({ trial_status: { mode_b: { overall_status: 'pass' } } });
    expect(out.trialModeGreen.real).toBe(false);
  });

  it('the mapped projection is a valid reducer HYDRATE input for every wire shape', () => {
    // Type-level agreement: whatever mapTeamDetailTrial returns is accepted by the
    // reducer transition without a cast, for the absent case and the populated case —
    // including the now-optional keys, which the reducer reads as "keep the prior value".
    const shapes: TeamDetailTrialWire[] = [{}, { trial_results: [] }, { trial_status: {} }, { trial_results: [row()], trial_status: { mode_b: { real_pass: true } }, publish_gate_enabled: true }];
    for (const wire of shapes) {
      const m = mapTeamDetailTrial(wire);
      const out = hydrateTrialSlice(initialTrialSlice, { trialResults: m.trialResults, trialStatus: m.trialStatus, publishGateEnabled: m.publishGateEnabled });
      expect(Object.keys(out).sort()).toEqual(['lastTrialMode', 'publishGateEnforced', 'sampleAvailable', 'trialModeGreen', 'trialResults']);
    }
  });

  it('the host spelling of an omitted key (present-with-undefined) reads as ABSENT', () => {
    // `pages-next/TeamCreation.tsx` spreads the projection field-by-field, so an omitted
    // key arrives at the reducer as a PRESENT key holding `undefined`. The repo does not
    // enable `exactOptionalPropertyTypes`, so that is legal TypeScript — and it is why the
    // reducer's presence test is `=== undefined` and NOT the `in` operator, which reports
    // key existence and would wipe state on every legacy resume.
    const m = mapTeamDetailTrial({});
    const spreadLikeTheHost = { trialResults: m.trialResults, trialStatus: m.trialStatus, publishGateEnabled: m.publishGateEnabled };
    expect('trialResults' in spreadLikeTheHost).toBe(true);
    expect(hydrateTrialSlice(prev(), spreadLikeTheHost)).toEqual(prev());
  });
});
