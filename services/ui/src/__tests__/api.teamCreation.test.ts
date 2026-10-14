// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { api, TeamInputType } from '@/lib/api';
import { stubJson, lastCall, lastPath, lastMethod, lastBody } from './helpers/apiFetchStub';

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

// ── Team Creation wizard endpoints (the bulk of the unwrap logic) ──────────────
describe('api: team creation wizard', () => {
  it('preserves attachment capability metadata from the report registry', async () => {
    const attachment = {
      id: 'attachment', label_vi: 'Tệp gốc', label_en: 'Source file',
      channels: ['download'], extensions: [], passthrough: true, extension_locked: true,
    };
    stubJson({ ok: true, data: { formats: [attachment] } });

    expect(await api.listReportFormats()).toEqual({ formats: [attachment] });
    expect(lastPath()).toBe('/v1/teams/report/formats');
    expect(lastMethod()).toBe('GET');
  });

  it('teamFromRequirement posts multipart + normalises analysis', async () => {
    stubJson({
      // Hybrid analyze (R-1) FAST path: a quick analyze settled within the server
      // budget → status="analyzed" WITH analysis inline (mapped like before).
      ok: true,
      data: {
        session_id: 's1',
        analyze_status: 'analyzed',
        analysis: {
          confidence: 0.8, grounded_confidence: 0.7, llm_self_confidence: 0.9,
          domain_detected: 'finance',
          business_rules: [{ condition: 'a', action: 'b' }],
          suggested_agents: ['x'], summary: 'sum',
        },
        intake_structured_enabled: true,
      },
    });
    const file = new File(['x'], 'r.txt');
    const r = await api.teamFromRequirement(file, 'desc', 'Team A', 's1');
    expect(lastPath()).toBe('/v1/teams/from-requirement');
    expect(lastCall().init.body).toBeInstanceOf(FormData);
    expect(r.session_id).toBe('s1');
    expect(r.analyzeStatus).toBe('analyzed');
    expect(r.intake_structured_enabled).toBe(true);
    expect(r.analysis?.confidence).toBe(0.8);
    expect(r.analysis?.grounded_confidence).toBe(0.7);
    expect(r.analysis?.domain).toBe('finance');
    expect(r.analysis?.requirements).toEqual(['a → b']);
    expect(r.analysis?.suggested_agents).toEqual(['x']);
  });

  it('teamFromRequirement SLOW path: status=analyzing, no analysis (FE waits for SSE)', async () => {
    stubJson({ ok: true, data: { session_id: 's2', analyze_status: 'analyzing', intake_structured_enabled: false } });
    const r = await api.teamFromRequirement(null, 'desc', 'Team B');
    expect(r.session_id).toBe('s2');
    expect(r.analyzeStatus).toBe('analyzing');
    expect(r.analysis).toBeNull();
    expect(r.intake_structured_enabled).toBe(false);
  });

  it('teamPropose builds nodes from agents + tags parallel groups', async () => {
    stubJson({
      ok: true,
      data: {
        agents: [
          { id: 'a1', name: 'An Một', archetype: 'fetch', mission: 'm', config_draft: {} },
          { id: 'a2', name: 'An Hai', archetype: 'report', mission: 'm', config_draft: {} },
        ],
        new_types_needed: [],
        orchestration: { edges: [{ source: 'a1', target: 'a2' }], parallel_groups: [['a1']] },
      },
    });
    const r = await api.teamPropose('s1');
    expect(lastPath()).toBe('/v1/teams/s1/propose');
    expect(r.orchestration.nodes).toEqual([
      { id: 'a1', label: 'An Một', parallel_group: 'parallel' },
      { id: 'a2', label: 'An Hai', parallel_group: undefined },
    ]);
    expect(r.orchestration.edges).toEqual([{ source: 'a1', target: 'a2' }]);
  });

  it('teamDirective / teamRefine / teamChatUndo unwrap .data (+ normalise analysis)', async () => {
    stubJson({ ok: true, data: { directive_id: 'd1', interpretation: 'i', operations: [], changes: [], preview_graph: { nodes: [], edges: [] }, validation_errors: [], suggestions: [], clarification_needed: null } });
    expect((await api.teamDirective('s1', { directive: 'go' })).directive_id).toBe('d1');
    expect(lastBody()).toEqual({ directive: 'go' });
    stubJson({ ok: true, data: { analysis: { confidence: 0.5 }, reply: 'ok' } });
    const ref = await api.teamRefine('s1', 'msg');
    expect(ref.reply).toBe('ok'); expect(ref.analysis.confidence).toBe(0.5);
    stubJson({ ok: true, analysis: { confidence: 0.3 } });
    expect((await api.teamChatUndo('s1', 't1')).analysis.confidence).toBe(0.3);
    expect(lastBody()).toEqual({ turn_id: 't1' });
  });

  it('teamDirectiveApprove / Undo map to {status, graph}', async () => {
    stubJson({ ok: true, data: { applied: true, current_graph: { nodes: [], edges: [] } } });
    expect(await api.teamDirectiveApprove('s1', 'd1')).toEqual({ status: 'applied', graph: { nodes: [], edges: [] } });
    stubJson({ ok: true, data: { reverted: true, current_graph: { nodes: [], edges: [] } } });
    expect(await api.teamDirectiveUndo('s1', 'd1')).toEqual({ status: 'reverted', graph: { nodes: [], edges: [] } });
  });

  it('teamGraphOperations / teamSpecEdit / teamSpecEditApprove unwrap .data', async () => {
    stubJson({ ok: true, data: { applied: [], current_graph: { nodes: [], edges: [] } } });
    const g = await api.teamGraphOperations('s1', [{ type: 'add_edge', source: 'a', target: 'b' }]);
    expect(lastPath()).toBe('/v1/teams/s1/graph/operations');
    expect(lastBody()).toEqual({ operations: [{ type: 'add_edge', source: 'a', target: 'b' }] });
    expect(g.current_graph).toEqual({ nodes: [], edges: [] });
    stubJson({ ok: true, data: { ok: true } });
    await api.teamSpecEdit('s1', 'a1', 'change it');
    expect(lastBody()).toEqual({ directive: 'change it', scope: 'spec', agent_id: 'a1' });
    stubJson({ ok: true, data: { applied: true } });
    await api.teamSpecEditApprove('s1', 'd1');
    expect(lastBody()).toEqual({ directive_id: 'd1' });
  });

  it('teamTrial defaults mode to sample (sample_data_mode dropped — TD-0102)', async () => {
    stubJson({ ok: true, data: { results: [], overall_status: 'pass' } });
    await api.teamTrial('s1');
    expect(lastBody()).toEqual({ mode: 'sample' });
    stubJson({ ok: true, data: { results: [] } });
    await api.teamTrial('s1', 'real');
    expect((lastBody() as { mode: string }).mode).toBe('real');
  });

  it('teamValidate / teamActivate / teamUpdateWorkflowSchedule', async () => {
    stubJson({ ok: true, data: { ok: true, issues: [], blocking: [], counts: { total: 0, blocking: 0, by_code: {} } } });
    expect((await api.teamValidate('s1')).ok).toBe(true);
    expect(lastPath()).toBe('/v1/teams/s1/validate');
    stubJson({ ok: true, data: { workflow_id: 'wf1', status: 'activated' } });
    expect((await api.teamActivate('s1', { schedule_mode: 'manual' })).workflow_id).toBe('wf1');
    stubJson({ schedule_mode: 'auto', cron: '0 0 * * *' });
    await api.teamUpdateWorkflowSchedule('wf 1', { schedule_mode: 'auto', schedule: 'daily' });
    expect(lastPath()).toBe('/workflows/wf%201/schedule'); expect(lastMethod()).toBe('PUT');
  });

  it('teamList unwraps the paged {data,page,...} envelope to a Paginated', async () => {
    stubJson({ ok: true, data: [{ session_id: 's1', name: 'A', phase: 'recruit', status: 'draft', agent_count: 1, updated_at: null }], page: 1, page_size: 20, total: 1 });
    const r = await api.teamList({ page: 1 });
    expect(r.items).toHaveLength(1);
    expect(r.total).toBe(1);
    expect(lastPath()).toBe('/v1/teams?page=1');
  });

  it('teamGet normalises graph nodes/edges + activation + chat history', async () => {
    stubJson({
      ok: true,
      data: {
        session_id: 's1', name: 'T', phase: 'orchestrate', status: 'draft',
        analysis: { confidence: 0.6 },
        team_proposal: { agents: [{ id: 'a1', name: 'An', archetype: 'fetch', mission: 'm', config_draft: {} }] },
        current_graph: {
          nodes: [{ id: 'n1', data: { label: 'L1', stepType: 'fetch', needs_spec: true }, position: { x: 1, y: 2 }, parallel_group: 'p' }],
          edges: [{ source: 'n1', target: 'n2' }],
          parallel_groups: [['n1']],
        },
        activation: { workflow_id: 'wf1', next_run: 't', schedule_mode: 'manual' },
        trial_results: [{ agent_name: 'An', status: 'pass', duration_ms: 5, output_summary: 'ok' }],
        trial_status: { latest: { overall_status: 'pass' } },
        publish_gate_enabled: true,
        intake_structured_enabled: true,
        form_draft: { schedule: 'daily' },
        chat_history: [
          { role: 'user', content: 'hi', ts: 't', phase: 'p', turn_id: 't1' },
          { role: 'tool', content: 'internal', ts: 't', phase: 'p', turn_id: 't2' },
          { role: 'assistant', content: 'hello', ts: 't', phase: 'p', turn_id: 't3' },
        ],
      },
    });
    const r = await api.teamGet('s1');
    expect(r.graph.nodes[0]).toEqual({ id: 'n1', label: 'L1', type: 'fetch', position: { x: 1, y: 2 }, needs_spec: true, parallel_group: 'p' });
    expect(r.graph.edges).toEqual([{ source: 'n1', target: 'n2' }]);
    expect(r.activation).toEqual({ workflow_id: 'wf1', next_run: 't', schedule_mode: 'manual' });
    expect(r.publishGateEnabled).toBe(true);
    expect(r.intakeStructuredEnabled).toBe(true);
    // Tool turns dropped; user+assistant kept in order.
    expect(r.chatHistory).toEqual([
      { role: 'user', text: 'hi', turnId: 't1' },
      { role: 'assistant', text: 'hello', turnId: 't3' },
    ]);
  });

  it('teamGet handles null analysis + null current_graph + no activation', async () => {
    stubJson({
      ok: true,
      data: { session_id: 's1', name: null, phase: 'recruit', status: 'draft', analysis: null, team_proposal: null, current_graph: null, activation: null },
    });
    const r = await api.teamGet('s1');
    expect(r.analysis).toBeNull();
    expect(r.agents).toEqual([]);
    expect(r.graph).toEqual({ nodes: [], edges: [], parallel_groups: [] });
    expect(r.activation).toBeNull();
    expect(r.chatHistory).toEqual([]);
  });

  it('getAgentSpec / updateAgentSpec / setFetchSource / setFetchSecret', async () => {
    stubJson({ ok: true, data: { spec: { id: 'sp' }, version: 1 } });
    expect(await api.getAgentSpec('s1', 'a 1')).toEqual({ id: 'sp' });
    expect(lastPath()).toBe('/v1/teams/s1/agents/a%201/spec');
    stubJson({ ok: true, data: { spec: { id: 'sp' }, version: 2 } });
    expect((await api.updateAgentSpec('s1', 'a1', { id: 'sp' } as never)).version).toBe(2);
    expect(lastMethod()).toBe('PATCH');
    stubJson({ ok: true, data: { spec: { id: 'sp' }, version: 3 } });
    await api.setFetchSource('s1', 'a1', 'op1', 'live');
    expect(lastPath()).toBe('/v1/teams/s1/agents/a1/operations/op1/fetch-source');
    expect(lastBody()).toEqual({ source: 'live' });
    stubJson({ ok: true, data: { spec: { id: 'sp' }, version: 4 } });
    await api.setFetchSource('s1', 'a1', 'op1', 'api', { url: 'x' });
    expect(lastBody()).toEqual({ source: 'api', config: { url: 'x' } });
    stubJson({ ok: true, data: { secret_ref: 'ref1' } });
    expect((await api.setFetchSecret('s1', 'a1', 'op1', 'bearer', 'shhh')).secret_ref).toBe('ref1');
  });

  it('teamUpdateMeta / teamTelemetry / teamDelete', async () => {
    stubJson({ ok: true, data: { name: 'X' } });
    await api.teamUpdateMeta('s1', { name: 'X' });
    expect(lastMethod()).toBe('PATCH');
    stubJson({ ok: true });
    const t = await api.teamTelemetry('s1', { input_type: TeamInputType.Both, phase: 'recruit', event: 'enter' });
    expect(t.ok).toBe(true);
    expect(lastPath()).toBe('/v1/teams/s1/telemetry');
    stubJson({ ok: true, data: { session_id: 's1', action: 'deleted', workflow_id: null } });
    expect((await api.teamDelete('s1')).action).toBe('deleted');
    expect(lastMethod()).toBe('DELETE');
  });
});

// ── structured intake (Cổng vào) ───────────────────────────────────────────────
describe('api: structured intake', () => {
  it('postIntake / postIntakeConfirm send the expected bodies', async () => {
    stubJson({ ok: true, data: { intake: {}, mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } }, readiness: { ok: true, issues: [] } } });
    await api.postIntake('s1');
    expect(lastPath()).toBe('/v1/teams/s1/intake');
    expect(lastBody()).toEqual({ doc: '', locale: 'vi' });
    stubJson({ ok: true, data: { intake: {}, mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } }, readiness: { ok: true, issues: [] } } });
    await api.postIntake('s1', { doc: 'hello', locale: 'en' });
    expect(lastBody()).toEqual({ doc: 'hello', locale: 'en' });
    stubJson({ ok: true, data: { built: true, definition: {}, readiness: { ok: true, issues: [] } } });
    expect((await api.postIntakeConfirm('s1', { name: 'T' })).built).toBe(true);
    expect(lastPath()).toBe('/v1/teams/s1/intake/confirm');
  });

  it('getIntake unwraps .data and defaults to {intake:null} when absent', async () => {
    stubJson({ ok: true, data: { intake: { a: 1 } } });
    expect((await api.getIntake('s1')).intake).toEqual({ a: 1 });
    expect(lastMethod()).toBe('GET');
    stubJson({ ok: true });
    expect(await api.getIntake('s1')).toEqual({ intake: null });
  });

  it('intakeSampleColumns / intakeInferJoin / intakeDryRun post multipart + default on absent data', async () => {
    const csv = new File(['a,b\n1,2'], 'a.csv', { type: 'text/csv' });
    stubJson({ ok: true, data: { columns: ['a', 'b'], filename: 'a.csv' } });
    expect((await api.intakeSampleColumns('s1', csv, 'left')).columns).toEqual(['a', 'b']);
    expect(lastPath()).toBe('/v1/teams/s1/intake/sample-columns');
    expect(lastCall().init.body).toBeInstanceOf(FormData);
    stubJson({ ok: true });
    expect(await api.intakeSampleColumns('s1', csv)).toEqual({ columns: [] });

    stubJson({ ok: true, data: { candidates: [{ left_col: 'a', right_col: 'b', normalize: 'none', overlap: 1, score: 1 }], pre_join_aggregate: null } });
    expect((await api.intakeInferJoin('s1', csv, csv)).candidates).toHaveLength(1);
    stubJson({ ok: true });
    expect(await api.intakeInferJoin('s1', csv, csv)).toEqual({ candidates: [], pre_join_aggregate: null });

    stubJson({ ok: true, data: { ok: true, overall_status: 'pass', per_agent: [], preview: { per_op: [], final: null, truncated: false } } });
    const dr = await api.intakeDryRun('s1', [csv], { expected: csv, goldenKeys: 'a', goldenTolerance: '0.01' });
    expect(dr.ok).toBe(true);
    expect(lastPath()).toBe('/v1/teams/s1/intake/dry-run');
    expect(lastCall().init.body).toBeInstanceOf(FormData);
    stubJson({ ok: true });
    expect(await api.intakeDryRun('s1', [csv])).toEqual({ ok: false, issues: [] });
  });

  it('uses source names for join inference and omits source files in persisted dry-run', async () => {
    stubJson({ ok: true, data: { candidates: [], pre_join_aggregate: null } });
    await api.intakeInferJoin('s1', 'Bank', 'Ledger');
    const joinBody = lastCall().init.body as FormData;
    expect(joinBody.get('left_source')).toBe('Bank');
    expect(joinBody.get('right_source')).toBe('Ledger');
    expect(joinBody.get('left')).toBeNull();

    stubJson({ ok: true, data: { ok: true } });
    await api.intakeDryRun('s1', { goldenKeys: 'id' });
    const runBody = lastCall().init.body as FormData;
    expect(runBody.getAll('files')).toEqual([]);
    expect(runBody.get('golden_keys')).toBe('id');
  });
});
