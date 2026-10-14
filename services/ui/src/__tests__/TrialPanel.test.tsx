import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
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
    teamDirectiveApprove: vi.fn(),
    teamDirectiveUndo: vi.fn(),
    teamTrial: vi.fn(),
    teamActivate: vi.fn(),
    teamList: vi.fn(() => Promise.resolve([])),
    teamGet: vi.fn(),
    teamUpdateMeta: vi.fn(() => Promise.resolve({})),
    teamDelete: vi.fn(() => Promise.resolve({})),
    getAgent: vi.fn(() => Promise.resolve({ config_json: {} })),
    listSessions: vi.fn(() => Promise.resolve([])),
    bindSessionAgent: vi.fn(() => Promise.resolve({ status: 'bound' })),
    isAuthed: () => true,
  },
  // TeamCreation imports these value-enums at runtime — the mock must mirror them.
  AnalyzeStatus: { Analyzing: 'analyzing', Analyzed: 'analyzed', Failed: 'failed' },
  TeamStatus: { Draft: 'draft', Activated: 'activated', Deactivated: 'deactivated' },
}));

vi.mock('@/lib/sse', () => ({ connectSSE: vi.fn(() => () => {}) }));

import TeamCreation from '@/pages-next/TeamCreation';
import { api } from '@/lib/api';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={['/teams/new?session=sess-trial']}>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

/** Mock the backend (single source of truth) so resuming ?session=sess-trial
 *  hydrates straight into the trial phase with pre-loaded results. */
function seedTrial(trialResults: unknown[]) {
  (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
    session_id: 'sess-trial',
    name: 'My Team',
    phase: 'trial',
    status: 'draft',
    analysis: { confidence: 0.9, requirements: [], domain: 'finance', suggested_agents: [] },
    agents: [{ id: 'a1', name: 'An Khoa', archetype: 'transform', mission: 'm', config_draft: {} }],
    graph: { nodes: [{ id: 'a1', label: 'An Khoa' }], edges: [], parallel_groups: [] },
    activation: null,
    trialResults,
    formDraft: {},
  });
}

describe('Trial panel — acceptance results + simulated banner', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  it('renders each acceptance_criteria result (pass / fail / advisory)', async () => {
    seedTrial([
      {
        agent_name: 'An Khoa',
        status: 'fail',
        duration_ms: 42,
        output_summary: '2/3 acceptance criteria met',
        mode: 'executed',
        acceptance: [
          { id: 'AC-1', kind: 'output_schema', passed: true, detail: 'met' },
          { id: 'AC-3', kind: 'no_nulls', passed: false, detail: 'predicate false' },
          { id: 'AC-4', kind: 'invariant', passed: null, detail: 'advisory, not machine-checked' },
        ],
      },
    ]);
    render(<TeamCreation />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const list = screen.getByTestId('trial-acceptance-An Khoa');
    expect(list).toBeInTheDocument();
    expect(screen.getByTestId('trial-ac-An Khoa-AC-1')).toHaveTextContent('Pass');
    expect(screen.getByTestId('trial-ac-An Khoa-AC-3')).toHaveTextContent('Fail');
    expect(screen.getByTestId('trial-ac-An Khoa-AC-4')).toHaveTextContent('Advisory');
    // No simulated banner when the agent actually executed
    expect(screen.queryByTestId('trial-simulated-banner')).not.toBeInTheDocument();
  });

  it('shows the simulated (sample data) banner + pill when an agent status is simulated', async () => {
    seedTrial([
      {
        agent_name: 'An Fetch',
        status: 'simulated',
        duration_ms: 5,
        output_summary: 'Mô phỏng (dữ liệu mẫu) — fetch had no data',
        mode: 'simulated',
        acceptance: [],
      },
    ]);
    render(<TeamCreation />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const banner = screen.getByTestId('trial-simulated-banner');
    expect(banner).toBeInTheDocument();
    expect(banner).toHaveTextContent(/Simulated \(sample data\)/i);
    expect(screen.getByTestId('trial-simulated-pill-An Fetch')).toBeInTheDocument();
  });

  it('simulated agent is never shown as a real pass (no fake green)', async () => {
    seedTrial([
      {
        agent_name: 'An Fetch',
        status: 'simulated',
        duration_ms: 5,
        output_summary: 'Mô phỏng (dữ liệu mẫu)',
        mode: 'simulated',
        acceptance: [],
      },
    ]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const row = screen.getByTestId('trial-row-An Fetch');
    // The status must read as the localized "Simulated" verdict (F-08 friendly
    // labels) — never "pass" — so the user is not misled into thinking the agent
    // really executed.
    expect(row).toHaveTextContent(/simulated/i);
    expect(row).not.toHaveTextContent(/\bpass\b/i);
    // Banner present; pill present — both signal sample-data mode.
    expect(screen.getByTestId('trial-simulated-banner')).toBeInTheDocument();
  });

  it('mixed run: banner appears once even when only one of several agents is simulated', async () => {
    seedTrial([
      { agent_name: 'An Khoa', status: 'pass', duration_ms: 10, output_summary: 'ok', mode: 'executed', acceptance: [{ id: 'AC-1', kind: 'output_schema', passed: true }] },
      { agent_name: 'An Fetch', status: 'simulated', duration_ms: 5, output_summary: 'Mô phỏng', mode: 'simulated', acceptance: [] },
    ]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    expect(screen.getAllByTestId('trial-simulated-banner')).toHaveLength(1);
    // Only the simulated agent carries the pill, not the real one.
    expect(screen.getByTestId('trial-simulated-pill-An Fetch')).toBeInTheDocument();
    expect(screen.queryByTestId('trial-simulated-pill-An Khoa')).not.toBeInTheDocument();
  });

  it('advisory criterion is labelled Advisory, never Pass (not silently green)', async () => {
    seedTrial([
      {
        agent_name: 'An Khoa',
        status: 'pass',
        duration_ms: 10,
        output_summary: 'ok',
        mode: 'executed',
        acceptance: [{ id: 'AC-9', kind: 'custom', passed: null, detail: 'free-text, advisory only' }],
      },
    ]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const ac = screen.getByTestId('trial-ac-An Khoa-AC-9');
    expect(ac).toHaveTextContent('Advisory');
    expect(ac).not.toHaveTextContent(/\bPass\b/);
  });

  it('does not imply real execution: no banner when every agent executed for real', async () => {
    seedTrial([
      { agent_name: 'An Khoa', status: 'pass', duration_ms: 10, output_summary: 'ok', mode: 'executed', acceptance: [{ id: 'AC-1', kind: 'output_schema', passed: true }] },
    ]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());
    expect(screen.queryByTestId('trial-simulated-banner')).not.toBeInTheDocument();
    expect(screen.queryByTestId('trial-simulated-pill-An Khoa')).not.toBeInTheDocument();
  });
});

// A TAUGHT browser-recording fetch is "simulated" pre-activation BY DESIGN (no live
// browser in a sample trial), NOT "chưa dạy". The friendly result column must agree
// with the Đề xuất step's "đã dạy" badge (both key off
// effectiveFetchSource === 'recording' && isTaught) — it must show "already taught,
// runs for real after activation", NOT a misleading "re-teach" CTA. Regression for the
// trial-friendly-errors bug (error_meta envelope + taught-recording override).
describe('Trial panel — taught-recording fetch friendly message (bugfix)', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  // Resume straight into the trial phase with explicit agents + trial results so the
  // friendly-error override is exercised end-to-end through reducer hydration (the
  // override reads the SAME hydrated agent the badge does).
  function seedAgentsTrial(
    agents: Array<{ id: string; name: string; [k: string]: unknown }>,
    trialResults: unknown[],
  ) {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-trial', name: 'My Team', phase: 'trial', status: 'draft',
      analysis: { confidence: 0.9, requirements: [], domain: 'finance', suggested_agents: [] },
      agents,
      graph: { nodes: agents.map((a) => ({ id: a.id, label: a.name })), edges: [], parallel_groups: [] },
      activation: null, trialResults, formDraft: {},
    });
  }

  // A simulated fetch row carrying the structured envelope the backend now propagates
  // (error_code 'fetch' → presentTrialError ctaKind 'reteach').
  const fetchSimResult = {
    agent_name: 'An Fetch', status: 'simulated', duration_ms: 5,
    output_summary: 'Mô phỏng (dữ liệu mẫu) — fetch chưa chạy được',
    mode: 'simulated',
    error_meta: {
      error_code: 'fetch', op_id: 'op_fetch_0',
      detail: 'fetch source=recording requires live capability or a fixture snapshot',
    },
  };
  const fetchAgent = (source: string, recId: string | null) => ({
    id: 'a1', name: 'An Fetch', archetype: 'fetch', mission: 'm',
    config_draft: recId ? { recording_id: recId } : {},
    agent_spec: { agent_id: 'a1', operations: [{ kind: 'fetch', params: { source } }] },
  });

  it('TAUGHT recording fetch → "already taught" message, NO re-teach CTA (agrees with the đã dạy badge)', async () => {
    seedAgentsTrial([fetchAgent('recording', 'rec_dc9a642aa1f2')], [fetchSimResult]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());
    const cell = screen.getByTestId('trial-friendly-An Fetch');
    expect(cell).toHaveTextContent(/Already taught/i);
    // Must NOT contradict the badge by telling the user to re-teach what is taught.
    expect(cell).not.toHaveTextContent(/isn't ready/i);
    expect(screen.queryByTestId('trial-cta-An Fetch')).not.toBeInTheDocument();
  });

  it('UNTAUGHT recording fetch → fetchNotReady + re-teach CTA (genuinely needs teaching)', async () => {
    seedAgentsTrial([fetchAgent('recording', null)], [fetchSimResult]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());
    const cell = screen.getByTestId('trial-friendly-An Fetch');
    expect(cell).not.toHaveTextContent(/Already taught/i);
    expect(cell).toHaveTextContent(/isn't ready/i);
    expect(screen.getByTestId('trial-cta-An Fetch')).toBeInTheDocument();
  });

  it('UPLOAD fetch (never "taught") → never claims "already taught" (override gated on recording source)', async () => {
    seedAgentsTrial([fetchAgent('upload', null)], [fetchSimResult]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());
    const cell = screen.getByTestId('trial-friendly-An Fetch');
    expect(cell).not.toHaveTextContent(/Already taught/i);
  });
});


// Item #1 (Trial UX): a Mode-B fetch failure must carry an ACTIONABLE reason. A
// 'session' error surfaces a "bind a login session" CTA (REUSING the run-page
// BindSessionDialog); a 'recording_replay' error (the recording ran but downloaded
// nothing) surfaces re-teach EVEN on a taught recording (the recording is broken, not
// "already taught, runs later"). These are the gaps the swallow-to-generic-fetch bug left.
describe('Trial panel — actionable session / recording-replay CTAs (item #1)', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  function seedAgentsTrial(
    agents: Array<{ id: string; name: string; [k: string]: unknown }>,
    trialResults: unknown[],
  ) {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-trial', name: 'My Team', phase: 'trial', status: 'draft',
      analysis: { confidence: 0.9, requirements: [], domain: 'finance', suggested_agents: [] },
      agents,
      graph: { nodes: agents.map((a) => ({ id: a.id, label: a.name })), edges: [], parallel_groups: [] },
      activation: null, trialResults, formDraft: {},
    });
  }

  const recAgent = (recId: string | null) => ({
    id: 'a1', name: 'An Fetch', archetype: 'fetch', mission: 'm',
    config_draft: recId ? { recording_id: recId } : {},
    agent_spec: { agent_id: 'agent_fetch', operations: [{ kind: 'fetch', params: { source: 'recording' } }] },
  });

  it('SESSION error → bind-session CTA (not re-teach), message says session needs binding', async () => {
    seedAgentsTrial([recAgent('rec_dc9a642aa1f2')], [{
      agent_name: 'An Fetch', agent_id: 'agent_fetch', status: 'simulated', duration_ms: 5,
      output_summary: 'Mô phỏng (dữ liệu mẫu) — no bound login session', mode: 'simulated',
      error_meta: {
        error_code: 'session', op_id: 'op_fetch_0', agent_id: 'agent_fetch',
        recording_id: 'rec_dc9a642aa1f2', detail: "agent 'agent_fetch' has no bound login session",
      },
    }]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const cell = screen.getByTestId('trial-friendly-An Fetch');
    expect(cell).toHaveTextContent(/login session/i); // plain "what is wrong"
    // The bind CTA is present; the re-teach / open-spec CTA is NOT (session ≠ re-teach).
    expect(screen.getByTestId('trial-cta-bind-An Fetch')).toBeInTheDocument();
    expect(screen.queryByTestId('trial-cta-An Fetch')).not.toBeInTheDocument();
    // It must NOT claim "already taught" — the session is the blocker, not teaching.
    expect(cell).not.toHaveTextContent(/Already taught/i);
  });

  it('SESSION CTA click opens the (reused) BindSessionDialog targeting the agent', async () => {
    seedAgentsTrial([recAgent('rec_dc9a642aa1f2')], [{
      agent_name: 'An Fetch', agent_id: 'agent_fetch', status: 'simulated', duration_ms: 5,
      output_summary: 'Mô phỏng — session', mode: 'simulated',
      error_meta: { error_code: 'session', op_id: 'op_fetch_0', agent_id: 'agent_fetch', detail: 'no bound login session' },
    }]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    fireEvent.click(screen.getByTestId('trial-cta-bind-An Fetch'));
    // The reused dialog mounts its "create + bind a new session" affordance (footer).
    await waitFor(() => expect(screen.getByTestId('bind-session-create-new')).toBeInTheDocument());
  });

  it('RECORDING_REPLAY error on a TAUGHT recording → re-teach CTA, NOT "already taught"', async () => {
    seedAgentsTrial([recAgent('rec_dc9a642aa1f2')], [{
      agent_name: 'An Fetch', agent_id: 'agent_fetch', status: 'simulated', duration_ms: 5,
      output_summary: 'Mô phỏng — downloaded no file', mode: 'simulated',
      error_meta: {
        error_code: 'recording_replay', op_id: 'op_fetch_0', agent_id: 'agent_fetch',
        detail: 'replayed recording but downloaded no file',
      },
    }]);
    render(<TeamCreation />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());

    const cell = screen.getByTestId('trial-friendly-An Fetch');
    // The recording is taught but BROKEN → re-teach, never the "already taught, runs later"
    // message (which is reserved for the by-design Mode-A simulated fetch, error_code 'fetch').
    expect(cell).not.toHaveTextContent(/Already taught/i);
    expect(cell).toHaveTextContent(/downloaded no/i);
    expect(screen.getByTestId('trial-cta-An Fetch')).toBeInTheDocument(); // re-teach
    expect(screen.queryByTestId('trial-cta-bind-An Fetch')).not.toBeInTheDocument();
  });
});
