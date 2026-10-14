// Characterization of the DraftState TRIAL slice (Package 3A.2 — extraction) plus the
// ONE semantic change Package 3B made to it: HYDRATE is now presence-aware, so a wire
// field that is PRESENT-BUT-EMPTY CLEARS the state it owns while an ABSENT field keeps
// the prior value. The 3A.2 pins that recorded the old collapse were not deleted — each
// one is rewritten in place with `SUPERSEDES '<old test name>'` and the reason, so the
// move is reviewable line by line.
//
// Two things are proved together on purpose:
//   1. the slice transitions (draftTrialSlice) behave exactly as documented, and
//   2. `draftReducer` is still the ONE writer — it delegates to those transitions, and
//      the trial fields of the state it returns equal the transition's output.
import { describe, it, expect } from 'vitest';
import {
  draftReducer, initialDraftState,
  type DraftState, type AgentData,
} from '@/pages-next/teamCreation/draftReducer';
import {
  initialTrialSlice, hydrateTrialSlice, recordTrialRun, resetTrialForNewProposal,
  allRealPass, sampleStagePass, evaluatePublishGate,
  type TrialSlice, type TrialResult, type TrialHydrateInput,
} from '@/pages-next/teamCreation/draftTrialSlice';

const pass = (name = 'A'): TrialResult => ({ agent_name: name, status: 'pass', duration_ms: 1, output_summary: 'ok', mode: 'executed' });
const sim = (name = 'A'): TrialResult => ({ agent_name: name, status: 'simulated', duration_ms: 1, output_summary: 'm', mode: 'simulated' });
const fail = (name = 'A'): TrialResult => ({ agent_name: name, status: 'fail', duration_ms: 1, output_summary: 'x', mode: 'executed' });
const agent = (id: string): AgentData => ({ id, name: id, archetype: 'transform', mission: 'm', config_draft: {} });

// The five trial fields, lifted off any state-like object.
const TRIAL_KEYS = ['trialResults', 'lastTrialMode', 'trialModeGreen', 'sampleAvailable', 'publishGateEnforced'] as const;
const slice = (s: TrialSlice): TrialSlice => ({
  trialResults: s.trialResults,
  lastTrialMode: s.lastTrialMode,
  trialModeGreen: s.trialModeGreen,
  sampleAvailable: s.sampleAvailable,
  publishGateEnforced: s.publishGateEnforced,
});

// A draft mid-flow with BOTH greens earned, rows on screen and both backend flags armed.
const greenState = (): DraftState => ({
  ...initialDraftState,
  sessionId: 's1',
  phase: 'trial',
  furthestPhase: 'trial',
  // SET_DOMAIN_OVERRIDE is a no-op without an analysis, so a realistic mid-flow draft has one.
  analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [], summary: 's', data_sources: [], human_gates: [] },
  agents: [agent('a1')],
  trialResults: [pass('a1')],
  lastTrialMode: 'real',
  trialModeGreen: { sample: true, real: true },
  sampleAvailable: true,
  publishGateEnforced: true,
});

// HYDRATE through the reducer, returning just the trial half.
const hydrated = (prev: DraftState, payload: TrialHydrateInput & { session_id?: string; agents?: AgentData[]; phase?: string }): TrialSlice =>
  slice(draftReducer(prev, { type: 'HYDRATE', payload: { session_id: 's1', ...payload } }));

describe('trial slice — HYDRATE: absent vs present-but-empty', () => {
  // trialResults: ABSENT keeps the rows, PRESENT (even `[]`) replaces them.
  it('trialResults ABSENT keeps the rows already on screen', () => {
    expect(hydrated(greenState(), {}).trialResults).toEqual([pass('a1')]);
  });

  it('trialResults PRESENT-BUT-EMPTY CLEARS the rows', () => {
    // SUPERSEDES 'trialResults PRESENT-BUT-EMPTY also keeps the rows (today it cannot
    // clear them)'. Package 3B: `rows !== undefined ? rows : prev` replaced
    // `p.trialResults?.length ? … : prev`. The backend's atomic not-ready transition
    // empties `trial_results` in the same statement that drops the stale verdict, and the
    // wire carries that `[]` through the now presence-preserving projection — so a resume
    // must wipe the stale table instead of showing pass/fail rows the server discarded.
    const s = hydrated(greenState(), { trialResults: [] });
    expect(s.trialResults).toEqual([]);
    expect(s.trialResults).not.toEqual(hydrated(greenState(), {}).trialResults);
  });

  it('trialResults PRESENT-AND-NON-EMPTY replaces the rows', () => {
    expect(hydrated(greenState(), { trialResults: [fail('a1'), sim('a2')] }).trialResults)
      .toEqual([fail('a1'), sim('a2')]);
  });

  // trialStatus: PRESENT re-derives the gate marks (so every empty spelling closes the
  // gate — the no-false-green rule); ABSENT asserts nothing and keeps them.
  it('trialStatus ABSENT keeps the prior gate marks (the payload asserts no verdict)', () => {
    // SUPERSEDES 'trialStatus ABSENT resets both greens and lastTrialMode (gate hydrates
    // CLOSED)'. Package 3B: the marks are re-derived only when the payload actually
    // carries a verdict. The no-false-green property is unchanged where it matters — a
    // FRESH page load starts from `initialTrialSlice` (both greens false), so a legacy /
    // pre-R-13 resume still hydrates CLOSED (pinned further down). What changed is that a
    // partial re-hydrate no longer silently revokes a green the server still asserts.
    const s = hydrated(greenState(), { trialResults: [pass('a1')] });
    expect(s.trialModeGreen).toEqual({ sample: true, real: true });
    expect(s.lastTrialMode).toBe('real');
  });

  it('trialStatus PRESENT-BUT-EMPTY ({}) resets both greens and lastTrialMode', () => {
    // SUPERSEDES 'trialStatus PRESENT-BUT-EMPTY ({}) behaves identically to absent'. The
    // two are now DIFFERENT inputs: `{}` is the server saying "no verdict" (the
    // `no_verdict` state written by `teams_trial_state.no_verdict_payload`), so the gate
    // hydrates CLOSED; absence is the server saying nothing at all.
    const s = hydrated(greenState(), { trialStatus: {} });
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    expect(s.lastTrialMode).toBeNull();
    expect(evaluatePublishGate(s.trialModeGreen, s.sampleAvailable).canPublish).toBe(false);
    expect(s).not.toEqual(hydrated(greenState(), {}));
  });

  it('trialStatus PRESENT-AS-NULL behaves like present-empty, not like absent', () => {
    // SUPERSEDES 'trialStatus PRESENT-AS-NULL behaves identically to absent'. `null` is a
    // present empty verdict (the JSONB tolerance `lib/trialApi` mirrors by mapping a wire
    // `null` to `{}`), so it CLEARS — fail-closed. Only `undefined` means "carried nothing".
    expect(hydrated(greenState(), { trialStatus: null })).toEqual(hydrated(greenState(), { trialStatus: {} }));
    expect(hydrated(greenState(), { trialStatus: null })).not.toEqual(hydrated(greenState(), {}));
  });

  it('trialStatus present with EMPTY per-mode summaries still yields no green', () => {
    // `{mode_a:{}}` is present but carries no verdict → not a pass; `latest:{}` has no
    // mode → lastTrialMode null. Presence alone never opens the gate.
    const s = hydrated(greenState(), { trialStatus: { latest: {}, mode_a: {}, mode_b: {} } });
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    expect(s.lastTrialMode).toBeNull();
  });

  it('the not-ready verdict clears the rows AND drops the stale green in one HYDRATE', () => {
    // The Package-3B `not_ready` state exactly as `not_ready_payload` persists it: the
    // whole per-mode map is REPLACED by a latest-only refusal and the rows are emptied, so
    // a previously green mode_b can no longer satisfy the publish gate for this revision.
    const s = hydrated(greenState(), {
      trialResults: [],
      trialStatus: { latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false } },
      publishGateEnabled: true,
    });
    expect(s.trialResults).toEqual([]);
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    expect(s.publishGateEnforced).toBe(true);
    expect(evaluatePublishGate(s.trialModeGreen, s.sampleAvailable).canPublish).toBe(false);
  });

  it('trialStatus present with real verdicts restores exactly those greens', () => {
    const s = hydrated({ ...initialDraftState }, {
      trialStatus: {
        latest: { mode: 'real_end_to_end', real_pass: true },
        mode_a: { overall_status: 'simulated', mode: 'sample' },
        mode_b: { overall_status: 'pass', mode: 'real_end_to_end', real_pass: true },
      },
    });
    expect(s.trialModeGreen).toEqual({ sample: true, real: true });
    expect(s.lastTrialMode).toBe('real');
  });

  it('a persisted FAILED Mode A is not a stage green', () => {
    // Only 'pass' or 'simulated' clear the sample stage — the negative half of the rule
    // the previous test asserts positively (a persisted 'fail'/'error' must stay closed).
    for (const overall_status of ['fail', 'error', 'running', '']) {
      const s = hydrated(greenState(), { trialStatus: { mode_a: { overall_status } } });
      expect(s.trialModeGreen, `mode_a.overall_status=${JSON.stringify(overall_status)}`)
        .toEqual({ sample: false, real: false });
    }
  });

  it('Mode B green comes from real_pass ONLY — overall_status "pass" is not enough', () => {
    // The no-false-green rule at its sharpest: a persisted Mode B whose overall verdict
    // reads 'pass' but whose real_pass is false/absent must NOT open the gate (that
    // combination is exactly what a run with simulated rows persists).
    const passNoReal = hydrated(greenState(), { trialStatus: { mode_b: { overall_status: 'pass', real_pass: false } } });
    expect(passNoReal.trialModeGreen).toEqual({ sample: false, real: false });
    const passAbsentReal = hydrated(greenState(), { trialStatus: { mode_b: { overall_status: 'pass', any_simulated: true } } });
    expect(passAbsentReal.trialModeGreen).toEqual({ sample: false, real: false });
    // …and real_pass alone suffices, regardless of the overall label.
    const realOnly = hydrated(greenState(), { trialStatus: { mode_b: { real_pass: true } } });
    expect(realOnly.trialModeGreen).toEqual({ sample: false, real: true });
  });

  it('an UNRECOGNISED latest.mode hydrates as "real" (not null, not sample)', () => {
    // CURRENT rule, pinned because it is surprising: lastModeFromTrialStatus maps only
    // 'sample' to 'sample' and EVERYTHING else present to 'real'. lastTrialMode is a
    // display/telemetry fact (the gate reads trialModeGreen), so an unknown backend mode
    // string is reported as real rather than dropped — a later lifecycle change that
    // wants strict parsing has to move this test.
    expect(hydrated(greenState(), { trialStatus: { latest: { mode: 'real_end_to_end' } } }).lastTrialMode).toBe('real');
    expect(hydrated(greenState(), { trialStatus: { latest: { mode: 'sample' } } }).lastTrialMode).toBe('sample');
    expect(hydrated(greenState(), { trialStatus: { latest: { mode: 'something_new' } } }).lastTrialMode).toBe('real');
    expect(hydrated(greenState(), { trialStatus: { latest: { mode: '' } } }).lastTrialMode).toBeNull();
  });

  // sampleAvailable / publishGateEnabled: absent KEEPS, present-false OVERWRITES.
  it('sampleAvailable ABSENT keeps the prior flag; PRESENT false overwrites it', () => {
    expect(hydrated(greenState(), {}).sampleAvailable).toBe(true);
    expect(hydrated(greenState(), { sampleAvailable: false }).sampleAvailable).toBe(false);
  });

  it('publishGateEnabled ABSENT keeps the prior flag; PRESENT false overwrites it', () => {
    expect(hydrated(greenState(), {}).publishGateEnforced).toBe(true);
    expect(hydrated(greenState(), { publishGateEnabled: false }).publishGateEnforced).toBe(false);
  });

  it('HYDRATE never derives proposeStale from trial rows (only from agents)', () => {
    // A resumed draft with trial rows but no proposal is still stale.
    const s = draftReducer(initialDraftState, { type: 'HYDRATE', payload: { session_id: 's1', trialResults: [pass()] } });
    expect(s.proposeStale).toBe(true);
    const withTeam = draftReducer(initialDraftState, { type: 'HYDRATE', payload: { session_id: 's1', agents: [agent('a1')], trialResults: [pass()] } });
    expect(withTeam.proposeStale).toBe(false);
  });

  it('the reducer HYDRATE trial half equals hydrateTrialSlice (delegation, not a copy)', () => {
    const prev = greenState();
    const payloads: TrialHydrateInput[] = [
      {},
      { trialResults: [] },
      { trialResults: [pass('a1')] },
      { trialStatus: {} },
      { trialStatus: null },
      { trialStatus: { latest: { mode: 'sample' }, mode_a: { overall_status: 'pass' } } },
      { sampleAvailable: false, publishGateEnabled: false },
    ];
    for (const p of payloads) {
      expect(hydrated(prev, p)).toEqual(hydrateTrialSlice(prev, p));
    }
  });
});

describe('trial slice — SET_TRIAL (recordTrialRun)', () => {
  it('a real run sets the real green ONLY on a clean, zero-simulated all-pass', () => {
    expect(recordTrialRun(initialTrialSlice, [pass()], 'real').trialModeGreen).toEqual({ sample: false, real: true });
    expect(recordTrialRun(initialTrialSlice, [pass(), sim()], 'real').trialModeGreen).toEqual({ sample: false, real: false });
  });

  it('a sample run tolerates by-design simulated rows', () => {
    expect(recordTrialRun(initialTrialSlice, [pass(), sim()], 'sample').trialModeGreen).toEqual({ sample: true, real: false });
    expect(recordTrialRun(initialTrialSlice, [pass(), fail()], 'sample').trialModeGreen).toEqual({ sample: false, real: false });
  });

  it('mode ABSENT records a non-real run and leaves BOTH greens untouched (same object)', () => {
    const prev = slice(greenState());
    const out = recordTrialRun(prev, [pass()]);
    expect(out.lastTrialMode).toBeNull();
    expect(out.trialModeGreen).toBe(prev.trialModeGreen); // not even copied
    expect(out.trialResults).toEqual([pass()]);
  });

  it('an EMPTY result list is a settled run: rows cleared, THAT mode revoked, other kept', () => {
    // This is the not-ready dispatch (`SET_TRIAL results: [] mode`) — neither gate
    // helper counts "nothing ran" as a pass, so the mode's green is revoked.
    expect(allRealPass([])).toBe(false);
    expect(sampleStagePass([])).toBe(false);
    const afterReal = recordTrialRun(slice(greenState()), [], 'real');
    expect(afterReal.trialResults).toEqual([]);
    expect(afterReal.trialModeGreen).toEqual({ sample: true, real: false });
    const afterSample = recordTrialRun(slice(greenState()), [], 'sample');
    expect(afterSample.trialModeGreen).toEqual({ sample: false, real: true });
  });

  it('greens are per-mode high-water: re-running one mode never closes the other', () => {
    let s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass(), sim()], mode: 'sample' });
    s = draftReducer(s, { type: 'SET_TRIAL', results: [pass()], mode: 'real' });
    s = draftReducer(s, { type: 'SET_TRIAL', results: [pass(), sim()], mode: 'sample' });
    expect(s.trialModeGreen).toEqual({ sample: true, real: true });
    expect(evaluatePublishGate(s.trialModeGreen, s.sampleAvailable).canPublish).toBe(true);
  });

  it('a SKIPPED row is judged like the simulated row above it, on BOTH paths (R-4)', () => {
    // spec trial-sample-grounding R-4: an agent under a simulated/errored step is reported
    // 'skipped'. The backend rolls pass+simulated+skipped up to 'simulated', which the server
    // activate gate and the resume path both accept for the Mode-A stage. The POST path must
    // agree, or the same run blocks with 'sample_first' and then unblocks after an F5.
    const skip = (name = 'C'): TrialResult => ({
      agent_name: name, status: 'skipped', duration_ms: 1,
      output_summary: 'Bỏ qua', mode: 'skipped',
    });
    expect(sampleStagePass([sim('A'), skip('B')])).toBe(true);
    // …and it still can NEVER open the real gate: nothing was verified on that step.
    expect(allRealPass([pass('A'), skip('B')])).toBe(false);

    // POST path (recordTrialRun) and resume path (hydrate from the backend roll-up) agree.
    const viaPost = recordTrialRun(initialTrialSlice, [sim('A'), skip('B')], 'sample');
    expect(viaPost.trialModeGreen.sample).toBe(true);
    const viaResume = hydrateTrialSlice(initialTrialSlice, {
      trialResults: [sim('A'), skip('B')],
      trialStatus: { mode_a: { overall_status: 'simulated', mode: 'sample' } },
    });
    expect(viaResume.trialModeGreen.sample).toBe(viaPost.trialModeGreen.sample);
    // A skipped row under a FAILURE is still not a stage green (the failure decides).
    expect(sampleStagePass([fail('A'), skip('B')])).toBe(false);
  });

  it('the reducer SET_TRIAL trial half equals recordTrialRun for every case (delegation)', () => {
    const prev = greenState();
    const cases: Array<[TrialResult[], ('sample' | 'real' | undefined)]> = [
      [[pass()], 'real'], [[pass(), sim()], 'real'], [[fail()], 'real'],
      [[pass(), sim()], 'sample'], [[fail()], 'sample'],
      [[], 'real'], [[], 'sample'], [[pass()], undefined], [[], undefined],
    ];
    for (const [results, mode] of cases) {
      const viaReducer = draftReducer(prev, { type: 'SET_TRIAL', results, mode });
      const viaSlice = recordTrialRun(prev, results, mode);
      expect(viaReducer.trialResults).toBe(viaSlice.trialResults);
      expect(viaReducer.lastTrialMode).toBe(viaSlice.lastTrialMode);
      expect(viaReducer.trialModeGreen).toEqual(viaSlice.trialModeGreen);
      // and nothing outside the slice moved
      expect(viaReducer.sampleAvailable).toBe(prev.sampleAvailable);
      expect(viaReducer.publishGateEnforced).toBe(prev.publishGateEnforced);
      expect(viaReducer.phase).toBe(prev.phase);
      expect(viaReducer.agents).toBe(prev.agents);
    }
  });

  it('SET_SAMPLE_AVAILABLE / SET_PUBLISH_GATE_ENFORCED write one field each', () => {
    const prev = { ...initialDraftState };
    const a = draftReducer(prev, { type: 'SET_SAMPLE_AVAILABLE', available: true });
    expect(a.sampleAvailable).toBe(true);
    expect(slice(a)).toEqual({ ...slice(prev), sampleAvailable: true });
    const b = draftReducer(prev, { type: 'SET_PUBLISH_GATE_ENFORCED', enforced: true });
    expect(slice(b)).toEqual({ ...slice(prev), publishGateEnforced: true });
  });
});

describe('trial slice — downstream invalidation is unchanged', () => {
  it('PROPOSE resets the trial high-water marks and clears the rows', () => {
    const before = greenState();
    const s = draftReducer(before, { type: 'PROPOSE', agents: [agent('n1')], graph: { nodes: [{ id: 'n1', label: 'N1' }], edges: [] } });
    expect(s.trialResults).toEqual([]);
    expect(s.lastTrialMode).toBeNull();
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    // the reset is exactly resetTrialForNewProposal…
    const reset = resetTrialForNewProposal();
    expect({ trialResults: s.trialResults, lastTrialMode: s.lastTrialMode, trialModeGreen: s.trialModeGreen }).toEqual(reset);
    // …and it is a NEW object, never a mutation of the previous state's marks
    expect(s.trialModeGreen).not.toBe(before.trialModeGreen);
    expect(before.trialModeGreen).toEqual({ sample: true, real: true });
    // the backend-sourced flags are NOT part of the reset (they describe the session)
    expect(s.sampleAvailable).toBe(true);
    expect(s.publishGateEnforced).toBe(true);
  });

  it('PROPOSE also clears proposeStale and keeps the furthest phase (unchanged)', () => {
    const stale = draftReducer(greenState(), { type: 'SET_ANALYSIS', analysis: { confidence: 0.5, requirements: [], domain: 'finance', suggested_agents: [], clarification_needed: [], summary: '', data_sources: [], human_gates: [] } });
    expect(stale.proposeStale).toBe(true);
    const s = draftReducer(stale, { type: 'PROPOSE', agents: [agent('n1')], graph: { nodes: [], edges: [] } });
    expect(s.proposeStale).toBe(false);
    expect(s.furthestPhase).toBe('trial'); // high-water mark is never lowered
    // The user was at the leading edge (phase === furthestPhase), so advancePhase moves
    // the VIEW to the regenerated proposal — the new team is what needs reviewing.
    expect(s.phase).toBe('propose');
  });

  it('TEAM_BUILT applies the same trial reset as PROPOSE', () => {
    const s = draftReducer(greenState(), { type: 'TEAM_BUILT', agents: [agent('n1')] });
    expect({ trialResults: s.trialResults, lastTrialMode: s.lastTrialMode, trialModeGreen: s.trialModeGreen })
      .toEqual(resetTrialForNewProposal());
  });

  it('TEAM_BUILT with an empty roster leaves the trial state completely untouched', () => {
    const before = greenState();
    const s = draftReducer(before, { type: 'TEAM_BUILT', agents: [], navigation: 'explicit' });
    expect(s).toBe(before);
  });

  it('an analysis edit marks the proposal stale but does NOT invalidate the trial', () => {
    // CURRENT behaviour: only PROPOSE/TEAM_BUILT (a new team) void the greens; editing
    // the analysis leaves them until the proposal is actually regenerated.
    const before = greenState();
    for (const action of [
      { type: 'SET_ANALYSIS' as const, analysis: { confidence: 0.1, requirements: [], domain: 'finance', suggested_agents: [], clarification_needed: [], summary: 'x', data_sources: [], human_gates: [] } },
      { type: 'SET_DOMAIN_OVERRIDE' as const, domain: 'hr' },
      { type: 'ANALYZE' as const, sessionId: 's1', analysis: { confidence: 0.1, requirements: [], domain: 'hr', suggested_agents: [], clarification_needed: [], summary: '', data_sources: [], human_gates: [] } },
    ]) {
      const s = draftReducer(before, action);
      expect(s.proposeStale).toBe(true);
      expect(slice(s)).toEqual(slice(before));
    }
  });

  it('phase navigation never touches the trial slice', () => {
    const before = greenState();
    for (const phase of ['recruit', 'propose', 'orchestrate', 'trial', 'activate'] as const) {
      expect(slice(draftReducer(before, { type: 'SET_PHASE', phase }))).toEqual(slice(before));
    }
  });

  it('SESSION_GONE restores exactly the initial trial slice', () => {
    expect(slice(draftReducer(greenState(), { type: 'SESSION_GONE' }))).toEqual(initialTrialSlice);
  });

  it('resume (HYDRATE) re-derives the gate from the server verdict, discarding in-memory greens', () => {
    // The invalidation that matters on resume: whatever the tab believed is dropped and
    // recomputed from `trialStatus` — a green survives only if the server persisted it.
    const s = hydrated(greenState(), { trialResults: [pass('a1')], trialStatus: { mode_a: { overall_status: 'pass' } } });
    expect(s.trialModeGreen).toEqual({ sample: true, real: false });
    expect(evaluatePublishGate(s.trialModeGreen, s.sampleAvailable).canPublish).toBe(false);
  });

  it('a FRESH resume carries no sampleAvailable, so a persisted real green opens the FE gate', () => {
    // CURRENT behaviour, pinned as-is: GET team detail has no `sample_available` (only
    // POST /trial reports it), and HYDRATE keeps the prior flag — which on a fresh page
    // load is the initial `false`. So the two-stage "Mode A first" rule cannot be armed
    // until a trial is posted, and the FE gate opens on the persisted Mode B green alone.
    // The server stays authoritative (it would still refuse), so this is a lock-step gap,
    // not a fabricated green. Recorded as tech debt, not fixed here.
    const s = hydrated({ ...initialDraftState }, {
      trialStatus: { latest: { mode: 'real_end_to_end' }, mode_b: { overall_status: 'pass', real_pass: true } },
    });
    expect(s.sampleAvailable).toBe(false);
    expect(evaluatePublishGate(s.trialModeGreen, s.sampleAvailable)).toEqual({ canPublish: true, reason: 'ready' });
    // …and the moment the backend reports sample data, the gate closes again.
    const armed = draftReducer(draftReducer({ ...initialDraftState }, { type: 'HYDRATE', payload: { session_id: 's1', trialStatus: { mode_b: { real_pass: true } } } }), { type: 'SET_SAMPLE_AVAILABLE', available: true });
    expect(evaluatePublishGate(armed.trialModeGreen, armed.sampleAvailable)).toEqual({ canPublish: false, reason: 'sample_first' });
  });
});

describe('trial slice — DraftState stays the only durable writer', () => {
  it('the state shape is unchanged by the extraction (same keys, trial keys present once)', () => {
    const keys = Object.keys(initialDraftState);
    expect(keys).toEqual([
      'sessionId', 'phase', 'name', 'analysis', 'agents', 'graph', 'trialResults',
      'activationResult', 'ruleCoverage', 'proposeStale', 'furthestPhase', 'lastTrialMode',
      'trialModeGreen', 'sampleAvailable', 'publishGateEnforced', 'unresolved', 'resolutions',
    ]);
    // The slice owns EXACTLY these five fields and the state carries every one of them
    // FLAT. A sixth field added to TrialSlice without wiring it into initialDraftState
    // (or a rename on one side only) fails here. NOTE: asserting "each key appears once"
    // via keys.filter() cannot fail — a JS object cannot hold a duplicate key — so the
    // check that carries weight is slice-owns-exactly-these + state-contains-each.
    expect(Object.keys(initialTrialSlice)).toEqual([...TRIAL_KEYS]);
    for (const k of TRIAL_KEYS) expect(keys).toContain(k);
    // No nested trial bag was introduced (that would be a second store in disguise).
    expect('trial' in initialDraftState).toBe(false);
  });

  it('the initial trial defaults come from the slice', () => {
    expect(slice(initialDraftState)).toEqual(initialTrialSlice);
  });

  it('initialDraftState COPIES the slice defaults instead of aliasing them', () => {
    // The object-valued defaults must be distinct instances: `initialTrialSlice` is an
    // exported module constant and SESSION_GONE spreads initialDraftState shallowly, so
    // sharing the array/object would put a module-level mutable value into live state —
    // one accidental in-place write would then redefine "no trial has run" for every
    // reader (and for these tests, which pass initialTrialSlice in as `prev`).
    expect(initialDraftState.trialResults).not.toBe(initialTrialSlice.trialResults);
    expect(initialDraftState.trialModeGreen).not.toBe(initialTrialSlice.trialModeGreen);
    const reset = draftReducer(greenState(), { type: 'SESSION_GONE' });
    expect(reset.trialResults).not.toBe(initialTrialSlice.trialResults);
    expect(reset.trialModeGreen).not.toBe(initialTrialSlice.trialModeGreen);
    expect(slice(reset)).toEqual(initialTrialSlice); // values still identical
  });

  it('the transitions are pure: they never mutate the state handed to them', () => {
    const prev = Object.freeze({ ...slice(greenState()), trialModeGreen: Object.freeze({ sample: true, real: true }) }) as TrialSlice;
    const snapshot = JSON.stringify(prev);
    hydrateTrialSlice(prev, { trialResults: [], trialStatus: { mode_b: { real_pass: true } }, sampleAvailable: false });
    recordTrialRun(prev, [pass()], 'real');
    recordTrialRun(prev, [], 'sample');
    resetTrialForNewProposal();
    expect(JSON.stringify(prev)).toBe(snapshot);
  });

  it('the transitions are deterministic (same input → equal output)', () => {
    const prev = slice(greenState());
    expect(hydrateTrialSlice(prev, { trialStatus: {} })).toEqual(hydrateTrialSlice(prev, { trialStatus: {} }));
    expect(recordTrialRun(prev, [pass()], 'real')).toEqual(recordTrialRun(prev, [pass()], 'real'));
    expect(resetTrialForNewProposal()).toEqual(resetTrialForNewProposal());
  });

  it('resetTrialForNewProposal hands out fresh objects (no shared mutable defaults)', () => {
    const a = resetTrialForNewProposal();
    const b = resetTrialForNewProposal();
    expect(a.trialModeGreen).not.toBe(b.trialModeGreen);
    expect(a.trialResults).not.toBe(b.trialResults);
    expect(a.trialModeGreen).not.toBe(initialTrialSlice.trialModeGreen);
  });

  it('an unknown action leaves the trial slice alone', () => {
    const before = greenState();
    // @ts-expect-error — exercising the reducer's default branch on purpose
    expect(draftReducer(before, { type: 'NOT_AN_ACTION' })).toBe(before);
  });
});
