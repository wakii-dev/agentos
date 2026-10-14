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

// ─── TeamCreation Tests ──────────────────────────────────────────────────────

describe('TeamCreation page', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  it('invalidates the [workflows] query after a successful activation', async () => {
    // fix/workflows-tenant-scope-and-invalidate: the newly-activated workflow is
    // a fresh tenant-scoped row; handleActivate must invalidate the cached
    // ['workflows'] list so /templates refreshes and shows it (global staleTime
    // would otherwise leave the list stale, missing the new workflow).
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-activate',
      name: 'Đối soát CQT',
      phase: 'activate',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: null,
    });
    (api.teamActivate as ReturnType<typeof vi.fn>).mockResolvedValue({
      workflow_id: 'wf_abc123', next_run: '2026-06-07T09:00:00+07:00',
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');
    function activateWrapper({ children }: { children: React.ReactNode }) {
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-activate']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }

    render(<TeamCreation />, { wrapper: activateWrapper });

    // Land on the activate phase. requestActivate gates the confirm modal on BOTH a
    // non-empty workflow name AND schedule (both are required-for-activation product
    // behavior), so fill BOTH required fields before submitting → confirm.
    const workflowNameInput = await screen.findByTestId('tc-workflow-name');
    await user.type(workflowNameInput, 'CQT reconciliation');
    // Specific label: the run-mode radio "Automatic (scheduled)" also matches
    // /schedule/i, so target the natural-language schedule input precisely.
    const scheduleInput = await screen.findByLabelText(/schedule \(natural language\)/i);
    await user.type(scheduleInput, 'daily at 9:00');
    await user.click(screen.getByTestId('activate-submit'));
    await user.click(await screen.findByTestId('activate-confirm-yes'));

    // The activation succeeded AND the workflows cache was invalidated.
    await waitFor(() => expect(api.teamActivate).toHaveBeenCalledWith('sess-activate', expect.objectContaining({ schedule: 'daily at 9:00' })));
    await waitFor(() => expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ['workflows'] }));
    await waitFor(() => expect(screen.getByTestId('activate-success')).toBeInTheDocument());
  });

  // ─── P2-B: front-door contract gate (POST /validate) surfaced in the activate UI ──
  // The activate gate enforces hard codes (COLUMN_NOT_IN_SAMPLE / NEEDS_SAMPLE_PREFLIGHT
  // / …); the checklist + activate button must show + honour them PROACTIVELY (not only
  // as a 422 after click). These tests prove the lock-step.

  function renderAtActivate(sessionId: string) {
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: sessionId,
      name: 'Đối soát CQT',
      phase: 'activate',
      status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] },
      activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={[`/teams/new?session=${sessionId}`]}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    return render(<TeamCreation />, { wrapper: w });
  }

  it('calls teamValidate once on entering activate and renders a blocking COLUMN_NOT_IN_SAMPLE issue + disables the activate button', async () => {
    // mockResolvedValueOnce: the override is consumed by the single on-entry call, then
    // reverts to the clean factory default — so the blocking shape never leaks into a
    // LATER test (clearAllMocks does not reset mock implementations).
    (api.teamValidate as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      ok: false,
      issues: [{ code: 'COLUMN_NOT_IN_SAMPLE', severity: 'error', where: 'step:filter:op:op_filter', message: 'Cột CL không có trong mẫu' }],
      blocking: [{ code: 'COLUMN_NOT_IN_SAMPLE', severity: 'error', where: 'step:filter:op:op_filter', message: 'Cột CL không có trong mẫu' }],
      counts: { total: 1, blocking: 1, by_code: { COLUMN_NOT_IN_SAMPLE: 1 } },
    });
    renderAtActivate('sess-validate-col');

    await screen.findByTestId('activate-form');
    // The gate was queried for THIS session (the lock-step source).
    await waitFor(() => expect(api.teamValidate).toHaveBeenCalledWith('sess-validate-col'));
    // The blocking issue is rendered in the checklist (not hidden until a 422 click).
    const block = await screen.findByTestId('activate-contract-blocked');
    expect(block).toBeInTheDocument();
    const issue = screen.getByTestId('activate-contract-issue-0');
    expect(issue).toHaveAttribute('data-code', 'COLUMN_NOT_IN_SAMPLE');
    // The activate button is disabled — the button matches the gate (no click→422).
    await waitFor(() => expect(screen.getByTestId('activate-submit')).toBeDisabled());
    // Validated exactly once on entry (idempotent — no per-render spam).
    expect(api.teamValidate).toHaveBeenCalledTimes(1);
  });

  it('renders a blocking NEEDS_SAMPLE_PREFLIGHT issue + disables activate', async () => {
    (api.teamValidate as ReturnType<typeof vi.fn>).mockResolvedValueOnce({
      ok: false,
      issues: [{ code: 'NEEDS_SAMPLE_PREFLIGHT', severity: 'error', where: 'definition', message: 'Cần chạy thử với mẫu' }],
      blocking: [{ code: 'NEEDS_SAMPLE_PREFLIGHT', severity: 'error', where: 'definition', message: 'Cần chạy thử với mẫu' }],
      counts: { total: 1, blocking: 1, by_code: { NEEDS_SAMPLE_PREFLIGHT: 1 } },
    });
    renderAtActivate('sess-validate-preflight');

    await screen.findByTestId('activate-form');
    const issue = await screen.findByTestId('activate-contract-issue-0');
    expect(issue).toHaveAttribute('data-code', 'NEEDS_SAMPLE_PREFLIGHT');
    await waitFor(() => expect(screen.getByTestId('activate-submit')).toBeDisabled());
  });

  it('does NOT block activate when the contract gate is clean', async () => {
    // The default mock returns {ok:true, blocking:[]} → no checklist block, button enabled.
    renderAtActivate('sess-validate-clean');
    await screen.findByTestId('activate-form');
    await waitFor(() => expect(api.teamValidate).toHaveBeenCalledWith('sess-validate-clean'));
    expect(screen.queryByTestId('activate-contract-blocked')).not.toBeInTheDocument();
    // The activate button is NOT disabled by the contract gate (publish gate is off here).
    expect(screen.getByTestId('activate-submit')).not.toBeDisabled();
  });

  it('re-validates on RE-ENTERING activate after a back-nav (no stale-blocking soft-lock)', async () => {
    // P2-B stale-revalidate guard: enter activate (BLOCKING), navigate BACK to fix the
    // chain, then RETURN to activate. The ref reset on exit means the second entry
    // re-validates against the now-clean state — the checklist clears + the button
    // re-enables (no stale blocking issue that the disabled button can never escape).
    const user = userEvent.setup();
    (api.teamValidate as ReturnType<typeof vi.fn>)
      // 1st entry: blocking (the unfixed chain).
      .mockResolvedValueOnce({
        ok: false,
        issues: [{ code: 'MISSING_OP_PARAM', severity: 'error', where: 'step:join', message: 'thiếu join key' }],
        blocking: [{ code: 'MISSING_OP_PARAM', severity: 'error', where: 'step:join', message: 'thiếu join key' }],
        counts: { total: 1, blocking: 1, by_code: { MISSING_OP_PARAM: 1 } },
      })
      // 2nd entry (after the user fixed it): clean.
      .mockResolvedValueOnce({ ok: true, issues: [], blocking: [], counts: { total: 0, blocking: 0, by_code: {} } });

    renderAtActivate('sess-validate-reentry');
    await screen.findByTestId('activate-form');
    // 1st entry blocks: the checklist shows the issue + the button is disabled.
    await screen.findByTestId('activate-contract-blocked');
    await waitFor(() => expect(screen.getByTestId('activate-submit')).toBeDisabled());
    expect(api.teamValidate).toHaveBeenCalledTimes(1);

    // Navigate BACK to an earlier phase (the orchestrate/graph phase) to "fix" the chain…
    await user.click(screen.getByRole('button', { name: /3\. Orchestrate/ }));
    await screen.findByTestId('phase-3-graph');

    // …then RETURN to activate via the pill. The ref reset on exit ⇒ a fresh validate.
    await user.click(screen.getByRole('button', { name: /5\. Go live/ }));
    await screen.findByTestId('activate-form');
    await waitFor(() => expect(api.teamValidate).toHaveBeenCalledTimes(2));
    // The stale block clears + the button re-enables (no soft-lock).
    await waitFor(() => expect(screen.queryByTestId('activate-contract-blocked')).not.toBeInTheDocument());
    expect(screen.getByTestId('activate-submit')).not.toBeDisabled();
  });

  // ─── State-machine idempotency (Task 2) ──────────────────────────────────────

  it('re-clicking Phân tích with the SAME file/desc/name is a no-op (no new session, no LLM)', async () => {
    // Task 2.1: the transient file state is not cleared after analyze, so the pill
    // round-trip back to recruit re-enables the button. Re-clicking with unchanged
    // inputs must NOT re-call teamFromRequirement (which would mint a NEW session
    // and orphan the proposal/graph/trial).
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-idem', analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    });
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [{ id: 'a1', name: 'Agent1', archetype: 'fetch', mission: 'm', config_draft: {} }],
      new_types_needed: [], orchestration: { nodes: [], edges: [] },
    });
    renderWizardStart();

    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team Idem');
    await user.click(screen.getByTestId('tc-analyze'));
    await waitFor(() => expect(api.teamFromRequirement).toHaveBeenCalledTimes(1));

    // Advance to propose, then jump BACK to recruit via the phase pill.
    await user.click(screen.getByRole('button', { name: /Next/ }));
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /1\. Recruit/ }));
    await waitFor(() => screen.getByTestId('tc-analyze'));

    // Re-click Phân tích with the SAME inputs → no-op.
    await user.click(screen.getByTestId('tc-analyze'));
    // Still exactly one call; the session_id is unchanged (no orphaning).
    expect(api.teamFromRequirement).toHaveBeenCalledTimes(1);
  });

  it('changing the description then Phân tích DOES re-analyze in place (same session, after confirm)', async () => {
    // Task 2.1: a genuine recruit-input change is a real re-analyze. It must call
    // teamFromRequirement again, passing the SAME session_id so the backend
    // overwrites the row in place (no orphaned session). A confirm gates the wipe.
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-re', analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();

    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team Re');
    await user.click(screen.getByTestId('tc-analyze'));
    await waitFor(() => expect(api.teamFromRequirement).toHaveBeenCalledTimes(1));

    // Change the description (a genuine input change), then re-analyze.
    const textarea = document.querySelector('textarea') as HTMLTextAreaElement;
    await user.type(textarea, 'now with more detail');
    await user.click(screen.getByTestId('tc-analyze'));

    await waitFor(() => expect(api.teamFromRequirement).toHaveBeenCalledTimes(2));
    expect(confirmSpy).toHaveBeenCalled();
    // 2nd call re-targets the SAME session row (4th arg = the existing session_id).
    // teams-unified-flow R-01: no entry-mode arg rides the create call anymore.
    expect(api.teamFromRequirement).toHaveBeenLastCalledWith(
      file, 'now with more detail', 'Team Re', 'sess-re',
    );
    confirmSpy.mockRestore();
  });

  it('re-entering propose with an unchanged analysis + Tiếp does NOT re-propose (cached)', async () => {
    // Task 2.2: PROPOSE hard-replaces agents+graph, so re-running the LLM would
    // discard directive edits. With agents present and the analysis unchanged,
    // "Tiếp" must just navigate to the cached proposal — no teamPropose call.
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-cached', name: 'Team', phase: 'propose', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-cached']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());

    // Jump back to recruit, then forward via "Tiếp" (the analysis-card Next button).
    await user.click(screen.getByRole('button', { name: /1\. Recruit/ }));
    await waitFor(() => screen.getByTestId('tc-analyze'));
    // The analysis card's Next button proposes; with a cached proposal it must NOT
    // call the LLM. Click it.
    const nextBtns = screen.getAllByRole('button', { name: /Next/ });
    await user.click(nextBtns[nextBtns.length - 1]);
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());
    // Agents preserved; no LLM round-trip.
    expect(api.teamPropose).not.toHaveBeenCalled();
    expect(screen.getByText('Fetcher')).toBeInTheDocument();
  });

  it('after a domain override, Tiếp DOES re-propose (proposeStale)', async () => {
    // Task 2.2: a domain override changes a propose input → proposeStale. The next
    // "Tiếp" must regenerate (call teamPropose), not silently reuse the old team.
    // W2 T-2.4: a stale re-propose over an EXISTING team now confirms first (it
    // discards manual edits + trial results, F-05) — accept the confirm here.
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-stale2', name: 'Team', phase: 'propose', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
    });
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [{ id: 'a2', name: 'Reproposed', archetype: 'fetch', mission: 'm2', config_draft: {} }],
      new_types_needed: [], orchestration: { nodes: [], edges: [] },
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-stale2']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => expect(screen.getByText('Suggested teammates')).toBeInTheDocument());

    // Back to recruit, override the domain (marks the proposal stale), then Tiếp.
    await user.click(screen.getByRole('button', { name: /1\. Recruit/ }));
    await waitFor(() => screen.getByTestId('tc-domain-edit'));
    await user.click(screen.getByTestId('tc-domain-edit'));
    await user.selectOptions(await screen.findByTestId('tc-domain-override'), 'hr');

    const nextBtns = screen.getAllByRole('button', { name: /Next/ });
    await user.click(nextBtns[nextBtns.length - 1]);
    await waitFor(() => expect(api.teamPropose).toHaveBeenCalledWith('sess-stale2'));
    expect(confirmSpy).toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it('backward pill on activate does NOT confirm when the form equals the persisted draft', async () => {
    // Task 2.3: the form_draft is debounce-persisted; a backward pill on an
    // already-saved form must NOT prompt. We hydrate a persisted form and jump back
    // without editing → no window.confirm.
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-nodiff', name: 'Team', phase: 'activate', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
      formDraft: { schedule: 'daily at 9', departments: '', notifyOn: [], supervisor: '', workflow_name: 'WF' },
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-nodiff']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => screen.getByTestId('activate-form'));

    // Jump back to recruit without touching the form → no spurious confirm.
    await user.click(screen.getByRole('button', { name: /1\. Recruit/ }));
    expect(confirmSpy).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it('backward pill on activate DOES confirm when there is a genuine unsaved live edit', async () => {
    // Task 2.3: an unsaved live edit (live form ≠ persisted snapshot) must prompt.
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-diff', name: 'Team', phase: 'activate', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
      formDraft: { schedule: '', departments: '', notifyOn: [], supervisor: '', workflow_name: '' },
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-diff']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => screen.getByTestId('activate-form'));

    // Make a live edit that diverges from the persisted (empty) draft.
    const supervisor = screen.getByLabelText(/supervisor/i);
    await user.type(supervisor, 'an.lead');

    await user.click(screen.getByRole('button', { name: /1\. Recruit/ }));
    expect(confirmSpy).toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it('renders the Department picker in step 1 (recruit), not in the activate step', async () => {
    // Task 5: Department moved to step 1. It must render in recruit even before
    // analyze (it is not an analyze precondition).
    (api.listDepartments as ReturnType<typeof vi.fn>).mockResolvedValue([
      { slug: 'finance', name: 'Finance' }, { slug: 'tax', name: 'Tax' },
    ]);
    renderWizardStart();
    // Department group is present in recruit (before any analyze).
    await waitFor(() => expect(screen.getByTestId('tc-dept-finance')).toBeInTheDocument(), { timeout: 3000 });
    expect(screen.getByTestId('tc-departments')).toBeInTheDocument();
    expect(screen.getByTestId('tc-dept-tax')).toBeInTheDocument();
    // The recruit upload zone (step-1 marker) is on screen alongside it.
    expect(screen.getByTestId('phase-1-upload')).toBeInTheDocument();
  });

  // ─── Domain override (Feature B) ─────────────────────────────────────────────

  it('shows the auto-detected domain with an Edit affordance (default = detected)', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-dom', analysis: { confidence: 0.87, requirements: [], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    // Auto-detected badge + Edit affordance shown; the select is not yet open.
    // F-08: the badge shows the catalog NAME ("Finance"), not the raw slug.
    await waitFor(() => expect(screen.getByText('Auto-detected: Finance')).toBeInTheDocument());
    expect(screen.getByTestId('tc-domain-edit')).toBeInTheDocument();
    expect(screen.queryByTestId('tc-domain-override')).not.toBeInTheDocument();
  });

  it('renders override options from listDomains() and the default selection is the detected domain', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-dom2', analysis: { confidence: 0.87, requirements: [], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => screen.getByTestId('tc-domain-edit'));

    await user.click(screen.getByTestId('tc-domain-edit'));
    const select = (await screen.findByTestId('tc-domain-override')) as HTMLSelectElement;
    // Options come from the mocked Domain SoT (active slugs only — no free text).
    const optionValues = Array.from(select.options).map((o) => o.value);
    expect(optionValues).toEqual(['finance', 'hr', 'tax']);
    // Default selection = the auto-detected domain.
    expect(select.value).toBe('finance');
  });

  it('overriding the domain dispatches the override and persists it via teamUpdateMeta', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-dom3', analysis: { confidence: 0.55, requirements: [], domain: 'finance', suggested_agents: [] },
    });
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => screen.getByTestId('tc-domain-edit'));

    await user.click(screen.getByTestId('tc-domain-edit'));
    const select = (await screen.findByTestId('tc-domain-override')) as HTMLSelectElement;
    await user.selectOptions(select, 'hr');

    // Persisted server-side (the SoT the activate flow reads) with the OVERRIDE slug.
    await waitFor(() => expect(api.teamUpdateMeta).toHaveBeenCalledWith('sess-dom3', { domain: 'hr' }));
    // Reducer updated → the badge now reflects the corrected domain, resolved to
    // its catalog NAME ("Human Resources") rather than the raw "hr" slug (F-08).
    await waitFor(() => expect(screen.getByText('Auto-detected: Human Resources')).toBeInTheDocument());
  });

  it('sends the OVERRIDDEN domain (not the detected one) — persisted before activate', async () => {
    // End-to-end (FE side): the override is persisted via teamUpdateMeta with the new
    // slug; the backend activate_flow prefers sess.domain_override over the analysis
    // domain (covered by the BE test). Here we assert the FE persists the override.
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-dom4',
      name: 'Team', phase: 'recruit', status: 'draft',
      analysis: { confidence: 0.6, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-dom4']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await waitFor(() => screen.getByTestId('tc-domain-edit'));
    await user.click(screen.getByTestId('tc-domain-edit'));
    await user.selectOptions(await screen.findByTestId('tc-domain-override'), 'tax');
    await waitFor(() => expect(api.teamUpdateMeta).toHaveBeenCalledWith('sess-dom4', { domain: 'tax' }));
  });
});
