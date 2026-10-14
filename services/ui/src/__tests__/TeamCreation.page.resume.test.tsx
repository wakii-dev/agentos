import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────
// vi.mock is hoisted per-file and runs BEFORE imports — the factory cannot
// reference kit imports, so it is duplicated inline (verbatim) here.

vi.mock('@/lib/api', () => ({
  api: {
    teamFromRequirement: vi.fn(),
    teamPropose: vi.fn(),
    teamDirective: vi.fn(),
    teamDirectiveApprove: vi.fn(),
    teamDirectiveUndo: vi.fn(),
    teamChatStream: vi.fn(() => () => {}),
    teamChatUndo: vi.fn(),
    teamTrial: vi.fn(),
    teamActivate: vi.fn(),
    // P2-B: the front-door contract gate the activate UI calls on entering the activate
    // phase. Default = clean (no blocking) so the established activate tests are unaffected.
    teamValidate: vi.fn(() => Promise.resolve({ ok: true, issues: [], blocking: [], counts: { total: 0, blocking: 0, by_code: {} } })),
    teamUpdateWorkflowSchedule: vi.fn(),
    teamList: vi.fn(() => Promise.resolve([])),
    teamGet: vi.fn(),
    // teams-unified-flow R-08: the run-mode control writes EDGES via this. Default = echo
    // back the two-agent graph so the Neon diagram's mount-seed op (which fires onGraphOps
    // on render) does NOT wipe the resumed team; a test overrides it per-call (resolve a
    // specific graph, or throw a 422 GRAPH_INVALID for the R-09 friendly-refusal path).
    teamGraphOperations: vi.fn(() => Promise.resolve({
      applied: [],
      current_graph: {
        nodes: [{ id: 'a1', data: { label: 'A1' } }, { id: 'a2', data: { label: 'A2' } }],
        edges: [{ source: 'a1', target: 'a2' }],
        parallel_groups: [],
      },
    })),
    // Phase 5 structured intake — the IntakePanel (mounted only when the per-tenant
    // intake.structured flag rides teamGet) restores via getIntake then extracts.
    getIntake: vi.fn(() => Promise.resolve({ intake: null })),
    postIntake: vi.fn(() => Promise.resolve({ intake: {}, mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } }, readiness: { ok: true, issues: [] } })),
    postIntakeConfirm: vi.fn(),
    teamUpdateMeta: vi.fn(() => Promise.resolve({})),
    teamTelemetry: vi.fn(() => Promise.resolve({ ok: true })),
    teamDelete: vi.fn(() => Promise.resolve({})),
    getAgent: vi.fn(() => Promise.resolve({ config_json: {} })),
    getAgentSpec: vi.fn(() => Promise.reject(new Error('no spec'))),
    updateAgentSpec: vi.fn(),
    listTools: vi.fn(() => Promise.resolve([])),
    getArchetypes: vi.fn(() => Promise.resolve([])),
    listDepartments: vi.fn(() => Promise.resolve([])),
    listDomains: vi.fn(() => Promise.resolve([
      { slug: 'finance', name: 'Finance', vertical: 'finance', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
      { slug: 'hr', name: 'Human Resources', vertical: 'hr', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
      { slug: 'tax', name: 'Tax', vertical: 'finance', owner_role: 'r', default_approver_role: 'r', status: 'active', template_ids: [], keywords: [] },
    ])),
    getBuilderKinds: vi.fn(() => Promise.resolve({ op_kinds: [], ac_kinds: [], step_types: [] })),
    isAuthed: () => true,
  },
  // The component imports these value-enums at runtime — the mock must mirror them
  // (an absent export makes `AnalyzeStatus.Analyzing` throw inside the resume path).
  AnalyzeStatus: { Analyzing: 'analyzing', Analyzed: 'analyzed', Failed: 'failed' },
  TeamStatus: { Draft: 'draft', Activated: 'activated', Deactivated: 'deactivated' },
}));

vi.mock('@/lib/sse', () => ({
  connectSSE: vi.fn(() => () => {}),
}));

import { api } from '@/lib/api';
import TeamCreation from '@/pages-next/TeamCreation';
import { renderWizardStart } from './teamCreationTestKit';

// ─── TeamCreation Tests ──────────────────────────────────────────────────────

describe('TeamCreation page', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  it('shows low confidence warning when < 0.6', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-2',
      analysis: { confidence: 0.4, requirements: ['Req B'], domain: 'hr', suggested_agents: [] },
    });

    renderWizardStart();

    const file = new File(['test'], 'req.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() => {
      expect(screen.getByText('Low confidence — consider manual mode')).toBeInTheDocument();
    });
  });

  it('navigates phases forward and back', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-3',
      analysis: { confidence: 0.9, requirements: ['R1'], domain: 'ops', suggested_agents: [] },
    });
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [{ id: 'a1', name: 'Agent1', archetype: 'worker', mission: 'Do stuff', config_draft: {} }],
      new_types_needed: [],
      orchestration: { nodes: [{ id: 'n1', agent_id: 'a1', label: 'Agent1' }], edges: [] },
    });

    renderWizardStart();

    // Upload + analyze
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    // Go to propose
    await waitFor(() => screen.getByText(/Next/));
    await user.click(screen.getByRole('button', { name: /Next/ }));

    await waitFor(() => {
      expect(screen.getByText('Suggested teammates')).toBeInTheDocument();
    });

    // Go back
    await user.click(screen.getByRole('button', { name: /Back/ }));
    await waitFor(() => {
      expect(screen.getByText('Drag & drop a file here, or click to browse')).toBeInTheDocument();
    });
  });

  // R-6: a proposal agent card carrying agent_spec.operations[] shows the concrete,
  // plain-Vietnamese "Thao tác" list (op.description preferred, describeOp fallback).
  it('shows the operations list on a proposal card that carries agent_spec', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-ops',
      analysis: { confidence: 0.9, requirements: ['R1'], domain: 'finance', suggested_agents: [] },
    });
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [{
        id: 'a1', name: 'An Tú', archetype: 'transform', mission: 'Làm sạch dữ liệu', config_draft: {},
        agent_spec: {
          agent_id: 'a1', name: 'An Tú', archetype: 'transform', mission: 'Làm sạch dữ liệu',
          inputs: [], outputs: [], acceptance_criteria: [], version: 1,
          operations: [
            { id: 'op_0', kind: 'transform', params: {}, description: 'Lấy cột A + cột B, xoá cột D' },
            { id: 'op_1', kind: 'reconcile', params: { key: ['txn_id'] } },
          ],
        },
      }],
      new_types_needed: [],
      orchestration: { nodes: [{ id: 'n1', agent_id: 'a1', label: 'An Tú' }], edges: [] },
    });

    renderWizardStart();

    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() => screen.getByText(/Next/));
    await user.click(screen.getByRole('button', { name: /Next/ }));

    // The card shows the expandable operations section rendered by the SHARED op-chain core.
    await waitFor(() => expect(screen.getByTestId('agent-operations-a1')).toBeInTheDocument());
    expect(screen.getByTestId('agent-operations-a1')).toHaveTextContent('Operations (2)');
    const ops = screen.getByTestId('agent-operations-a1');
    // op_0 (transform, no rules) → read-only summary card; its description renders in the row header.
    expect(within(ops).getByTestId('op-row-0').getAttribute('data-kind')).toBe('readonly');
    expect(within(ops).getByTestId('op-row-0')).toHaveTextContent('Lấy cột A + cột B, xoá cột D');
    // op_1 (reconcile {key}) → read-only summary via describeOp fallback.
    expect(within(ops).getByTestId('op-summary-1')).toHaveTextContent('Đối soát theo khóa txn_id');
  });

  it('gates Analyze on team name (disabled until name + file present)', async () => {
    const user = userEvent.setup();
    renderWizardStart();
    const analyzeBtn = screen.getByTestId('tc-analyze');
    expect(analyzeBtn).toBeDisabled();
    // file alone is not enough — name still required
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    expect(analyzeBtn).toBeDisabled();
    await user.type(screen.getByTestId('tc-team-name'), 'Đối soát ví');
    expect(analyzeBtn).toBeEnabled();
  });

  it('passes the team name to teamFromRequirement', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-n', analysis: { confidence: 0.9, requirements: [], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team Q2');
    await user.click(screen.getByTestId('tc-analyze'));
    // A fresh analyze (no prior session) passes session_id=undefined → create a new
    // session (the re-analyze-in-place path only fires for a confirmed re-analyze).
    // teams-unified-flow R-01: no entry-mode arg rides the create call anymore.
    await waitFor(() => expect(api.teamFromRequirement).toHaveBeenCalledWith(file, '', 'Team Q2', undefined));
  });

  it('resumes a draft from ?session=… by rehydrating name + phase from backend', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-resume',
      name: 'Team đang dở',
      phase: 'propose',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: null,
    });

    function resumeWrapper({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-resume']}>
              {children}
            </MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    render(<TeamCreation />, { wrapper: resumeWrapper });
    await waitFor(() => expect(api.teamGet).toHaveBeenCalledWith('sess-resume'));
    // Rehydrated into the propose phase, showing the proposed agent.
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());
    expect(screen.getByText('Fetcher')).toBeInTheDocument();
  });

  it('resumes at propose even when the stored phase is a STALE "recruit" but the draft has a team', async () => {
    // Regression: a persistence race could leave the backend `phase` at 'recruit'
    // though the draft already has a full team_proposal. Resume must land on the
    // furthest phase the DATA implies (agents → propose), not drop the user back to
    // the analysis screen and force a re-propose.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-stale',
      name: 'Team bị tụt phase',
      phase: 'recruit', // ← corrupted/stale
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: null,
    });

    function staleWrapper({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-stale']}>
              {children}
            </MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    render(<TeamCreation />, { wrapper: staleWrapper });
    await waitFor(() => expect(api.teamGet).toHaveBeenCalledWith('sess-stale'));
    // Lands on propose (data-derived), not the recruit/analysis screen.
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());
    expect(screen.getByText('Fetcher')).toBeInTheDocument();
    // Self-heal: the corrected phase is persisted back to the backend.
    await waitFor(() => expect(api.teamUpdateMeta).toHaveBeenCalledWith('sess-stale', { phase: 'propose' }));
  });

  it('bare /teams/new starts clean and ignores any legacy sessionStorage snapshot', async () => {
    // Single source of truth: there is NO sessionStorage draft snapshot anymore.
    // A bare /teams/new always starts at a blank Phase 1; a leftover legacy snapshot
    // is never read (so the F-28 wrong-draft-reuse class is gone by construction —
    // no ?fresh=1 flag needed).
    sessionStorage.setItem('agentops.teamCreation', JSON.stringify({
      sessionId: 'sess-old', phase: 'propose', name: 'Team đang dở',
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      savedAt: Date.now(),
    }));

    function bareWrapper({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    renderWizardStart(bareWrapper);

    const nameInput = screen.getByTestId('tc-team-name') as HTMLInputElement;
    expect(nameInput.value).toBe('');
    expect(screen.queryByText('Suggested teammates')).not.toBeInTheDocument();
    expect(screen.queryByText('Fetcher')).not.toBeInTheDocument();
    expect(api.teamGet).not.toHaveBeenCalled(); // no session → no fetch
    sessionStorage.clear();
  });

  it('teach-return via ?session= lands on propose and marks the taught agent', async () => {
    // The teach sub-flow now returns through the same ?session= anchor; the backend
    // hydrates recording_id (F-31) so the badge + phase come back via teamGet — no
    // fragile ?taught/&rid params.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-9',
      name: 'Đối soát CQT',
      phase: 'propose',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [
        // A recording-source fetch agent now carries an embedded agent_spec whose
        // fetch op has source:'recording' — that is the single SoT every fetch
        // affordance (incl. the taught/needs-teaching badge) keys off. recording_id
        // in config_draft marks it as already taught.
        {
          id: 'ag-fetch', name: 'CQT Fetcher', archetype: 'fetch', mission: 'Tải tờ khai',
          config_draft: { recording_id: 'rec-9' },
          agent_spec: {
            agent_id: 'ag-fetch', name: 'CQT Fetcher', archetype: 'fetch', mission: 'Tải tờ khai',
            inputs: [], outputs: [], acceptance_criteria: [], version: 1,
            operations: [{ id: 'op_0', kind: 'fetch', params: { source: 'recording' } }],
          },
        },
        { id: 'ag-report', name: 'Reporter', archetype: 'report', mission: 'Báo cáo', config_draft: {} },
      ],
      graph: { nodes: [{ id: 'ag-fetch' }], edges: [], parallel_groups: [] },
      activation: null,
    });

    function returnWrapper({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-9']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    render(<TeamCreation />, { wrapper: returnWrapper });

    // Lands on propose; the taught fetch agent shows "Taught", the report agent none.
    await waitFor(() => expect(screen.getByTestId('agent-taught-badge')).toBeInTheDocument());
    expect(screen.getByText('Taught')).toBeInTheDocument();
    expect(screen.queryByTestId('agent-needs-teaching-badge')).not.toBeInTheDocument();
  });

  it('shows "Đã dạy" on resume from the backend-hydrated recording_id (no per-agent fetch)', async () => {
    // Single source of truth: the recording binding lives in agents.config_json and
    // the backend hydrates it into the proposal at read time (F-31). So a resumed
    // draft already carries recording_id — the badge survives refresh WITHOUT the
    // old getAgent self-heal effect (which was removed).
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-h',
      name: 'Team đã dạy',
      phase: 'propose',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [
        {
          id: 'agent_01_fetch_cqt', name: 'An Tuấn', archetype: 'fetch', mission: 'Tải CQT',
          config_draft: { recording_id: 'rec_fc046532fbed' },
          agent_spec: {
            agent_id: 'agent_01_fetch_cqt', name: 'An Tuấn', archetype: 'fetch', mission: 'Tải CQT',
            inputs: [], outputs: [], acceptance_criteria: [], version: 1,
            operations: [{ id: 'op_0', kind: 'fetch', params: { source: 'recording' } }],
          },
        },
      ],
      graph: { nodes: [{ id: 'agent_01_fetch_cqt' }], edges: [], parallel_groups: [] },
      activation: null,
    });

    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-h']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => expect(screen.getByTestId('agent-taught-badge')).toBeInTheDocument());
    // No per-agent self-heal fetch anymore — the binding came from teamGet.
    expect(api.getAgent).not.toHaveBeenCalled();
  });
});
