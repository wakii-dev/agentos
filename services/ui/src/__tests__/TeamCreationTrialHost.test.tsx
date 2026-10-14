/**
 * TeamCreation trial-host characterization (MR !394 Package 3A.3).
 *
 * The trial step's orchestration and presentation now live in
 * pages-next/teamCreation/{useTrialOrchestration,TrialPanel,...}. These tests mount
 * the REAL host and pin the seams the extraction crosses:
 *   • hydration — a resumed session lands in the trial step with its rows and its
 *     server-derived publish-gate verdict;
 *   • phase flow — step 4 renders only in the trial phase and Tiếp advances to step 5;
 *   • publish gate — the activate button follows the gate the trial greens derive;
 *   • SSE — the page still subscribes exactly ONCE per session (the extracted setters
 *     are stable, so adding them to the effect's dependency list cannot re-subscribe)
 *     and its trial events still drive the live table;
 *   • run wiring — POST /trial carries the mode, the re-run confirm gates a second
 *     run, and the session-error CTA opens the shared bind-session dialog.
 *
 * Snapshot of behaviour BEFORE Stage 18. No new semantics are asserted here.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock('@/lib/api', () => ({
  api: {
    teamFromRequirement: vi.fn(),
    teamPropose: vi.fn(),
    teamDirective: vi.fn(),
    teamTrial: vi.fn(),
    teamActivate: vi.fn(),
    teamValidate: vi.fn(() => Promise.resolve({ blocking: [], advisory: [] })),
    teamList: vi.fn(() => Promise.resolve([])),
    teamGet: vi.fn(),
    teamUpdateMeta: vi.fn(() => Promise.resolve({})),
    teamDelete: vi.fn(() => Promise.resolve({})),
    getAgent: vi.fn(() => Promise.resolve({ config_json: {} })),
    listSessions: vi.fn(() => Promise.resolve([])),
    bindSessionAgent: vi.fn(() => Promise.resolve({ status: 'bound' })),
    isAuthed: () => true,
  },
  AnalyzeStatus: { Analyzing: 'analyzing', Analyzed: 'analyzed', Failed: 'failed' },
  TeamStatus: { Draft: 'draft', Activated: 'activated', Deactivated: 'deactivated' },
}));

type SseHandlers = { onMessage: (ev: { event: string; data: string }) => void };
const sseConnect = vi.fn<(o: SseHandlers) => () => void>();
let sse: SseHandlers | undefined;
vi.mock('@/lib/sse', () => ({
  connectSSE: (o: SseHandlers) => { sse = o; return sseConnect(o) ?? (() => {}); },
}));

import TeamCreation from '@/pages-next/TeamCreation';
import { api } from '@/lib/api';

const AGENTS = [
  { id: 'a1', name: 'An Khoa', archetype: 'transform', mission: 'm', config_draft: {} },
  { id: 'a2', name: 'An Linh', archetype: 'transform', mission: 'm', config_draft: {} },
];
const PASS_ROW = { agent_name: 'An Khoa', status: 'pass', duration_ms: 12, output_summary: 'ok', mode: 'executed' };

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={['/teams/new?session=sess-host']}>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

/** Seed the backend (the single source of truth) for a resume into the trial step. */
function seed(over: Record<string, unknown> = {}) {
  (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
    session_id: 'sess-host',
    name: 'My Team',
    phase: 'trial',
    status: 'draft',
    analysis: { confidence: 0.9, requirements: [], domain: 'finance', suggested_agents: [] },
    agents: AGENTS,
    graph: { nodes: AGENTS.map((a) => ({ id: a.id, label: a.name })), edges: [], parallel_groups: [] },
    activation: null,
    trialResults: [],
    formDraft: {},
    ...over,
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
  sse = undefined;
  sseConnect.mockReturnValue(() => {});
});

describe('hydration into the trial step', () => {
  it('resumes straight into step 4 with the persisted rows rendered', async () => {
    seed({ trialResults: [PASS_ROW] });
    render(<TeamCreation />, { wrapper });

    expect(await screen.findByTestId('trial-results')).toBeInTheDocument();
    expect(screen.getByTestId('trial-row-An Khoa')).toBeInTheDocument();
    expect(screen.getByTestId('trial-mode-picker')).toBeInTheDocument();
    // Step 4 only — the other phases' surfaces are not mounted.
    expect(screen.queryByTestId('activate-form')).toBeNull();
    expect(screen.queryByTestId('propose-next')).toBeNull();
  });

  it('hydrates the publish gate CLOSED for a legacy session with no persisted verdict', async () => {
    seed({ trialResults: [PASS_ROW], publishGateEnabled: true });
    render(<TeamCreation />, { wrapper });
    fireEvent.click(await screen.findByTestId('trial-next'));

    const activate = await screen.findByTestId('activate-submit');
    expect(activate).toBeDisabled();
    expect(activate).toHaveAttribute('aria-disabled', 'true');
  });

  it('hydrates the publish gate OPEN from the backend per-mode verdict', async () => {
    seed({
      trialResults: [PASS_ROW],
      publishGateEnabled: true,
      trialStatus: {
        latest: { mode: 'real_end_to_end', real_pass: true },
        mode_a: { overall_status: 'pass' },
        mode_b: { real_pass: true },
      },
    });
    render(<TeamCreation />, { wrapper });
    fireEvent.click(await screen.findByTestId('trial-next'));

    await waitFor(() => expect(screen.getByTestId('activate-submit')).toBeEnabled());
  });

  // ── Package 3B — present-empty CLEARS, through the real host ────────────────
  it('a resumed not-ready session shows NO stale rows and keeps activate disabled', async () => {
    // The wire after the atomic readiness refusal: rows emptied and `trial_status`
    // replaced by a latest-only refusal, so the prior green mode_b is gone. Both halves
    // are PRESENT-and-empty, which is what Stage 18 made the reducer act on.
    seed({
      trialResults: [],
      publishGateEnabled: true,
      trialStatus: {
        latest: { overall_status: 'not_ready', mode: 'real_end_to_end', real_pass: false, not_ready: true },
      },
    });
    render(<TeamCreation />, { wrapper });

    // The trial step still mounts (the picker is there) but the results table is not:
    // nothing is rendered against agents whose verdict the server discarded.
    await screen.findByTestId('trial-mode-picker');
    expect(screen.queryByTestId('trial-results')).toBeNull();

    fireEvent.click(screen.getByTestId('trial-next'));
    const activate = await screen.findByTestId('activate-submit');
    expect(activate).toBeDisabled();
    expect(activate).toHaveAttribute('aria-disabled', 'true');
  });

  it('a not-ready refusal renders the canonical banner (pins the shared problem builder)', async () => {
    // The readiness refusal and the stale refusal now share ONE problem-body builder
    // (`trialProblemBody`). This asserts every field that builder reconstructs still
    // reaches the banner: if a key were dropped or renamed, `normalizeApiErrorBody` would
    // reject the body as non-canonical and fall back to the legacy presentation, so the
    // title / step label / detail / resolution / issue row below would all change.
    seed({ publishGateEnabled: true });
    (api.teamTrial as ReturnType<typeof vi.fn>).mockResolvedValue({
      results: [], overall_status: 'not_ready', not_ready: true, mode: 'real_end_to_end',
      real_pass: false, any_simulated: false, unresolved: [],
      blocking: [{ code: 'UNRESOLVED_INPUT', where: 'intake', message: 'Chưa chọn nguồn' }],
      canonical_issues: [{ code: 'WORKFLOW_CONTRACT_INVALID', detail: 'Thiếu cột khoá.', pointer: 'step:a1:op:o1' }],
    });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-run-button'));

    const banner = await waitFor(() => {
      const el = document.getElementById('team-creation-phase-error');
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(banner.textContent).toContain(enMessages['team_creation.trial.problem.not_ready.title']);
    expect(banner.textContent).toContain(enMessages['team_creation.trial.problem.context.phase']);
    expect(banner.textContent).toContain(enMessages['team_creation.trial.problem.not_ready.detail']);
    expect(banner.textContent).toContain(enMessages['team_creation.trial.problem.not_ready.resolution']);
    expect(banner.textContent).toContain('Thiếu cột khoá.');                      // errors[].detail
    // No rows, no green — the refusal banks nothing.
    expect(screen.queryByTestId('trial-results')).toBeNull();
    fireEvent.click(screen.getByTestId('trial-next'));
    expect(await screen.findByTestId('activate-submit')).toBeDisabled();
  });

  it('a stale trial completion banks no green and surfaces the shared phase-error banner', async () => {
    // Package 3B: the run executed but its completion compare-and-set was refused, so the
    // server persisted nothing and stamped `trial_stale`. The FE must show the refusal on
    // the EXISTING error surface and bank neither the rows nor the green.
    seed({ publishGateEnabled: true });
    (api.teamTrial as ReturnType<typeof vi.fn>).mockResolvedValue({
      results: [PASS_ROW], overall_status: 'pass', mode: 'real_end_to_end',
      real_pass: true, any_simulated: false, publish_gate_enabled: true,
      trial_stale: true,
    });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-run-button'));

    // The shared phase-error banner (same surface as the readiness refusal) carries the
    // typed outcome; the returned rows are NOT rendered as a verdict.
    const banner = await waitFor(() => {
      const el = document.getElementById('team-creation-phase-error');
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(banner).toHaveAttribute('role', 'alert');
    expect(banner.textContent).toContain(enMessages['team_creation.trial.problem.stale.title']);
    expect(screen.queryByTestId('trial-results')).toBeNull();
    expect(screen.queryByTestId('trial-row-An Khoa')).toBeNull();

    // …and no green was banked: activate stays disabled behind the enforced gate.
    fireEvent.click(screen.getByTestId('trial-next'));
    expect(await screen.findByTestId('activate-submit')).toBeDisabled();
  });
});

describe('phase flow continuity (INV-1)', () => {
  it('advances step 4 → step 5 and keeps the step-4 output visible on the way back', async () => {
    seed({ trialResults: [PASS_ROW] });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-next'));
    expect(await screen.findByTestId('activate-form')).toBeInTheDocument();
    expect(screen.queryByTestId('trial-mode-picker')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /Back/i }));
    expect(await screen.findByTestId('trial-results')).toBeInTheDocument();
  });
});

describe('SSE wiring', () => {
  it('subscribes exactly once and still drives the live table from trial events', async () => {
    seed();
    render(<TeamCreation />, { wrapper });
    await screen.findByTestId('trial-mode-picker');
    expect(sseConnect).toHaveBeenCalledTimes(1);

    // Frames carry the ADR-0005 bus envelope: the payload lives under `.data`.
    const frame = (event: string, data: Record<string, unknown>) => ({ event, data: JSON.stringify({ event, data }) });
    act(() => {
      sse!.onMessage(frame('phase_start', { phase: 'trial' }));
      sse!.onMessage(frame('progress', { phase: 'trial', agent_id: 'a1', status: 'running' }));
    });

    const live = await screen.findByTestId('trial-live-progress');
    expect(live).toBeInTheDocument();
    expect(screen.getByTestId('trial-live-row-a1')).toBeInTheDocument();

    act(() => { sse!.onMessage(frame('phase_complete', { phase: 'trial' })); });
    await waitFor(() => expect(screen.queryByTestId('trial-live-progress')).toBeNull());
    // The extracted setters are stable ⇒ no re-subscribe across all of that.
    expect(sseConnect).toHaveBeenCalledTimes(1);
  });

  it('does not re-subscribe after a trial run mutates page state', async () => {
    seed();
    (api.teamTrial as ReturnType<typeof vi.fn>).mockResolvedValue({ results: [PASS_ROW] });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-run-button'));
    await screen.findByTestId('trial-results');
    expect(sseConnect).toHaveBeenCalledTimes(1);
  });
});

describe('run wiring through the host', () => {
  it('posts the selected mode and renders the returned rows', async () => {
    seed();
    (api.teamTrial as ReturnType<typeof vi.fn>).mockResolvedValue({ results: [PASS_ROW] });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-mode-sample'));
    fireEvent.click(screen.getByTestId('trial-run-button'));

    await waitFor(() => expect(api.teamTrial).toHaveBeenCalledWith('sess-host', 'sample'));
    expect(await screen.findByTestId('trial-row-An Khoa')).toBeInTheDocument();
  });

  it('asks before overwriting existing results, then re-runs on confirm', async () => {
    seed({ trialResults: [PASS_ROW] });
    (api.teamTrial as ReturnType<typeof vi.fn>).mockResolvedValue({ results: [PASS_ROW] });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-run-button'));
    expect(await screen.findByTestId('trial-rerun-confirm')).toBeInTheDocument();
    expect(api.teamTrial).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('trial-rerun-confirm-yes'));
    await waitFor(() => expect(api.teamTrial).toHaveBeenCalledWith('sess-host', 'real'));
    await waitFor(() => expect(screen.queryByTestId('trial-rerun-confirm')).toBeNull());
  });

  it('routes a session-error row to the shared bind-session dialog', async () => {
    seed({
      trialResults: [{
        agent_name: 'An Khoa', agent_id: 'a1', status: 'error', duration_ms: 5,
        output_summary: 'x', mode: 'executed', error_meta: { error_code: 'session' },
      }],
    });
    render(<TeamCreation />, { wrapper });

    fireEvent.click(await screen.findByTestId('trial-cta-bind-An Khoa'));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });
});

// ─────────────────────────────────────────────────────────────────────────────
// Size ratchet for the host owner.
//
// TeamCreation.tsx is now 1,948 LOC. TD-0092 extracted the four non-trial phases
// (Recruit/Propose/Orchestrate/Activate) plus the chat assistant into bounded
// pages-next/teamCreation/ modules, so the host is the composition root: it owns the
// single DraftState reducer (INV-1) and wires the phases, which keeps it above the
// 300-line component gate by design. This ratchet keeps the excess non-growing at
// the post-extraction floor: any change that adds lines to the host instead of to a
// bounded module fails here. Lower this ceiling on any further host reduction.
// ─────────────────────────────────────────────────────────────────────────────
describe('TeamCreation host size ratchet', () => {
  const CEILING = 1948;

  it(`does not grow beyond its ${CEILING}-line post-extraction ceiling`, async () => {
    const { readFileSync, existsSync } = await import('node:fs');
    const { resolve } = await import('node:path');
    // Vitest runs with services/ui as the working directory; `import.meta.url` is not a
    // file: URL under the jsdom transform, so resolve from cwd instead.
    const hostPath = resolve(process.cwd(), 'src/pages-next/TeamCreation.tsx');
    expect(existsSync(hostPath)).toBe(true);
    const lines = readFileSync(hostPath, 'utf8').split('\n').length - 1;
    expect(lines).toBeLessThanOrEqual(CEILING);
  });
});
