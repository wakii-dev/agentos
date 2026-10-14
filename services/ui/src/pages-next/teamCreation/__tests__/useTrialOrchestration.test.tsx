/**
 * Trial orchestration characterization (MR !394 Package 3A.3).
 *
 * Pins the CURRENT observable behaviour of the trial slice extracted out of
 * TeamCreation.tsx: what POST /trial is called with, which DraftState actions the
 * run dispatches (and in which order), how a not-ready refusal is surfaced, how the
 * live SSE rows and the publish gate derive, the re-run confirm gate and the mode
 * auto-pick one-shot.
 *
 * This is a snapshot of behaviour as it exists BEFORE Stage 18 (trial generation /
 * latest-start-wins). Nothing here asserts a new rule; a Stage-18 change is expected
 * to turn the marked assertions red — that is the signal the semantics moved.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import enMessages from '@/i18n/en.json';
import viMessages from '@/i18n/vi.json';
import { ApiError } from '@/lib/api-errors';
import type { AgentData, DraftAction, GraphData, TrialResult } from '../draftReducer';
import { useTrialOrchestration, type TrialOrchestrationHost } from '../useTrialOrchestration';

const teamTrialSpy = vi.fn();
vi.mock('@/lib/api', () => ({ api: { teamTrial: (...a: unknown[]) => teamTrialSpy(...a) } }));

const toastErrorSpy = vi.fn();
vi.mock('sonner', () => ({ toast: { error: (...a: unknown[]) => toastErrorSpy(...a) } }));

function intlWrapper(locale: 'en' | 'vi') {
  const messages = locale === 'en' ? enMessages : viMessages;
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <IntlProvider locale={locale} messages={messages as Record<string, string>}>{children}</IntlProvider>
      </QueryClientProvider>
    );
  };
}

const AGENTS: AgentData[] = [
  { id: 'a1', name: 'An Khoa', archetype: 'transform', mission: 'm', config_draft: {} },
  { id: 'a2', name: 'An Linh', archetype: 'transform', mission: 'm', config_draft: {} },
];
const GRAPH: GraphData = { nodes: [{ id: 'a1', label: 'An Khoa' }, { id: 'a2', label: 'An Linh' }], edges: [], parallel_groups: [] };
const ROW: TrialResult = { agent_name: 'An Khoa', status: 'pass', duration_ms: 10, output_summary: 'ok', mode: 'executed' };

function setup(over: Partial<TrialOrchestrationHost> = {}, locale: 'en' | 'vi' = 'en') {
  const dispatch = vi.fn<(a: DraftAction) => void>();
  const setPhaseError = vi.fn();
  const host: TrialOrchestrationHost = {
    sessionId: 'sess-1',
    agents: AGENTS,
    graph: GRAPH,
    trialResults: [],
    lastTrialMode: null,
    trialModeGreen: { sample: false, real: false },
    sampleAvailable: false,
    publishGateEnforced: false,
    dispatch,
    setPhaseError,
    ...over,
  };
  const view = renderHook((props: TrialOrchestrationHost) => useTrialOrchestration(props), {
    wrapper: intlWrapper(locale),
    initialProps: host,
  });
  return { ...view, dispatch, setPhaseError, host };
}

beforeEach(() => {
  teamTrialSpy.mockReset();
  toastErrorSpy.mockReset();
});

describe('runTrial — POST /trial wiring', () => {
  it('sends the selected mode to the typed api and records it with the results', async () => {
    teamTrialSpy.mockResolvedValue({ results: [ROW] });
    const { result, dispatch, setPhaseError } = setup();

    await act(async () => { await result.current.runTrial('real'); });

    expect(teamTrialSpy).toHaveBeenCalledWith('sess-1', 'real');
    expect(dispatch).toHaveBeenCalledWith({ type: 'SET_TRIAL', results: [ROW], mode: 'real' });
    // loading is raised before the request and lowered in the finally block.
    expect(result.current.trialPending).toBe(false);
    expect(setPhaseError).toHaveBeenCalledWith(null);
  });

  it('carries the backend sample/gate signals into DraftState only when they are booleans', async () => {
    teamTrialSpy.mockResolvedValue({ results: [ROW], sample_available: true, publish_gate_enabled: false });
    const { result, dispatch } = setup();
    await act(async () => { await result.current.runTrial('sample'); });
    expect(dispatch.mock.calls.map(([a]) => a.type)).toEqual([
      'SET_SAMPLE_AVAILABLE', 'SET_PUBLISH_GATE_ENFORCED', 'SET_TRIAL',
    ]);

    teamTrialSpy.mockResolvedValue({ results: [ROW] });
    const second = setup();
    await act(async () => { await second.result.current.runTrial('sample'); });
    expect(second.dispatch.mock.calls.map(([a]) => a.type)).toEqual(['SET_TRIAL']);
  });

  it('shows the live table the instant the run starts and clears it again when it settles', async () => {
    let resolve!: (v: unknown) => void;
    teamTrialSpy.mockImplementation(() => new Promise((r) => { resolve = r; }));
    const { result } = setup();

    act(() => { void result.current.runTrial('real'); });
    await waitFor(() => expect(result.current.trialPending).toBe(true));
    // A progress event arriving mid-flight produces a live row.
    act(() => { result.current.setTrialProgress({ a1: 'running' }); });
    expect(result.current.showLiveTrial).toBe(true);
    expect(result.current.liveTrialRows).toEqual([{ id: 'a1', name: 'An Khoa', status: 'running' }]);

    await waitFor(() => expect(teamTrialSpy).toHaveBeenCalledTimes(1));
    await act(async () => { resolve({ results: [ROW] }); });
    // phase_complete also clears it; the finally block clears it even with no stream.
    expect(result.current.showLiveTrial).toBe(false);
    expect(result.current.trialPending).toBe(false);
  });

  it('rejects a duplicate trigger while the mutation is already in flight', async () => {
    let resolve!: (v: unknown) => void;
    teamTrialSpy.mockImplementation(() => new Promise((r) => { resolve = r; }));
    const { result } = setup();

    act(() => {
      void result.current.runTrial('real');
      void result.current.runTrial('real');
    });
    await waitFor(() => expect(teamTrialSpy).toHaveBeenCalledTimes(1));
    await act(async () => { resolve({ results: [ROW] }); });
    expect(result.current.trialPending).toBe(false);
  });

  it('empties the previous run rows the instant a re-run starts, before its first event', async () => {
    let resolve!: (v: unknown) => void;
    teamTrialSpy.mockImplementation(() => new Promise((r) => { resolve = r; }));
    const { result } = setup({ trialResults: [ROW] });

    // A finished run left live rows behind.
    act(() => { result.current.setTrialProgress({ a1: 'pass', a2: 'fail' }); });
    expect(result.current.liveTrialRows).toHaveLength(2);

    // Clicking run clears them synchronously — the table is empty before the new run's
    // first SSE event arrives, so a stale verdict can never sit in the live table.
    act(() => { void result.current.runTrial('real'); });
    expect(result.current.liveTrialRows).toEqual([]);
    expect(result.current.showLiveTrial).toBe(false);

    // The new run's own event repopulates it.
    act(() => { result.current.setTrialProgress({ a2: 'running' }); });
    expect(result.current.liveTrialRows).toEqual([{ id: 'a2', name: 'An Linh', status: 'running' }]);
    expect(result.current.showLiveTrial).toBe(true);

    await waitFor(() => expect(teamTrialSpy).toHaveBeenCalledTimes(1));
    await act(async () => { resolve({ results: [ROW] }); });
  });

  it('is a no-op without a session', async () => {
    const { result } = setup({ sessionId: null });
    await act(async () => { await result.current.runTrial('real'); });
    expect(teamTrialSpy).not.toHaveBeenCalled();
    expect(result.current.trialPending).toBe(false);
  });

  it('surfaces a thrown error as the phase error plus a toast and still clears loading', async () => {
    const boom = new ApiError(500, 'nope', '{}');
    teamTrialSpy.mockRejectedValue(boom);
    const { result, dispatch, setPhaseError } = setup();

    await act(async () => { await result.current.runTrial('real'); });

    expect(setPhaseError).toHaveBeenLastCalledWith(boom);
    expect(teamTrialSpy).toHaveBeenCalledTimes(1);
    expect(toastErrorSpy).toHaveBeenCalled();
    expect(result.current.trialPending).toBe(false);
    expect(dispatch).not.toHaveBeenCalled();
  });
});

describe('runTrial — not-ready refusal (R-4)', () => {
  const NOT_READY = {
    not_ready: true,
    results: [ROW],
    blocking: [{ code: 'X' }],
    unresolved: [{}, {}],
    canonical_issues: [
      { code: 'MISSING_OP_PARAM', detail: 'step:a2:op:op7: chưa chọn nguồn', pointer: 'step:a2:op:op7' },
    ],
  };

  it('records an EMPTY settled run (revoking that mode) and never a green', async () => {
    teamTrialSpy.mockResolvedValue(NOT_READY);
    const { result, dispatch } = setup();
    await act(async () => { await result.current.runTrial('real'); });
    expect(dispatch).toHaveBeenCalledTimes(1);
    expect(dispatch).toHaveBeenCalledWith({ type: 'SET_TRIAL', results: [], mode: 'real' });
  });

  it('also triggers on overall_status = not_ready', async () => {
    teamTrialSpy.mockResolvedValue({ overall_status: 'not_ready', results: [ROW] });
    const { result, dispatch } = setup();
    await act(async () => { await result.current.runTrial('sample'); });
    expect(dispatch).toHaveBeenCalledWith({ type: 'SET_TRIAL', results: [], mode: 'sample' });
  });

  it('renders canonical issues as a 422 problem with the raw op token mapped to a friendly step (TD-0031)', async () => {
    teamTrialSpy.mockResolvedValue(NOT_READY);
    const { result, setPhaseError } = setup();
    await act(async () => { await result.current.runTrial('real'); });

    const err = setPhaseError.mock.calls.map(([e]) => e).find((e) => e instanceof ApiError) as ApiError;
    expect(err.status).toBe(422);
    expect(err.code).toBe('WORKFLOW_CONTRACT_INVALID');
    expect(err.category).toBe('workflow_contract');
    expect(err.location).toEqual({ scope: 'team_creation', phase: 'trial' });
    // The raw ``step:<agent>:op:<op>`` token never surfaces: the detail is stripped and
    // the pointer becomes the wizard's live persona name + graph-derived step ordinal.
    expect(err.errors).toEqual([
      { code: 'MISSING_OP_PARAM', detail: 'chưa chọn nguồn', pointer: 'An Linh (bước 2)' },
    ]);
    // The toast counts blocking + unresolved.
    expect(toastErrorSpy).toHaveBeenCalledWith(expect.stringContaining('3'));
  });

  it.each([
    ['en', enMessages] as const,
    ['vi', viMessages] as const,
  ])('localizes every FE-owned not-ready problem field for %s', async (locale, messages) => {
    teamTrialSpy.mockResolvedValue(NOT_READY);
    const { result, setPhaseError } = setup({}, locale);
    await act(async () => { await result.current.runTrial('real'); });

    const err = setPhaseError.mock.calls.map(([e]) => e).find((e) => e instanceof ApiError) as ApiError;
    expect(err.title).toBe(messages['team_creation.trial.problem.not_ready.title']);
    expect(err.detail).toBe(messages['team_creation.trial.problem.not_ready.detail']);
    expect(err.context).toMatchObject({
      phase_label: messages['team_creation.trial.problem.context.phase'],
      step_name: messages['team_creation.trial.problem.context.step'],
      step_task: messages['team_creation.trial.problem.context.task'],
    });
    expect(err.resolution?.detail).toBe(messages['team_creation.trial.problem.not_ready.resolution']);
  });

  it('emits no phase error when the refusal carries no canonical issues', async () => {
    teamTrialSpy.mockResolvedValue({ not_ready: true, results: [] });
    const { result, setPhaseError } = setup();
    await act(async () => { await result.current.runTrial('real'); });
    expect(setPhaseError.mock.calls.every(([e]) => e === null)).toBe(true);
  });
});

describe('runTrial — stale completion refusal', () => {
  it.each([
    ['en', enMessages] as const,
    ['vi', viMessages] as const,
  ])('localizes the full TRIAL_STALE problem for %s and revokes the attempted mode', async (locale, messages) => {
    teamTrialSpy.mockResolvedValue({ trial_stale: true, results: [ROW] });
    const { result, dispatch, setPhaseError } = setup({}, locale);
    await act(async () => { await result.current.runTrial('sample'); });

    const err = setPhaseError.mock.calls.map(([e]) => e).find((e) => e instanceof ApiError) as ApiError;
    expect(err.status).toBe(409);
    expect(err.code).toBe('TRIAL_STALE');
    expect(err.retryable).toBe(true);
    expect(err.title).toBe(messages['team_creation.trial.problem.stale.title']);
    expect(err.detail).toBe(messages['team_creation.trial.problem.stale.detail']);
    expect(err.context).toMatchObject({
      phase_label: messages['team_creation.trial.problem.context.phase'],
      step_name: messages['team_creation.trial.problem.context.step'],
      step_task: messages['team_creation.trial.problem.context.task'],
    });
    expect(err.resolution?.detail).toBe(messages['team_creation.trial.problem.stale.resolution']);
    expect(dispatch).toHaveBeenCalledWith({ type: 'SET_TRIAL', results: [], mode: 'sample' });
    expect(toastErrorSpy).toHaveBeenCalledWith(messages['team_creation.trial.stale']);
  });
});

describe('handleTrial — re-run confirm gate (R-07/T-10)', () => {
  it('runs straight away when no results exist yet', async () => {
    teamTrialSpy.mockResolvedValue({ results: [ROW] });
    const { result } = setup();
    await act(async () => { await result.current.handleTrial(); });
    expect(teamTrialSpy).toHaveBeenCalledWith('sess-1', 'real');
    expect(result.current.trialRerunConfirmOpen).toBe(false);
  });

  it('opens the confirm instead of re-running once results exist', async () => {
    const { result } = setup({ trialResults: [ROW] });
    await act(async () => { await result.current.handleTrial(); });
    expect(teamTrialSpy).not.toHaveBeenCalled();
    expect(result.current.trialRerunConfirmOpen).toBe(true);
  });

  it('skips the confirm for the rest of the session once the user opts out', async () => {
    teamTrialSpy.mockResolvedValue({ results: [ROW] });
    const { result } = setup({ trialResults: [ROW] });
    act(() => { result.current.setTrialSkipConfirmThisSession(true); });
    await act(async () => { await result.current.handleTrial(); });
    expect(teamTrialSpy).toHaveBeenCalledTimes(1);
    expect(result.current.trialRerunConfirmOpen).toBe(false);
  });

  it('is a no-op without a session', async () => {
    const { result } = setup({ sessionId: null, trialResults: [ROW] });
    await act(async () => { await result.current.handleTrial(); });
    expect(teamTrialSpy).not.toHaveBeenCalled();
    expect(result.current.trialRerunConfirmOpen).toBe(false);
  });
});

describe('mode auto-pick one-shot (R-13)', () => {
  it('defaults to real and switches to sample once the backend reports sample data', async () => {
    const { result, rerender, host } = setup();
    expect(result.current.trialMode).toBe('real');
    rerender({ ...host, sampleAvailable: true });
    await waitFor(() => expect(result.current.trialMode).toBe('sample'));
  });

  it('never yanks the toggle back after the one-shot fired', async () => {
    const { result, rerender, host } = setup({ sampleAvailable: true });
    await waitFor(() => expect(result.current.trialMode).toBe('sample'));
    act(() => { result.current.setTrialMode('real'); });
    rerender({ ...host, sampleAvailable: true });
    expect(result.current.trialMode).toBe('real');
  });

  it('does not auto-pick when a trial has already run', () => {
    const { result } = setup({ sampleAvailable: true, lastTrialMode: 'real' });
    expect(result.current.trialMode).toBe('real');
  });
});

describe('derived state', () => {
  it('joins the SSE progress map to the roster and ignores unknown agent ids', () => {
    const { result } = setup();
    act(() => {
      result.current.setTrialProgress({ a2: 'pass', ghost: 'running' });
      result.current.setTrialRunningPhase(true);
    });
    expect(result.current.liveTrialRows).toEqual([{ id: 'a2', name: 'An Linh', status: 'pass' }]);
    expect(result.current.showLiveTrial).toBe(true);
  });

  it('keeps the live table hidden while the phase runs with no rows yet', () => {
    const { result } = setup();
    act(() => { result.current.setTrialRunningPhase(true); });
    expect(result.current.showLiveTrial).toBe(false);
  });

  it('publish gate is open when the tenant does not enforce it', () => {
    const { result } = setup({ publishGateEnforced: false, trialModeGreen: { sample: false, real: false } });
    expect(result.current.publishGate).toEqual({ canPublish: true, reason: 'ready' });
  });

  it('publish gate delegates to the reducer SoT when enforced', () => {
    const closed = setup({ publishGateEnforced: true, trialModeGreen: { sample: false, real: false } });
    expect(closed.result.current.publishGate.canPublish).toBe(false);

    const open = setup({ publishGateEnforced: true, trialModeGreen: { sample: true, real: true }, sampleAvailable: true });
    expect(open.result.current.publishGate).toEqual({ canPublish: true, reason: 'ready' });

    // Sample data present but Mode A not green yet ⇒ still closed (two-stage rule).
    const twoStage = setup({ publishGateEnforced: true, trialModeGreen: { sample: false, real: true }, sampleAvailable: true });
    expect(twoStage.result.current.publishGate.canPublish).toBe(false);
  });
});

describe('INV-2 — DraftState stays the single durable writer', () => {
  it('every write the hook performs is a DraftState action through the host dispatch', async () => {
    teamTrialSpy.mockResolvedValue({ results: [ROW], sample_available: true, publish_gate_enabled: true });
    const { result, dispatch } = setup();
    await act(async () => { await result.current.runTrial('real'); });
    const types = new Set(dispatch.mock.calls.map(([a]) => a.type));
    expect(types).toEqual(new Set(['SET_SAMPLE_AVAILABLE', 'SET_PUBLISH_GATE_ENFORCED', 'SET_TRIAL']));
  });

  it('exposes no durable trial field of its own — results/greens are read-only inputs', () => {
    const { result } = setup({ trialResults: [ROW], trialModeGreen: { sample: true, real: false } });
    const surface = Object.keys(result.current).sort();
    expect(surface).not.toContain('trialResults');
    expect(surface).not.toContain('trialModeGreen');
    expect(surface).not.toContain('lastTrialMode');
    expect(surface).toEqual([
      'bindTrialAgentId', 'bindTrialOpen', 'handleTrial', 'liveTrialRows', 'publishGate', 'runTrial',
      'setBindTrialAgentId', 'setBindTrialOpen', 'setTrialMode', 'setTrialProgress',
      'setTrialRerunConfirmOpen', 'setTrialRunningPhase', 'setTrialSkipConfirmThisSession',
      'showLiveTrial', 'trialMode', 'trialPending', 'trialRerunConfirmOpen', 'trialSkipConfirmThisSession',
    ]);
  });

  it('keeps the SSE setters referentially stable so the page never re-subscribes', () => {
    const { result, rerender, host } = setup();
    const before = [result.current.setTrialProgress, result.current.setTrialRunningPhase];
    rerender({ ...host, trialResults: [ROW] });
    expect(result.current.setTrialProgress).toBe(before[0]);
    expect(result.current.setTrialRunningPhase).toBe(before[1]);
  });
});
