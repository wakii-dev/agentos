import { describe, it, expect } from 'vitest';
import {
  draftReducer, initialDraftState, mergeAgents, isTaught, resumePhase,
  fetchSource, effectiveFetchSource, needsTeaching, advancePhase,
  activateBlockedByUnresolved,
  type DraftState, type AgentData, type Phase,
} from '../pages-next/teamCreation/draftReducer';
import type { AgentSpec } from '../types/agent-spec';
import type { Unresolved } from '../lib/api';

const agent = (id: string, extra: Partial<AgentData> = {}): AgentData => ({
  id, name: id, archetype: 'fetch', mission: 'm', config_draft: {}, ...extra,
});

// A minimal spec carrying a single fetch op with the given source (omit → unset).
const specWithFetch = (source?: string, extra: Partial<AgentSpec> = {}): AgentSpec => ({
  agent_id: 'a', name: 'a', archetype: 'fetch', mission: 'm',
  inputs: [], outputs: [],
  operations: [{ id: 'op_fetch', kind: 'fetch', params: source ? { source } : {} }],
  acceptance_criteria: [], version: 1, ...extra,
});

const taughtAgent = (id: string, rid = 'rec_x') => agent(id, { config_draft: { recording_id: rid } });

describe('mergeAgents', () => {
  it('preserves a recording_id known locally when the incoming list lacks it', () => {
    const prev = [taughtAgent('a1', 'rec_1')];
    const next = [agent('a1')]; // backend snapshot without the binding
    expect(mergeAgents(prev, next)[0].config_draft.recording_id).toBe('rec_1');
  });
  it('prefers the incoming recording_id (re-record) over the stale local one', () => {
    const prev = [taughtAgent('a1', 'rec_old')];
    const next = [taughtAgent('a1', 'rec_new')];
    expect(mergeAgents(prev, next)[0].config_draft.recording_id).toBe('rec_new');
  });
  it('leaves an untaught agent untouched', () => {
    expect(mergeAgents([], [agent('a2')])[0].config_draft.recording_id).toBeUndefined();
  });
});

describe('isTaught', () => {
  it('is true iff a REAL (non-pending) recording_id present', () => {
    expect(isTaught(taughtAgent('a1'))).toBe(true);
    expect(isTaught(agent('a1'))).toBe(false);
    expect(isTaught(null)).toBe(false);
  });
  it('a rec_pending_* placeholder does NOT count as taught (so the gate still blocks)', () => {
    expect(isTaught(agent('a1', { config_draft: { recording_id: 'rec_pending_a1' } }))).toBe(false);
    // and needsTeaching for a recording-source agent with a pending id is therefore true
    expect(needsTeaching(agent('a1', {
      agent_spec: specWithFetch('recording'), config_draft: { recording_id: 'rec_pending_a1' },
    }))).toBe(true);
  });
});

describe('resumePhase', () => {
  it('uses the stored phase when it is ahead of the data', () => {
    expect(resumePhase('orchestrate', true, false)).toBe('orchestrate');
  });
  it('lifts a STALE recruit to propose when the draft has agents (F-30)', () => {
    expect(resumePhase('recruit', true, false)).toBe('propose');
  });
  it('lifts to activate when there is an activation', () => {
    expect(resumePhase('recruit', true, true)).toBe('activate');
  });
  it('stays at recruit with only analysis', () => {
    expect(resumePhase('recruit', false, false)).toBe('recruit');
  });
});

describe('draftReducer', () => {
  const taughtState = (): DraftState => ({ ...initialDraftState, sessionId: 's', agents: [taughtAgent('a1', 'rec_1')] });

  it('HYDRATE merges agents (keeps recording_id) and derives phase', () => {
    const s = draftReducer(taughtState(), {
      type: 'HYDRATE',
      payload: { session_id: 's', phase: 'recruit', agents: [agent('a1')] }, // stale snapshot, no rid
    });
    expect(s.agents[0].config_draft.recording_id).toBe('rec_1'); // preserved
    expect(s.phase).toBe('propose'); // lifted from stale recruit
  });

  it('RELOAD keeps a known recording_id when an unrelated edit triggers a refetch (F-31)', () => {
    const s = draftReducer(taughtState(), { type: 'RELOAD', agents: [agent('a1')] });
    expect(s.agents[0].config_draft.recording_id).toBe('rec_1');
  });

  it('GRAPH_UPDATE syncs agents (add/remove) and preserves recording_id', () => {
    const start: DraftState = { ...initialDraftState, agents: [taughtAgent('a1', 'rec_1'), agent('a2')] };
    const s = draftReducer(start, {
      type: 'GRAPH_UPDATE',
      graph: { nodes: [{ id: 'a1', label: 'A1' }, { id: 'a3', label: 'A3' }], edges: [] },
      nodes: [{ id: 'a1', config: { foo: 1 } }, { id: 'a3', name: 'New' }],
    });
    const ids = s.agents.map((a) => a.id);
    expect(ids).toContain('a1');
    expect(ids).toContain('a3'); // added from graph
    expect(ids).not.toContain('a2'); // removed (not in graph)
    const a1 = s.agents.find((a) => a.id === 'a1')!;
    expect(a1.config_draft.recording_id).toBe('rec_1'); // node config did NOT clobber the binding
    expect(a1.config_draft.foo).toBe(1);
  });

  it('GRAPH_UPDATE round-trips node position + type without dropping them (R-3 editor)', () => {
    const start: DraftState = { ...initialDraftState, agents: [agent('a1')] };
    const s = draftReducer(start, {
      type: 'GRAPH_UPDATE',
      graph: {
        nodes: [
          { id: 'a1', label: 'A1', type: 'fetch', position: { x: 42, y: 99 }, needs_spec: false },
          { id: 'a2', label: 'A2', type: 'transform', position: { x: 300, y: 120 }, needs_spec: true },
        ],
        edges: [{ source: 'a1', target: 'a2' }],
        parallel_groups: [],
      },
      nodes: [{ id: 'a1' }, { id: 'a2', name: 'A2', archetype: 'transform' }],
    });
    const n1 = s.graph.nodes.find((n) => n.id === 'a1')!;
    expect(n1.position).toEqual({ x: 42, y: 99 });
    expect(n1.type).toBe('fetch');
    const n2 = s.graph.nodes.find((n) => n.id === 'a2')!;
    expect(n2.position).toEqual({ x: 300, y: 120 });
    expect(n2.needs_spec).toBe(true);
    // syncAgentsFromGraph still adds the matching card for the new node.
    expect(s.agents.map((a) => a.id)).toContain('a2');
  });

  it('GRAPH_UPDATE preserves recording_id on a synced node that carries a position', () => {
    const start: DraftState = { ...initialDraftState, agents: [taughtAgent('a1', 'rec_1')] };
    const s = draftReducer(start, {
      type: 'GRAPH_UPDATE',
      graph: { nodes: [{ id: 'a1', label: 'A1', type: 'fetch', position: { x: 5, y: 5 } }], edges: [] },
      nodes: [{ id: 'a1', config: { foo: 2 } }],
    });
    const a1 = s.agents.find((a) => a.id === 'a1')!;
    expect(a1.config_draft.recording_id).toBe('rec_1');
    expect(a1.config_draft.foo).toBe(2);
    expect(s.graph.nodes[0].position).toEqual({ x: 5, y: 5 });
  });

  it('HYDRATE round-trips a graph carrying positions + type (resume path)', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: {
        session_id: 's1',
        agents: [agent('a1')],
        graph: { nodes: [{ id: 'a1', label: 'A1', type: 'fetch', position: { x: 7, y: 8 } }], edges: [] },
      },
    });
    expect(s.graph.nodes[0].position).toEqual({ x: 7, y: 8 });
    expect(s.graph.nodes[0].type).toBe('fetch');
  });

  it('STAMP_RECORDING sets the binding; a null rid is a no-op', () => {
    const s1 = draftReducer({ ...initialDraftState, agents: [agent('a1')] }, { type: 'STAMP_RECORDING', agentId: 'a1', recordingId: 'rec_z' });
    expect(s1.agents[0].config_draft.recording_id).toBe('rec_z');
    const s2 = draftReducer(s1, { type: 'STAMP_RECORDING', agentId: 'a1', recordingId: null });
    expect(s2).toBe(s1); // unchanged reference
  });

  it('PROPOSE sets agents+graph and advances to propose', () => {
    const s = draftReducer(initialDraftState, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [] } });
    expect(s.phase).toBe('propose');
    expect(s.agents).toHaveLength(1);
  });

  // Fix C: TEAM_BUILT — a chat/intake build observed out-of-band lands the agents AND
  // advances the flow (parallel to PROPOSE), so the user is never stranded on recruit.
  it('TEAM_BUILT sets agents+graph, advances to propose, clears stale + bumps furthest', () => {
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', proposeStale: true };
    const s = draftReducer(start, {
      type: 'TEAM_BUILT', agents: [agent('a1'), agent('a2')],
      graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [] },
    });
    expect(s.phase).toBe('propose');
    expect(s.furthestPhase).toBe('propose');
    expect(s.agents).toHaveLength(2);
    expect(s.proposeStale).toBe(false);
  });

  it('TEAM_BUILT without a full graph keeps the prior graph (draft_updated may omit it)', () => {
    const prevGraph = { nodes: [{ id: 'x', label: 'X' }], edges: [] };
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', graph: prevGraph };
    const s = draftReducer(start, { type: 'TEAM_BUILT', agents: [agent('a1')] });
    expect(s.graph).toBe(prevGraph);
    expect(s.phase).toBe('propose');
    expect(s.agents).toHaveLength(1);
  });

  it('TEAM_BUILT with an empty roster is a no-op (never advance to / clear into an empty propose)', () => {
    const keep = agent('keep');
    const start: DraftState = {
      ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'recruit', agents: [keep],
    };
    // Even an EXPLICIT navigation must not force-forward onto an empty build.
    const s = draftReducer(start, { type: 'TEAM_BUILT', agents: [], navigation: 'explicit' });
    expect(s).toBe(start);            // literal no-op (same state reference)
    expect(s.phase).toBe('recruit');  // not advanced
    expect(s.agents).toEqual([keep]); // existing roster preserved, not cleared
  });

  it('TEAM_BUILT resets trial high-water marks (the new team must be trialed fresh)', () => {
    const start: DraftState = {
      ...initialDraftState, sessionId: 's', phase: 'recruit',
      trialResults: [{ agent_name: 'old', status: 'pass', duration_ms: 1, output_summary: 'ok' }],
      lastTrialMode: 'real', trialModeGreen: { sample: true, real: true },
    };
    const s = draftReducer(start, { type: 'TEAM_BUILT', agents: [agent('a1')] });
    expect(s.trialResults).toHaveLength(0);
    expect(s.lastTrialMode).toBeNull();
    expect(s.trialModeGreen).toEqual({ sample: false, real: false });
  });

  it('SESSION_GONE resets to the initial state', () => {
    expect(draftReducer(taughtState(), { type: 'SESSION_GONE' })).toEqual(initialDraftState);
  });
});

// ── proposeStale idempotency flag (Task 2.2) ─────────────────────────────────
describe('draftReducer — proposeStale', () => {
  const analysis = { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [], summary: '', data_sources: [], human_gates: [] };

  it('initial state is not stale', () => {
    expect(initialDraftState.proposeStale).toBe(false);
  });

  it('ANALYZE marks the proposal stale (fresh analysis needs a (re)propose)', () => {
    const s = draftReducer(initialDraftState, { type: 'ANALYZE', sessionId: 's', analysis });
    expect(s.proposeStale).toBe(true);
  });

  it('PROPOSE clears stale (the LLM just regenerated for the current analysis)', () => {
    const stale = draftReducer(initialDraftState, { type: 'ANALYZE', sessionId: 's', analysis });
    const s = draftReducer(stale, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [] } });
    expect(s.proposeStale).toBe(false);
  });

  it('SET_ANALYSIS (chat refine) re-marks stale after a propose', () => {
    let s = draftReducer(initialDraftState, { type: 'ANALYZE', sessionId: 's', analysis });
    s = draftReducer(s, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [], edges: [] } });
    expect(s.proposeStale).toBe(false);
    s = draftReducer(s, { type: 'SET_ANALYSIS', analysis: { ...analysis, summary: 'changed' } });
    expect(s.proposeStale).toBe(true);
  });

  it('SET_DOMAIN_OVERRIDE marks stale (a domain change alters a propose input)', () => {
    let s = draftReducer(initialDraftState, { type: 'ANALYZE', sessionId: 's', analysis });
    s = draftReducer(s, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [], edges: [] } });
    s = draftReducer(s, { type: 'SET_DOMAIN_OVERRIDE', domain: 'hr' });
    expect(s.proposeStale).toBe(true);
    expect(s.analysis?.domain).toBe('hr');
  });

  it('SET_DOMAIN_OVERRIDE with no analysis is a no-op (stays not-stale)', () => {
    const s = draftReducer(initialDraftState, { type: 'SET_DOMAIN_OVERRIDE', domain: 'hr' });
    expect(s.proposeStale).toBe(false);
    expect(s).toBe(initialDraftState);
  });

  it('HYDRATE of a draft WITH a proposal is not stale (resume loads the cached team)', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: { session_id: 's', phase: 'propose', analysis, agents: [agent('a1')] },
    });
    expect(s.proposeStale).toBe(false);
  });

  it('HYDRATE of a draft with only an analysis (no agents) is stale (first propose must generate)', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: { session_id: 's', phase: 'recruit', analysis, agents: [] },
    });
    expect(s.proposeStale).toBe(true);
  });
});

describe('fetchSource', () => {
  it('reads the source of the first fetch op', () => {
    expect(fetchSource(agent('a', { agent_spec: specWithFetch('recording') }))).toBe('recording');
    expect(fetchSource(agent('a', { agent_spec: specWithFetch('upload') }))).toBe('upload');
    expect(fetchSource(agent('a', { agent_spec: specWithFetch('api') }))).toBe('api');
    expect(fetchSource(agent('a', { agent_spec: specWithFetch('live') }))).toBe('live');
  });
  it('defaults a fetch op with no explicit source to upload (BE canonical)', () => {
    expect(fetchSource(agent('a', { agent_spec: specWithFetch() }))).toBe('upload');
  });
  it('returns null when the agent has no fetch op (or no spec)', () => {
    expect(fetchSource(agent('a'))).toBeNull(); // no agent_spec
    const transformSpec = specWithFetch('upload', {
      operations: [{ id: 'op1', kind: 'transform' }],
    });
    expect(fetchSource(agent('a', { agent_spec: transformSpec }))).toBeNull();
  });
});

describe('effectiveFetchSource', () => {
  it('matches fetchSource when a fetch op exists', () => {
    expect(effectiveFetchSource(agent('a', { agent_spec: specWithFetch('upload') }))).toBe('upload');
  });
  it('defaults a spec-less fetch agent to upload (teaching is opt-in, never sticky)', () => {
    expect(effectiveFetchSource(agent('a'))).toBe('upload');
  });
  it('stays null for a non-fetch agent with no fetch op', () => {
    expect(effectiveFetchSource(agent('a', { archetype: 'report' }))).toBeNull();
  });
});

describe('needsTeaching', () => {
  it('true: recording-source fetch agent that is NOT taught', () => {
    expect(needsTeaching(agent('a', { agent_spec: specWithFetch('recording') }))).toBe(true);
  });
  it('false: spec-less fetch agent defaults to upload → does NOT need teaching (never sticky)', () => {
    expect(needsTeaching(agent('a'))).toBe(false);
  });
  it('false: recording-source fetch agent that IS taught', () => {
    expect(needsTeaching(agent('a', {
      agent_spec: specWithFetch('recording'), config_draft: { recording_id: 'rec_1' },
    }))).toBe(false);
  });
  it('false: upload/api/live fetch agents NEVER block', () => {
    expect(needsTeaching(agent('a', { agent_spec: specWithFetch('upload') }))).toBe(false);
    expect(needsTeaching(agent('a', { agent_spec: specWithFetch('api') }))).toBe(false);
    expect(needsTeaching(agent('a', { agent_spec: specWithFetch('live') }))).toBe(false);
  });
  it('false: a non-fetch agent never needs teaching', () => {
    expect(needsTeaching(agent('a', { archetype: 'transform' }))).toBe(false);
  });
});

// ── teams-unified-flow R-01: entryMode dropped entirely ──────────────────────
describe('draftReducer — entryMode is gone (teams-unified-flow R-01)', () => {
  it('the durable state has no entryMode field (fork removed)', () => {
    expect('entryMode' in initialDraftState).toBe(false);
  });
});

// ── teams-unified-flow R-03: advancePhase decouples AI-advance from "yank view" ──
describe('advancePhase', () => {
  const at = (phase: Phase, furthestPhase: Phase) => ({ phase, furthestPhase });
  it('MOVES the view to target when the user is at the leading edge', () => {
    expect(advancePhase(at('recruit', 'recruit'), 'propose')).toBe('propose');
  });
  it('KEEPS the user where they are when they are parked behind the edge', () => {
    // User is reviewing 'recruit' but the furthest reached is already 'propose' —
    // an async advance must not pull them forward.
    expect(advancePhase(at('recruit', 'propose'), 'orchestrate')).toBe('recruit');
  });
  it('KEEPS a user parked on a MIDDLE tab (behind the edge) where they are', () => {
    // Reviewing 'propose' while furthest is 'orchestrate' — a late advance unlocks
    // beyond them but must not yank their view.
    expect(advancePhase(at('propose', 'orchestrate'), 'trial')).toBe('propose');
  });
});

describe('draftReducer — R-03 auto-advance does not yank the view', () => {
  const analysis = { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [], summary: '', data_sources: [], human_gates: [] };

  it('PROPOSE at the leading edge advances the view AND bumps furthest', () => {
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'recruit', analysis };
    const s = draftReducer(start, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [] } });
    expect(s.phase).toBe('propose');         // moved (was at the edge)
    expect(s.furthestPhase).toBe('propose'); // unlocked
  });

  it('PROPOSE while the user is parked on an EARLIER tab unlocks WITHOUT yanking the view', () => {
    // furthest is already 'propose' (the user visited it then walked back to recruit).
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'propose', analysis };
    const s = draftReducer(start, { type: 'PROPOSE', agents: [agent('a1')], graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [] } });
    expect(s.phase).toBe('recruit');         // NOT pulled forward
    expect(s.furthestPhase).toBe('propose'); // tab stays unlocked
    expect(s.agents).toHaveLength(1);        // the proposal still landed in state
  });

  it('TEAM_BUILT at the leading edge advances the view AND bumps furthest', () => {
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'recruit' };
    const s = draftReducer(start, { type: 'TEAM_BUILT', agents: [agent('a1')] });
    expect(s.phase).toBe('propose');
    expect(s.furthestPhase).toBe('propose');
  });

  it('TEAM_BUILT while parked on an earlier tab unlocks WITHOUT yanking the view', () => {
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'orchestrate' };
    const s = draftReducer(start, { type: 'TEAM_BUILT', agents: [agent('a1')] });
    expect(s.phase).toBe('recruit');           // not pulled forward
    expect(s.furthestPhase).toBe('orchestrate'); // high-water mark preserved
  });

  it('TEAM_BUILT from an explicit user build advances even when parked behind the edge', () => {
    const start: DraftState = { ...initialDraftState, sessionId: 's', phase: 'recruit', furthestPhase: 'propose' };
    const s = draftReducer(start, {
      type: 'TEAM_BUILT', agents: [agent('a1')], navigation: 'explicit',
    });
    expect(s.phase).toBe('propose');
    expect(s.furthestPhase).toBe('propose');
    expect(s.agents).toHaveLength(1);
  });
});


// ── intake-resolvable-inputs (R-4/R-5): unresolved SoT + resolutions + activate gate ──
describe('intake-resolvable-inputs — unresolved SoT + resolutions', () => {
  const gap = (i: number, kind: 'source_choice' | 'op_param'): Unresolved => ({
    step_id: `T${i + 1}`,
    transform_index: i,
    kind,
    label: 'gap',
    field: kind === 'source_choice' ? 'from_ref' : 'union_columns',
    options: kind === 'source_choice' ? ['BI', 'CQT'] : [],
  });

  it('SET_UNRESOLVED replaces the gap list wholesale (shrinks toward [])', () => {
    const s0: DraftState = { ...initialDraftState, unresolved: [gap(0, 'source_choice'), gap(4, 'op_param')] };
    const s1 = draftReducer(s0, { type: 'SET_UNRESOLVED', unresolved: [gap(4, 'op_param')] });
    expect(s1.unresolved).toHaveLength(1);
    expect(s1.unresolved[0].transform_index).toBe(4);
    const s2 = draftReducer(s1, { type: 'SET_UNRESOLVED', unresolved: [] });
    expect(s2.unresolved).toEqual([]);
  });

  it('SET_RESOLUTION records the pick by transform_index (durable audit); does NOT touch unresolved', () => {
    const s0: DraftState = { ...initialDraftState, unresolved: [gap(0, 'source_choice')] };
    const s1 = draftReducer(s0, { type: 'SET_RESOLUTION', transformIndex: 0, resolution: { field: 'from_ref', from_ref: 'BI' } });
    expect(s1.resolutions[0]).toEqual({ field: 'from_ref', from_ref: 'BI' });
    // The SoT (unresolved) is untouched — the container shrinks it via SET_UNRESOLVED after rebuild.
    expect(s1.unresolved).toEqual(s0.unresolved);
  });

  it('activateBlockedByUnresolved is true iff the gap list is non-empty (R-5)', () => {
    expect(activateBlockedByUnresolved([])).toBe(false);
    expect(activateBlockedByUnresolved(undefined)).toBe(false);
    expect(activateBlockedByUnresolved([gap(0, 'source_choice')])).toBe(true);
  });

  it('HYDRATE restores persisted unresolved + resolutions on resume', () => {
    const s = draftReducer(initialDraftState, {
      type: 'HYDRATE',
      payload: {
        session_id: 'ts1',
        unresolved: [gap(0, 'source_choice')],
        resolutions: { 0: { field: 'from_ref', from_ref: 'BI' } },
      },
    });
    expect(s.unresolved).toHaveLength(1);
    expect(s.resolutions[0]).toEqual({ field: 'from_ref', from_ref: 'BI' });
  });

  it('a full resolve loop shrinks unresolved to [] → activate no longer blocked (R-5)', () => {
    let s: DraftState = { ...initialDraftState, unresolved: [gap(0, 'source_choice'), gap(4, 'op_param')] };
    expect(activateBlockedByUnresolved(s.unresolved)).toBe(true);

    // Resolve the source_choice → record pick, rebuild returns a smaller list.
    s = draftReducer(s, { type: 'SET_RESOLUTION', transformIndex: 0, resolution: { field: 'from_ref', from_ref: 'BI' } });
    s = draftReducer(s, { type: 'SET_UNRESOLVED', unresolved: [gap(4, 'op_param')] });
    expect(activateBlockedByUnresolved(s.unresolved)).toBe(true);

    // Resolve the union op_param → record pick, rebuild returns [].
    s = draftReducer(s, { type: 'SET_RESOLUTION', transformIndex: 4, resolution: { field: 'union_columns', union_columns: ['A', 'B'], as: 'X' } });
    s = draftReducer(s, { type: 'SET_UNRESOLVED', unresolved: [] });
    expect(activateBlockedByUnresolved(s.unresolved)).toBe(false);
    expect(Object.keys(s.resolutions)).toHaveLength(2);
  });
});

describe('Model A rule coverage projection', () => {
  it('hydrates and refreshes the deterministic backend coverage result', () => {
    const uncovered = {
      status: 'uncovered' as const,
      covered: [],
      uncovered: ['BR-01'],
      ambiguous: [],
    };
    const hydrated = draftReducer(initialDraftState, {
      type: 'HYDRATE', payload: { session_id: 'ts1', ruleCoverage: uncovered },
    });
    expect(hydrated.ruleCoverage).toEqual(uncovered);

    const covered = {
      status: 'covered' as const,
      covered: ['BR-01'],
      uncovered: [],
      ambiguous: [],
    };
    const refreshed = draftReducer(hydrated, { type: 'RELOAD', ruleCoverage: covered });
    expect(refreshed.ruleCoverage).toEqual(covered);
  });
});
