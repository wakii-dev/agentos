import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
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

// ─── Step-1 file-optional gate + Step-5 schedule editor (batch 2026-06-09) ────

describe('TeamCreation — step-1 OR-gate (file optional)', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  it('enables Analyze with a description only (no file), and sends no file', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-desc-only',
      analysis: { confidence: 0.8, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();

    const analyzeBtn = screen.getByRole('button', { name: 'Analyze' });
    // With both name + description empty the button is disabled.
    expect(analyzeBtn).toBeDisabled();

    // Type a team name + a description (NO file) → button enables.
    await user.type(screen.getByTestId('tc-team-name'), 'Desc Only Team');
    const textarea = document.querySelector('textarea') as HTMLTextAreaElement;
    await user.type(textarea, 'Đối soát hoá đơn theo cột A và cột B');
    await waitFor(() => expect(analyzeBtn).not.toBeDisabled());

    await user.click(analyzeBtn);
    await waitFor(() => expect(api.teamFromRequirement).toHaveBeenCalledTimes(1));
    // First arg (file) is null — analysis proceeds from the typed description.
    const call = (api.teamFromRequirement as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(call[0]).toBeNull();
    expect(call[1]).toBe('Đối soát hoá đơn theo cột A và cột B');
    expect(call[2]).toBe('Desc Only Team');
  });

  it('keeps Analyze disabled when both file AND description are empty', async () => {
    const user = userEvent.setup();
    renderWizardStart();
    const analyzeBtn = screen.getByRole('button', { name: 'Analyze' });
    // Name only, no file + no description → still blocked (need one input source).
    await user.type(screen.getByTestId('tc-team-name'), 'Name Only');
    expect(analyzeBtn).toBeDisabled();
  });
});

describe('TeamCreation — step-5 schedule editor + manual mode', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  function activateSessionWrapper(qc: QueryClient) {
    return function W({ children }: { children: React.ReactNode }) {
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-sched']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    };
  }

  function mockActivateSession() {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-sched',
      name: 'Đội lịch',
      phase: 'activate',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: null,
      formDraft: {},
    });
  }

  it('selecting Manual hides the schedule input and shows the manual hint; activate sends schedule_mode=manual', async () => {
    const user = userEvent.setup();
    mockActivateSession();
    (api.teamActivate as ReturnType<typeof vi.fn>).mockResolvedValue({
      workflow_id: 'wf_manual', schedule_mode: 'manual',
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<TeamCreation />, { wrapper: activateSessionWrapper(qc) });

    // Land on the activate form (auto by default → schedule input visible).
    await screen.findByTestId('activate-form');
    expect(screen.getByLabelText(/schedule \(natural language\)/i)).toBeInTheDocument();
    await user.type(screen.getByTestId('tc-workflow-name'), 'Manual WF');

    // Switch to Manual → schedule input disappears, manual hint appears.
    await user.click(screen.getByTestId('tc-schedule-mode-manual'));
    await waitFor(() => expect(screen.queryByTestId('tc-schedule-error')).not.toBeInTheDocument());
    expect(screen.getByTestId('tc-manual-mode-hint')).toBeInTheDocument();
    expect(screen.queryByLabelText(/schedule \(natural language\)/i)).not.toBeInTheDocument();

    // Submit — manual needs NO schedule. Confirm → activate with schedule_mode=manual.
    await user.click(screen.getByTestId('activate-submit'));
    await user.click(await screen.findByTestId('activate-confirm-yes'));
    await waitFor(() => expect(api.teamActivate).toHaveBeenCalledWith(
      'sess-sched',
      expect.objectContaining({ schedule_mode: 'manual' }),
    ));
    // Manual carries no schedule string.
    const body = (api.teamActivate as ReturnType<typeof vi.fn>).mock.calls[0][1];
    expect(body.schedule).toBeUndefined();
  });

  it('success card shows the schedule editor and saves via teamUpdateWorkflowSchedule (manual)', async () => {
    const user = userEvent.setup();
    mockActivateSession();
    (api.teamActivate as ReturnType<typeof vi.fn>).mockResolvedValue({
      workflow_id: 'wf_edit', next_run: '2026-06-10T08:00:00+07:00', schedule_mode: 'auto',
    });
    (api.teamUpdateWorkflowSchedule as ReturnType<typeof vi.fn>).mockResolvedValue({
      id: 's1', workflow_id: 'wf_edit', cron_expression: '', timezone: 'Asia/Ho_Chi_Minh',
      enabled: false, schedule_mode: 'manual',
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<TeamCreation />, { wrapper: activateSessionWrapper(qc) });

    // Activate in AUTO mode first.
    await screen.findByTestId('activate-form');
    await user.type(screen.getByTestId('tc-workflow-name'), 'Edit WF');
    await user.type(screen.getByLabelText(/schedule \(natural language\)/i), 'daily at 8am');
    await user.click(screen.getByTestId('activate-submit'));
    await user.click(await screen.findByTestId('activate-confirm-yes'));

    // Success card renders with the current mode + an edit button.
    await screen.findByTestId('activate-success');
    expect(screen.getByTestId('tc-current-schedule-mode')).toBeInTheDocument();

    // Open the inline editor, switch to Manual, save.
    await user.click(screen.getByTestId('tc-schedule-edit-button'));
    const editor = await screen.findByTestId('tc-schedule-editor');
    expect(editor).toBeInTheDocument();
    await user.click(screen.getByTestId('tc-schedule-mode-manual'));
    // Manual hint shows inside the editor.
    expect(screen.getByTestId('tc-schedule-edit-manual-hint')).toBeInTheDocument();
    await user.click(screen.getByTestId('tc-schedule-edit-save'));

    await waitFor(() => expect(api.teamUpdateWorkflowSchedule).toHaveBeenCalledWith(
      'wf_edit',
      expect.objectContaining({ schedule_mode: 'manual' }),
    ));
    // After saving, the editor closes and the success card reflects manual.
    await waitFor(() => expect(screen.queryByTestId('tc-schedule-editor')).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByTestId('tc-success-manual-hint')).toBeInTheDocument());
  });

  it('updates next_run immediately and invalidates every schedule projection after save', async () => {
    const user = userEvent.setup();
    mockActivateSession();
    (api.teamActivate as ReturnType<typeof vi.fn>).mockResolvedValue({
      workflow_id: 'wf_edit_auto', next_run: '2026-06-10T08:00:00+07:00', schedule_mode: 'auto',
    });
    (api.teamUpdateWorkflowSchedule as ReturnType<typeof vi.fn>).mockResolvedValue({
      id: 's1', workflow_id: 'wf_edit_auto', cron_expression: '0 9 * * *', timezone: 'Asia/Ho_Chi_Minh',
      enabled: true, schedule_mode: 'auto', next_run: '2026-06-10T09:00:00+07:00',
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(qc, 'invalidateQueries');
    render(<TeamCreation />, { wrapper: activateSessionWrapper(qc) });

    await screen.findByTestId('activate-form');
    await user.type(screen.getByTestId('tc-workflow-name'), 'Edit Auto WF');
    await user.type(screen.getByLabelText(/schedule \(natural language\)/i), 'daily at 8am');
    await user.click(screen.getByTestId('activate-submit'));
    await user.click(await screen.findByTestId('activate-confirm-yes'));
    await screen.findByText(/2026-06-10T08:00:00\+07:00/);

    await user.click(screen.getByTestId('tc-schedule-edit-button'));
    const input = await screen.findByTestId('tc-schedule-edit-input');
    await user.clear(input);
    await user.type(input, 'daily at 9am');
    await user.click(screen.getByTestId('tc-schedule-edit-save'));

    await screen.findByText(/2026-06-10T09:00:00\+07:00/);
    expect(screen.queryByText(/2026-06-10T08:00:00\+07:00/)).not.toBeInTheDocument();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['schedule', 'wf_edit_auto'] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['workflow', 'wf_edit_auto'] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['workflows'] });
  });

  it('resume: an activation with schedule_mode=manual renders the manual hint on the success card', async () => {
    // Regression (P2): teamGet must carry activation.schedule_mode through the mapper
    // so a draft activated in MANUAL mode renders the correct success card on
    // reload — not the default 'auto' (which would hide the manual hint).
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-sched',
      name: 'Đội lịch',
      phase: 'activate',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: { workflow_id: 'wf_resumed_manual', schedule_mode: 'manual' },
      formDraft: {},
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<TeamCreation />, { wrapper: activateSessionWrapper(qc) });

    // Success card renders because activationResult exists; manual mode → manual hint.
    await screen.findByTestId('activate-success');
    expect(screen.getByTestId('tc-success-manual-hint')).toBeInTheDocument();
  });
});
