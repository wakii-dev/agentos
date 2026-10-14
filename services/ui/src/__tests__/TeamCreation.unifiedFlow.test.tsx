import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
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
import { wrapper } from './teamCreationTestKit';

// ─── teams-unified-flow — single screen + one clickable nav + telemetry ──────
describe('TeamCreation — unified flow (R-01/R-02/R-13)', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  // Resume wrapper anchored to a draft session (no entry-mode fork anymore).
  function resumeWrapper({ children }: { children: React.ReactNode }) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
          <MemoryRouter initialEntries={['/teams/new?session=sess-conv']}>{children}</MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  }

  it('R-01: a fresh /teams/new opens directly on the single step-1 screen (no entry-mode door)', () => {
    render(<TeamCreation />, { wrapper });
    // No binary selector; the quick-start intro + recruit form are shown immediately.
    expect(screen.queryByTestId('entry-mode-selector')).not.toBeInTheDocument();
    expect(screen.getByTestId('quick-start-intro')).toBeInTheDocument();
    expect(screen.getByTestId('tc-team-name')).toBeInTheDocument();
  });

  it('R-02: the step-tab nav is ONE clickable nav in every state (no read-only tracker)', () => {
    render(<TeamCreation />, { wrapper });
    // The single clickable nav is present; the old read-only <ol> tracker is gone.
    expect(screen.getByTestId('phase-nav')).toBeInTheDocument();
    expect(screen.queryByTestId('phase-progress-tracker')).not.toBeInTheDocument();
    // Each phase tab is a button (clickable affordance), with a data-state.
    const recruitTab = screen.getByTestId('phase-progress-recruit');
    expect(recruitTab.tagName.toLowerCase()).toBe('button');
    expect(recruitTab.getAttribute('data-state')).toBe('current');
  });

  it('R-01: analyze no longer passes an entry_mode to the create call', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-new',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [] },
    });
    render(<TeamCreation />, { wrapper });
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.type(screen.getByPlaceholderText(/description/i), 'reconcile wallets');
    await user.click(screen.getByTestId('tc-analyze'));
    // The 5th (entry_mode) positional arg is gone — the call carries only the seed inputs.
    await waitFor(() =>
      expect(api.teamFromRequirement).toHaveBeenCalledWith(
        null, 'reconcile wallets', 'My Team', undefined,
      ),
    );
  });

  it('R-02: a resumed draft renders the SAME clickable nav (no entry-mode fork)', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-conv', name: 'Team', phase: 'recruit', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
    });
    render(<TeamCreation />, { wrapper: resumeWrapper });
    await screen.findByTestId('phase-nav');
    // The recruit tab is a clickable button, NOT a read-only list item.
    const recruitTab = screen.getByTestId('phase-progress-recruit');
    expect(recruitTab.tagName.toLowerCase()).toBe('button');
    expect(screen.queryByTestId('phase-progress-tracker')).not.toBeInTheDocument();
  });

  it('R-02: a visited pill is clickable AND navigates in the (former) conversational entry', async () => {
    // A resumed draft that already has a team lands on 'propose' (furthest edge),
    // so the earlier 'recruit' step is VISITED and reachable. This is exactly the
    // former "conversational" entry — the old read-only <ol> made these pills
    // un-clickable; the unified nav must let a visited pill actually navigate.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-conv', name: 'Team', phase: 'propose', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1', label: 'Fetcher' }], edges: [], parallel_groups: [] }, activation: null,
    });
    render(<TeamCreation />, { wrapper: resumeWrapper });
    await screen.findByTestId('phase-nav');
    // We start on 'propose' (the resumed edge); 'recruit' is a visited, enabled pill.
    const proposeTab = screen.getByTestId('phase-progress-propose');
    expect(proposeTab.getAttribute('data-state')).toBe('current');
    const recruitTab = screen.getByTestId('phase-progress-recruit');
    expect(recruitTab.getAttribute('data-state')).toBe('done'); // behind the edge → visited+done
    expect(recruitTab).not.toBeDisabled();
    // Clicking the visited pill genuinely changes the active phase.
    fireEvent.click(recruitTab);
    await waitFor(() =>
      expect(screen.getByTestId('phase-progress-recruit').getAttribute('data-state')).toBe('current'),
    );
    expect(screen.getByTestId('phase-progress-propose').getAttribute('data-state')).not.toBe('current');
  });

  it('B5 regression: back-nav Đề xuất → Tuyển dụng with agents does NOT crash, and the flow diagram is NOT drawn at recruit', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-conv', name: 'Team', phase: 'recruit', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1', label: 'Fetcher' }], edges: [], parallel_groups: [] }, activation: null,
    });
    render(<TeamCreation />, { wrapper: resumeWrapper });
    // The resumed draft has agents → it lifts to 'propose'; clicking back to recruit must
    // render the recruit surface (no crash) — the workflow diagram belongs at orchestrate,
    // not recruit (root-cause of the recruit-render crash).
    await screen.findByTestId('phase-nav');
    fireEvent.click(screen.getByTestId('phase-progress-recruit'));
    expect(await screen.findByTestId('tc-team-name')).toBeInTheDocument(); // recruit rendered, no crash
    expect(screen.queryByTestId('team-building-canvas')).not.toBeInTheDocument(); // no diagram at recruit
  });

  it('R-11: renders an ask_user interview question as a bubble with answer chips', async () => {
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-conv', name: 'Team', phase: 'recruit', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [] },
      agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
    });
    // The chat stream calls onAskUser (terminal) instead of onDone.
    (api.teamChatStream as ReturnType<typeof vi.fn>).mockImplementation((_sid: string, _msg: string, h: {
      onAskUser?: (d: { question: string; options: string[]; turn_id: string }) => void;
    }) => {
      h.onAskUser?.({ question: 'Which wallet provider?', options: ['MoMo', 'ZaloPay'], turn_id: 't1' });
      return () => {};
    });
    render(<TeamCreation />, { wrapper: resumeWrapper });
    // The chat is a standing assistant reachable via the FAB; open it then send.
    fireEvent.click(await screen.findByTestId('chat-dock-fab'));
    await screen.findByTestId('chat-thread-input');
    await user.type(screen.getByTestId('chat-thread-input'), 'help me');
    await user.keyboard('{Enter}');
    // The question bubble + its choice chips render (data-driven affordance).
    await screen.findByTestId('ask-user-question');
    expect(screen.getByTestId('ask-user-question')).toHaveTextContent('Which wallet provider?');
    expect(screen.getByText('MoMo')).toBeInTheDocument();
    expect(screen.getByText('ZaloPay')).toBeInTheDocument();
  });

  it('R-13: phase-transition telemetry is tagged with the step-1 input type on enter', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-conv', name: 'Team', phase: 'propose', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
    });
    render(<TeamCreation />, { wrapper: resumeWrapper });
    await screen.findByTestId('phase-nav');
    // R-13: the funnel dimension is the step-1 input type on the `input_type` wire
    // field (the entry-mode fork rename has landed). A resumed draft with no local
    // form input defaults to 'text'.
    await waitFor(() =>
      expect(api.teamTelemetry).toHaveBeenCalledWith('sess-conv', expect.objectContaining({
        input_type: 'text', phase: 'propose', event: 'enter',
        elapsed_seconds: expect.any(Number),
      })),
    );
  });
});

// ─── Phase 5: structured-intake flag gating (spec teams-new-intake-mapping-layer) ──
// EXPLICIT flag-off/flag-on assertions: OFF (default / absent bit) must leave the
// established wizard byte-identical (no intake-step in the DOM); ON mounts the
// IntakePanel inside the recruit phase. The bit rides teamGet
// (intake_structured_enabled → intakeStructuredEnabled).
describe('TeamCreation — structured-intake flag gating', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  const RESUME_DETAIL = {
    session_id: 'sess-intake', name: 'Đội đối soát', phase: 'recruit', status: 'draft',
    analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
  };

  function intakeWrapper({ children }: { children: React.ReactNode }) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
          <MemoryRouter initialEntries={['/teams/new?session=sess-intake']}>{children}</MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  }

  it('flag OFF (absent bit) → the wizard renders WITHOUT the intake step', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({ ...RESUME_DETAIL });
    render(<TeamCreation />, { wrapper: intakeWrapper });

    // The recruit phase hydrates (analysis present) …
    await screen.findByTestId('analysis-section-business-rules');
    // … and the intake door does NOT exist — the established wizard is unchanged.
    expect(screen.queryByTestId('intake-step')).not.toBeInTheDocument();
    expect(api.getIntake).not.toHaveBeenCalled();
    expect(api.postIntake).not.toHaveBeenCalled();
  });

  it('flag ON → the IntakePanel mounts as the intake step in recruit', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...RESUME_DETAIL, intakeStructuredEnabled: true,
    });
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({ intake: null });
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      intake: { goal: 'reconcile' },
      mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } },
      readiness: { ok: true, issues: [] },
    });
    render(<TeamCreation />, { wrapper: intakeWrapper });

    const step = await screen.findByTestId('intake-step');
    expect(step).toBeInTheDocument();
    // The panel restore-first contract: GET /intake before any POST.
    await waitFor(() => expect(api.getIntake).toHaveBeenCalledWith('sess-intake'));
    await waitFor(() => expect(api.postIntake).toHaveBeenCalledTimes(1));
  });

  it('intake build clears proposeStale through the canonical TEAM_BUILT transition', async () => {
    const builtAgent = { id: 'a1', name: 'An Phuong', archetype: 'transform', mission: 'Filter rows', config_draft: {} };
    (api.teamGet as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({ ...RESUME_DETAIL, intakeStructuredEnabled: true })
      .mockResolvedValueOnce({
        ...RESUME_DETAIL,
        agents: [builtAgent],
        graph: { nodes: [{ id: 'a1', data: { label: 'An Phuong' } }], edges: [], parallel_groups: [] },
      })
      .mockResolvedValue({
        ...RESUME_DETAIL,
        agents: [builtAgent],
        graph: { nodes: [{ id: 'a1', data: { label: 'An Phuong' } }], edges: [], parallel_groups: [] },
      });
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({ intake: null });
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      intake: { goal: 'filter', transforms: [] },
      mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } },
      readiness: { ok: true, issues: [] },
    });
    (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mockResolvedValue({
      built: true,
      definition: { id: 'wf_1', steps: [] },
      readiness: { ok: true, issues: [] },
    });

    const user = userEvent.setup();
    render(<TeamCreation />, { wrapper: intakeWrapper });
    await user.click(await screen.findByTestId('intake-build'));

    await waitFor(() => expect(screen.getByTestId('phase-2-agents')).toBeInTheDocument());
    expect(screen.getByText('An Phuong')).toBeInTheDocument();
    expect(screen.queryByTestId('propose-stale-banner')).not.toBeInTheDocument();

    // Regression: after the first build has raised furthestPhase to propose, an
    // explicit back-nav + second build must still follow the user's intent and
    // return to propose. Background TEAM_BUILT events retain the no-yank policy.
    await user.click(screen.getByTestId('phase-progress-recruit'));
    await waitFor(() => expect(screen.getByTestId('phase-progress-recruit')).toHaveAttribute('data-state', 'current'));
    await user.click(await screen.findByTestId('intake-build'));
    await waitFor(() => expect(screen.getByTestId('phase-progress-propose')).toHaveAttribute('data-state', 'current'));
    expect(api.postIntakeConfirm).toHaveBeenCalledTimes(2);
  });

  it('R-16/T-13: a chat receipt naming intake_spec re-fetches the SHARED IntakePanel (no second editor)', async () => {
    // The atomic requirement-change tool commits intent + the executable intake
    // formula in one receipt; the chat stream surfaces it as draft_updated(fields
    // includes 'intake_spec') then done. The FE MUST NOT mint a new editor — it
    // bumps a remount token so the EXISTING shared IntakePanel re-runs its
    // restore-first GET /intake and shows the authoritative (changed) formula.
    // REVERT-FIX DETECTOR: drop the intakeRefreshVersion bump (or its key wiring)
    // and the panel never re-fetches → this assert goes red.
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...RESUME_DETAIL, intakeStructuredEnabled: true,
    });
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({ intake: null });
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      intake: { goal: 'reconcile' },
      mapped: { mapped: [], unmapped: [], readiness: { ok: true, issues: [] } },
      readiness: { ok: true, issues: [] },
    });
    // The chat turn returns the atomic receipt: intake_spec among changed fields.
    (api.teamChatStream as ReturnType<typeof vi.fn>).mockImplementation((_sid: string, _msg: string, h: {
      onDraftUpdated?: (fields: string[], version: number) => void;
      onDone?: (d: {
        reply: string; analysis_changed: boolean; suggested_replies: string[];
        clarifying_questions: string[]; mock: boolean; turn_id: string;
      }) => void;
    }) => {
      h.onDraftUpdated?.(['analysis', 'intake_spec', 'agent_specs'], 3);
      h.onDone?.({
        reply: 'Đã đồng bộ yêu cầu và công thức.', analysis_changed: true,
        suggested_replies: [], clarifying_questions: [], mock: false, turn_id: 't-req',
      });
      return () => {};
    });
    render(<TeamCreation />, { wrapper: intakeWrapper });
    await screen.findByTestId('intake-step');
    // Baseline: however many restore-first GETs the mount path issued (the panel
    // mount + the resume degrade-fold both call getIntake) — assert the DELTA.
    await waitFor(() => expect((api.getIntake as ReturnType<typeof vi.fn>).mock.calls.length).toBeGreaterThan(0));
    const callsBefore = (api.getIntake as ReturnType<typeof vi.fn>).mock.calls.length;
    // Drive one chat turn that commits the requirement change.
    fireEvent.click(await screen.findByTestId('chat-dock-fab'));
    await screen.findByTestId('chat-thread-input');
    await user.type(screen.getByTestId('chat-thread-input'), 'đổi điều kiện chênh lệch thành bằng 0');
    await user.keyboard('{Enter}');
    // The receipt bumped intakeRefreshVersion → the SHARED panel remounted and
    // re-ran its restore-first GET exactly once more (authoritative reload).
    await waitFor(() => expect(
      (api.getIntake as ReturnType<typeof vi.fn>).mock.calls.length,
    ).toBe(callsBefore + 1));
  });
});
