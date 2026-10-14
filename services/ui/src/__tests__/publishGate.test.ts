// R-11 / R-13 — the publish gate is HONEST: only a real, zero-simulated Mode B run
// opens it; Mode A tolerates its by-design simulations (fetch-free) but never opens
// the gate by itself; resume hydrates the gate from the backend's persisted verdict
// (never inferred from row tags, which can't tell Mode A from Mode B).
import { describe, it, expect } from 'vitest';
import {
  evaluatePublishGate, allRealPass, sampleStagePass, draftReducer, initialDraftState,
} from '@/pages-next/teamCreation/draftReducer';
import type { TrialResult } from '@/pages-next/teamCreation/draftReducer';

const pass = (): TrialResult => ({ agent_name: 'A', status: 'pass', duration_ms: 1, output_summary: 'ok', mode: 'executed' });
const sim = (): TrialResult => ({ agent_name: 'A', status: 'simulated', duration_ms: 1, output_summary: 'm', mode: 'simulated' });
const fail = (): TrialResult => ({ agent_name: 'A', status: 'fail', duration_ms: 1, output_summary: 'x', mode: 'executed' });

describe('R-13 publish gate helpers', () => {
  it('allRealPass: empty = false, simulated = false, all real pass = true', () => {
    expect(allRealPass([])).toBe(false);
    expect(allRealPass([sim()])).toBe(false);
    expect(allRealPass([pass()])).toBe(true);
    expect(allRealPass([pass(), sim()])).toBe(false);
    expect(allRealPass([pass(), fail()])).toBe(false);
  });

  it('sampleStagePass: tolerates by-design simulated rows, never failures', () => {
    expect(sampleStagePass([])).toBe(false);
    expect(sampleStagePass([pass()])).toBe(true);
    // A recording-fetch agent is ALWAYS simulated in Mode A — that must not brick
    // the sample stage (the trap fixed in review: zero-simulated here would make
    // publish permanently impossible for recording-backed teams).
    expect(sampleStagePass([pass(), sim()])).toBe(true);
    expect(sampleStagePass([sim()])).toBe(true);
    expect(sampleStagePass([pass(), fail()])).toBe(false);
  });

  it('gate: requires the real (Mode B) green; sample green alone never opens it', () => {
    expect(evaluatePublishGate({ sample: false, real: false }, false))
      .toEqual({ canPublish: false, reason: 'no_real_run' });
    expect(evaluatePublishGate({ sample: true, real: false }, false))
      .toEqual({ canPublish: false, reason: 'no_real_run' });
    expect(evaluatePublishGate({ sample: false, real: true }, false))
      .toEqual({ canPublish: true, reason: 'ready' });
  });

  it('gate: sample data exists → Mode A stage-pass required FIRST (two-stage)', () => {
    expect(evaluatePublishGate({ sample: false, real: true }, true))
      .toEqual({ canPublish: false, reason: 'sample_first' });
    expect(evaluatePublishGate({ sample: true, real: true }, true))
      .toEqual({ canPublish: true, reason: 'ready' });
    expect(evaluatePublishGate({ sample: true, real: false }, true))
      .toEqual({ canPublish: false, reason: 'no_real_run' });
  });
});

describe('R-13 reducer integration', () => {
  it('SET_TRIAL: real run sets real green only on a zero-simulated all-pass', () => {
    let s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass()], mode: 'real' });
    expect(s.lastTrialMode).toBe('real');
    expect(s.trialModeGreen).toEqual({ sample: false, real: true });
    // a simulated row in a REAL run never flips the real green (no false green)
    s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass(), sim()], mode: 'real' });
    expect(s.trialModeGreen.real).toBe(false);
    // a fail run revokes a previously-earned real green
    s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass()], mode: 'real' });
    s = draftReducer(s, { type: 'SET_TRIAL', results: [fail()], mode: 'real' });
    expect(s.trialModeGreen.real).toBe(false);
  });

  it('SET_TRIAL: sample run goes green with by-design simulated rows; greens are per-mode', () => {
    let s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass(), sim()], mode: 'sample' });
    expect(s.trialModeGreen).toEqual({ sample: true, real: false });
    // a subsequent real run preserves the sample green (high-water, symmetric)
    s = draftReducer(s, { type: 'SET_TRIAL', results: [pass()], mode: 'real' });
    expect(s.trialModeGreen).toEqual({ sample: true, real: true });
    // re-running Mode A after a Mode B green must NOT close the gate
    s = draftReducer(s, { type: 'SET_TRIAL', results: [pass(), sim()], mode: 'sample' });
    expect(s.trialModeGreen.real).toBe(true);
    expect(evaluatePublishGate(s.trialModeGreen, false).canPublish).toBe(true);
  });

  it('PROPOSE resets the gate — greens belonged to the previous team', () => {
    let s = draftReducer(initialDraftState, { type: 'SET_TRIAL', results: [pass()], mode: 'real' });
    s = draftReducer(s, { type: 'PROPOSE', agents: [], graph: { nodes: [], edges: [] } });
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    expect(s.lastTrialMode).toBe(null);
  });

  it('HYDRATE: gate restores from the backend trial_status verdict only', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: {
        session_id: 's1',
        trialResults: [pass()],
        trialStatus: {
          latest: { mode: 'real_end_to_end', real_pass: true },
          mode_a: { overall_status: 'simulated', mode: 'sample', real_pass: false, any_simulated: true },
          mode_b: { overall_status: 'pass', mode: 'real_end_to_end', real_pass: true, any_simulated: false },
        },
      },
    });
    expect(s.lastTrialMode).toBe('real');
    // mode_a 'simulated' (clean, by-design) counts as the sample stage pass;
    // mode_b real_pass opens the real green.
    expect(s.trialModeGreen).toEqual({ sample: true, real: true });
  });

  it('HYDRATE: legacy session without trial_status hydrates the gate CLOSED (no false green on resume)', () => {
    // All-pass 'executed' rows could have come from a Mode A run — row tags cannot
    // tell the modes apart, so resume must NOT fabricate a real green from them.
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: { session_id: 's1', trialResults: [pass(), pass()] },
    });
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
    expect(s.lastTrialMode).toBe(null);
    expect(evaluatePublishGate(s.trialModeGreen, false).canPublish).toBe(false);
  });

  it('HYDRATE: a simulated Mode B verdict never opens the gate', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: {
        session_id: 's1',
        trialStatus: { latest: { mode: 'real_end_to_end' }, mode_b: { overall_status: 'simulated', real_pass: false, any_simulated: true } },
      },
    });
    expect(s.trialModeGreen.real).toBe(false);
    expect(evaluatePublishGate(s.trialModeGreen, false).canPublish).toBe(false);
  });

  it('publishGateEnforced: defaults OFF (backend opt-in back-compat) and arms from backend signals', () => {
    // Default OFF — the FE must not block harder than the backend (one-click flows).
    expect(initialDraftState.publishGateEnforced).toBe(false);
    // GET detail hydration arms it.
    const h = draftReducer(initialDraftState, {
      type: 'HYDRATE', payload: { session_id: 's1', publishGateEnabled: true },
    });
    expect(h.publishGateEnforced).toBe(true);
    // POST /trial response arms it mid-flow.
    const t = draftReducer(initialDraftState, { type: 'SET_PUBLISH_GATE_ENFORCED', enforced: true });
    expect(t.publishGateEnforced).toBe(true);
    // HYDRATE without the field keeps prior state (no accidental disarm).
    const kept = draftReducer(t, { type: 'HYDRATE', payload: { session_id: 's1' } });
    expect(kept.publishGateEnforced).toBe(true);
  });
});
