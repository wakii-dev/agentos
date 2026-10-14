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
import { ApiError } from '@/lib/api-errors';
import TeamCreation from '@/pages-next/TeamCreation';
import { renderWizardStart, busFrame, lastSSEOnMessage } from './teamCreationTestKit';

// ─── TeamCreation Tests ──────────────────────────────────────────────────────

describe('TeamCreation page', () => {
  beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

  it('renders Phase 1 upload zone', () => {
    renderWizardStart();
    expect(screen.getByText('Drag & drop a file here, or click to browse')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze' })).toBeInTheDocument();
  });

  it('shows analysis with confidence badge after mock upload', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-1',
      analysis: { confidence: 0.85, requirements: ['Req A'], domain: 'finance', suggested_agents: [] },
    });

    renderWizardStart();

    // Simulate file selection
    const file = new File(['test'], 'req.pdf', { type: 'application/pdf' });
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');

    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() => {
      expect(screen.getByText('Confidence: 85%')).toBeInTheDocument();
    });
    // F-08: the badge resolves the domain slug ("finance") to its catalog NAME
    // ("Finance"), no longer the raw slug.
    expect(screen.getByText('Auto-detected: Finance')).toBeInTheDocument();
  });

  it('badge renders the GROUNDED confidence, not the LLM self-score (UX-trust fix)', async () => {
    const user = userEvent.setup();
    // The uc10 pathology: the LLM self-reported a LOW confidence (0.2) on a faithful,
    // buildable extraction. The backend derives a GROUNDED headline (0.82) from the
    // actual result and surfaces it as `grounded_confidence`. The badge MUST read the
    // grounded value (82%, HIGH tier) — NOT the model's 20% gut-feel — and MUST NOT
    // show the "consider manual mode" recommendation.
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-grounded',
      analysis: {
        confidence: 0.82, // backend points `confidence` at the grounded number too
        grounded_confidence: 0.82,
        llm_self_confidence: 0.2,
        requirements: ['Req A'],
        domain: 'finance',
        suggested_agents: [],
      },
    });

    renderWizardStart();
    const file = new File(['test'], 'req.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() => {
      expect(screen.getByText('Confidence: 82%')).toBeInTheDocument();
    });
    // High tier (≥0.8), NOT red/low — and definitely not the 20% self-score.
    const badge = screen.getByTestId('confidence-badge');
    expect(badge).toHaveAttribute('data-tier', 'high');
    expect(screen.queryByText('Confidence: 20%')).not.toBeInTheDocument();
    // No spurious "go manual" recommendation on a grounded-high analysis.
    expect(screen.queryByText('Low confidence — consider manual mode')).not.toBeInTheDocument();
  });

  it('badge prefers grounded over a stale high `confidence` and recommends manual when grounded is thin', async () => {
    const user = userEvent.setup();
    // Inverse: the model was over-confident (confidence 0.9) but the extraction is
    // genuinely thin → grounded 0.3. The badge reads LOW and the manual-mode notice fires.
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-thin',
      analysis: {
        confidence: 0.3,
        grounded_confidence: 0.3,
        llm_self_confidence: 0.9,
        requirements: [],
        domain: 'unknown',
        suggested_agents: [],
      },
    });

    renderWizardStart();
    const file = new File(['test'], 'req.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));

    await waitFor(() => {
      expect(screen.getByText('Confidence: 30%')).toBeInTheDocument();
    });
    expect(screen.getByTestId('confidence-badge')).toHaveAttribute('data-tier', 'low');
    expect(screen.getByText('Low confidence — consider manual mode')).toBeInTheDocument();
  });

  it('streams a chat reply and surfaces suggested-reply chips (R-01/R-05 dock)', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-chat',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [] },
    });
    // Drive the SSE handlers synchronously: two deltas then done (no real transport).
    (api.teamChatStream as ReturnType<typeof vi.fn>).mockImplementation((_sid: string, _msg: string, h: {
      onDelta?: (t: string) => void;
      onDone?: (d: { reply: string; analysis_changed: boolean; suggested_replies: string[]; clarifying_questions: string[]; mock: boolean; turn_id: string }) => void;
    }) => {
      h.onDelta?.('Chào ');
      h.onDelta?.('bạn');
      h.onDone?.({ reply: 'Chào bạn', analysis_changed: false, suggested_replies: ['Thêm agent'], clarifying_questions: [], mock: false, turn_id: 'trn_1' });
      return () => {};
    });

    renderWizardStart();
    const file = new File(['x'], 'req.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => expect(screen.getByText('Confidence: 90%')).toBeInTheDocument());

    // The chat is reachable in every phase via the corner-drawer FAB (R-12). teams-unified-
    // flow R-11: on a FRESH authoring session the assistant auto-opens once (a preference),
    // so the FAB may already be gone — open it only if it's still showing. The thread input
    // is usable either way (F-03ui).
    const fab = screen.queryByTestId('chat-dock-fab');
    if (fab) await user.click(fab);
    await user.type(screen.getByTestId('chat-thread-input'), 'Xin chào');
    await user.click(screen.getByTestId('chat-thread-send'));

    await waitFor(() => expect(screen.getByText('Chào bạn')).toBeInTheDocument());
    expect(api.teamChatStream).toHaveBeenCalledWith('sess-chat', 'Xin chào', expect.any(Object));
    // done.suggested_replies → click-to-send chip rendered.
    expect(screen.getByText('Thêm agent')).toBeInTheDocument();
  });

  // ─── W2 T-2.1: trial renders row-by-row from SSE progress ────────────────────
  it('renders the trial table progressively from SSE progress events (T-2.1)', async () => {
    const user = userEvent.setup();
    // Resume into a draft that already has a team so we can land on the trial phase.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-trial-sse', name: 'Team', phase: 'trial', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [
        { id: 'ag-1', name: 'An Một', archetype: 'fetch', mission: 'm1', config_draft: {} },
        { id: 'ag-2', name: 'An Hai', archetype: 'report', mission: 'm2', config_draft: {} },
      ],
      graph: { nodes: [{ id: 'ag-1' }, { id: 'ag-2' }], edges: [], parallel_groups: [] },
      activation: null,
    });
    // Hold the POST /trial promise open so the LIVE table (not the final one) shows.
    let resolveTrial!: (v: { results: unknown[] }) => void;
    (api.teamTrial as ReturnType<typeof vi.fn>).mockReturnValue(
      new Promise((res) => { resolveTrial = res; }),
    );
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-trial-sse']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('trial-run-button');
    await user.click(screen.getByTestId('trial-run-button'));

    const onMessage = lastSSEOnMessage();
    expect(onMessage).toBeDefined();
    // Drive the SSE topic with REAL envelope-shaped frames:
    // phase_start → per-agent progress → (no complete yet).
    onMessage!(busFrame('phase_start', { phase: 'trial', session_id: 'sess-trial-sse' }));
    onMessage!(busFrame('progress', { phase: 'trial', agent_id: 'ag-1', status: 'pass' }));
    // The live table now shows the FIRST agent BEFORE POST /trial resolves.
    await waitFor(() => expect(screen.getByTestId('trial-live-row-ag-1')).toBeInTheDocument());
    expect(screen.getByText('An Một')).toBeInTheDocument();
    expect(screen.queryByTestId('trial-live-row-ag-2')).not.toBeInTheDocument();
    // Second agent flips live.
    onMessage!(busFrame('progress', { phase: 'trial', agent_id: 'ag-2', status: 'warning' }));
    await waitFor(() => expect(screen.getByTestId('trial-live-row-ag-2')).toBeInTheDocument());

    // Final results replace the live view once the POST resolves.
    resolveTrial({ results: [{ agent_name: 'An Một', status: 'pass', duration_ms: 12, output_summary: 'ok' }] });
    await waitFor(() => expect(screen.getByTestId('trial-results')).toBeInTheDocument());
  });

  // ─── W2 T-2.1: determinate propose checklist during the compose await ────────
  it('shows the 3-step propose checklist while composing (T-2.1)', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-checklist',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    });
    let resolvePropose!: (v: unknown) => void;
    (api.teamPropose as ReturnType<typeof vi.fn>).mockReturnValue(
      new Promise((res) => { resolvePropose = res; }),
    );
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => expect(screen.getByText('Confidence: 90%')).toBeInTheDocument());

    // Click the analysis-card Next (propose) — the checklist appears while awaiting.
    const nextBtns = screen.getAllByRole('button', { name: /Next/ });
    await user.click(nextBtns[nextBtns.length - 1]);
    await waitFor(() => expect(screen.getByTestId('propose-checklist')).toBeInTheDocument());
    expect(screen.getByTestId('propose-checklist-step-0')).toBeInTheDocument();
    expect(screen.getByText('Reading the requirement')).toBeInTheDocument();

    // Resolve so the await settles and the checklist clears.
    resolvePropose({ agents: [{ id: 'a1', name: 'A', archetype: 'fetch', mission: 'm', config_draft: {} }], new_types_needed: [], orchestration: { nodes: [], edges: [] } });
    await waitFor(() => expect(screen.queryByTestId('propose-checklist')).not.toBeInTheDocument());
  });

  // ─── teams-unified-flow R-01/R-03: analyze does NOT auto-fire propose ─────────
  // The entry-mode fork (and its conversational deterministic auto-propose) was
  // dropped — the unified step-1 just analyzes; the user advances via the step nav or
  // the IntakePanel build. (FE2 re-arms a deterministic auto-propose for the chat
  // assistant flow via the kept one-shot machinery; this asserts the default path.)
  it('analyze does NOT auto-fire propose in the unified flow', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-wiz',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
    });
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [], new_types_needed: [], orchestration: { nodes: [], edges: [] },
    });

    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => expect(screen.getByText('Confidence: 90%')).toBeInTheDocument());

    // The user must advance explicitly — propose must NOT have auto-fired.
    expect(api.teamPropose).not.toHaveBeenCalled();
  });

  // ─── W2 T-2.3: diff-highlight badge + footer after a chat refine ─────────────
  it('marks the analysis "Edited" + shows the updated footer after a chat change (T-2.3)', async () => {
    const user = userEvent.setup();
    (api.teamFromRequirement as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-diff',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [], clarification_needed: [] },
    });
    // The refetch after an analysis-changing turn returns the new analysis.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-diff', name: 'My Team', phase: 'recruit', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R changed'], domain: 'finance', suggested_agents: [] },
      agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
    });
    (api.teamChatStream as ReturnType<typeof vi.fn>).mockImplementation((_sid: string, _msg: string, h: {
      onDraftUpdated?: (fields: string[], version: number) => void;
      onDone?: (d: { reply: string; analysis_changed: boolean; suggested_replies: string[]; clarifying_questions: string[]; mock: boolean; turn_id: string }) => void;
    }) => {
      h.onDraftUpdated?.(['analysis'], 2);
      h.onDone?.({ reply: 'Đã đổi', analysis_changed: true, suggested_replies: [], clarifying_questions: [], mock: false, turn_id: 'trn_x' });
      return () => {};
    });
    renderWizardStart();
    const file = new File(['x'], 'r.pdf', { type: 'application/pdf' });
    await user.upload(document.querySelector('input[type="file"]') as HTMLInputElement, file);
    await user.type(screen.getByTestId('tc-team-name'), 'My Team');
    await user.click(screen.getByRole('button', { name: 'Analyze' }));
    await waitFor(() => expect(screen.getByText('Confidence: 90%')).toBeInTheDocument());

    // R-12: open the corner chat drawer before driving the thread. R-11: a fresh authoring
    // session auto-opens the assistant once, so the FAB may already be gone — open it only
    // if still present.
    const fab = screen.queryByTestId('chat-dock-fab');
    if (fab) await user.click(fab);
    await user.type(screen.getByTestId('chat-thread-input'), 'đổi quy tắc');
    await user.click(screen.getByTestId('chat-thread-send'));

    // The "Edited" badge appears on the analysis card + the click-to-scroll footer.
    await waitFor(() => expect(screen.getByTestId('analysis-changed-badge')).toBeInTheDocument());
    expect(screen.getByTestId('analysis-updated-footer')).toBeInTheDocument();
  });

  // ─── W2 T-2.5: furthest-phase nav — forward jump to a reached phase ──────────
  it('lets the pills jump FORWARD to a previously reached phase; unreached stays locked (T-2.5)', async () => {
    const user = userEvent.setup();
    // Resume into trial → furthestPhase = trial; activate was never reached.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-nav-fwd', name: 'Team', phase: 'trial', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-nav-fwd']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('trial-run-button');

    // Activate (never reached) is locked.
    expect(screen.getByRole('button', { name: /5\. Go live/ })).toBeDisabled();
    // Go back to propose, then jump FORWARD to trial again via the pill.
    await user.click(screen.getByRole('button', { name: /2\. Propose/ }));
    await screen.findByTestId('phase-2-agents');
    expect(screen.getByRole('button', { name: /4\. Trial/ })).toBeEnabled();
    await user.click(screen.getByRole('button', { name: /4\. Trial/ }));
    await screen.findByTestId('trial-run-button');
  });

  // ─── W2 T-2.5/AC-5.4: forward jump still passes the teach gate ───────────────
  it('blocks a forward pill jump past propose while a recording agent is untaught (AC-5.4)', async () => {
    const user = userEvent.setup();
    // Resume into trial with an UNTAUGHT browser-recording fetch agent (no
    // recording_id) — the user goes back to propose, then tries to jump forward.
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-nav-gate', name: 'Team', phase: 'trial', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{
        id: 'ag-rec', name: 'An Ghi', archetype: 'fetch', mission: 'm',
        config_draft: {},
        agent_spec: {
          agent_id: 'ag-rec', name: 'An Ghi', archetype: 'fetch', mission: 'm',
          inputs: [], outputs: [], acceptance_criteria: [], version: 1,
          operations: [{ id: 'op_0', kind: 'fetch', params: { source: 'recording' } }],
        },
      }],
      graph: { nodes: [{ id: 'ag-rec' }], edges: [], parallel_groups: [] }, activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-nav-gate']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('trial-run-button');
    await user.click(screen.getByRole('button', { name: /2\. Propose/ }));
    await screen.findByTestId('phase-2-agents');

    // Forward jump to trial is gated: stays on propose (teach gate, AC-5.4).
    await user.click(screen.getByRole('button', { name: /4\. Trial/ }));
    expect(screen.queryByTestId('trial-run-button')).not.toBeInTheDocument();
    expect(screen.getByTestId('phase-2-agents')).toBeInTheDocument();
  });

  // ─── W2 / AC-5.1 + R-12: chat is a collapsible corner drawer, present in all
  //     phases, default COLLAPSED in wizard mode so the work area gets full width ──
  it('keeps the chat reachable on the propose phase via a FAB, default collapsed (AC-5.1/R-12)', async () => {
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-dock', name: 'Team', phase: 'propose', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [{ id: 'a1', name: 'Fetcher', archetype: 'fetch', mission: 'm', config_draft: {} }],
      graph: { nodes: [{ id: 'a1' }], edges: [], parallel_groups: [] }, activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-dock']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('phase-2-agents');

    // R-12: wizard mode starts COLLAPSED — only the floating launcher (FAB) shows;
    // the drawer is hidden (no thread input occupying the page, no width competition).
    expect(screen.getByTestId('chat-dock-fab')).toBeInTheDocument();
    expect(screen.getByTestId('chat-dock')).toHaveAttribute('data-open', 'false');
    expect(screen.queryByTestId('chat-thread-input')).not.toBeInTheDocument();

    // Opening the FAB reveals the bounded corner drawer with its phase-aware hint +
    // input; the launcher disappears (the drawer's own close button takes over).
    await user.click(screen.getByTestId('chat-dock-fab'));
    expect(screen.getByTestId('chat-dock')).toHaveAttribute('data-open', 'true');
    expect(screen.getByTestId('chat-dock-phase-hint')).toBeInTheDocument();
    expect(screen.getByTestId('chat-thread-input')).toBeInTheDocument();
    expect(screen.queryByTestId('chat-dock-fab')).not.toBeInTheDocument();

    // Collapsing hides the thread again and brings the FAB back.
    await user.click(screen.getByTestId('chat-dock-toggle'));
    expect(screen.queryByTestId('chat-thread-input')).not.toBeInTheDocument();
    expect(screen.getByTestId('chat-dock-fab')).toBeInTheDocument();
  });

  // ─── W2 / AC-4.1: cross-tab draft_updated applies the fresh analysis live ────
  it('applies a cross-tab analysis change from a draft_updated bus frame (AC-4.1)', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({
        session_id: 'sess-xtab', name: 'Team', phase: 'recruit', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['Original requirement'], domain: 'finance', suggested_agents: [] },
        agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
      })
      .mockResolvedValue({
        session_id: 'sess-xtab', name: 'Team', phase: 'recruit', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['Changed from another tab'], domain: 'finance', suggested_agents: [] },
        agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
      });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-xtab']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByText(/Original requirement/);

    const onMessage = lastSSEOnMessage();
    expect(onMessage).toBeDefined();
    // A refine in ANOTHER tab fans out draft_updated naming the analysis field.
    onMessage!(busFrame('draft_updated', { fields: ['analysis'], version: 3 }));
    await waitFor(() => expect(screen.getByText(/Changed from another tab/)).toBeInTheDocument());
  });

  // ─── Fix C: empty→non-empty out-of-band build advances recruit→propose ────────
  it('advances recruit→propose when a draft_updated build makes the roster non-empty (Fix C TEAM_BUILT)', async () => {
    (api.teamGet as ReturnType<typeof vi.fn>)
      // Initial resume: on recruit with NO agents yet (chat build_team not run).
      .mockResolvedValueOnce({
        session_id: 'sess-built', name: 'Team', phase: 'recruit', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
        agents: [], graph: { nodes: [], edges: [], parallel_groups: [] }, activation: null,
      })
      // The soft-reload AFTER draft_updated returns the freshly-built roster.
      .mockResolvedValue({
        session_id: 'sess-built', name: 'Team', phase: 'recruit', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
        agents: [{ id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'm', config_draft: {} }],
        graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [], parallel_groups: [] }, activation: null,
      });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-built']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    // Lands on recruit (analysis only, no agents).
    await screen.findByText('Confidence: 90%');

    const onMessage = lastSSEOnMessage();
    expect(onMessage).toBeDefined();
    // The chat build_team tool (another path) just made the roster empty→non-empty.
    // Canonical changed_fields the write door emits (R-12) — the FE branches only on
    // 'analysis', everything else soft-reloads the authoritative agents/graph.
    onMessage!(busFrame('draft_updated', { fields: ['team_proposal', 'current_graph', 'agent_specs', 'trial_status'], version: 2 }));
    // TEAM_BUILT lands the agents AND advances to propose so the đề xuất surfaces.
    await waitFor(() => expect(screen.getByTestId('phase-2-agents')).toBeInTheDocument());
    expect(screen.getByText('An Quang')).toBeInTheDocument();
  });

  // ─── Fix C: a draft_updated on an ALREADY-built team must NOT yank the phase ───
  it('does NOT yank phase when a draft_updated edits an already-built team (cross-tab graph edit)', async () => {
    // Resume already on PROPOSE with agents — a cross-tab graph edit arrives. The
    // guard (empty→non-empty + phase==='recruit') must fall through to a plain RELOAD;
    // the user must stay on whatever phase they were viewing (no yank back/forward).
    (api.teamGet as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({
        session_id: 'sess-noyank', name: 'Team', phase: 'orchestrate', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
        agents: [{ id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'm', config_draft: {} }],
        graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [], parallel_groups: [] }, activation: null,
      })
      .mockResolvedValue({
        session_id: 'sess-noyank', name: 'Team', phase: 'orchestrate', status: 'draft',
        analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
        // Renamed via a cross-tab edit; still non-empty (an already-built team).
        agents: [{ id: 'a1', name: 'An Quang (edited)', archetype: 'fetch', mission: 'm', config_draft: {} }],
        graph: { nodes: [{ id: 'a1', label: 'A1' }], edges: [], parallel_groups: [] }, activation: null,
      });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-noyank']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    // Resumes on the orchestrate phase (graph view), NOT propose.
    await screen.findByTestId('phase-3-graph');

    const onMessage = lastSSEOnMessage();
    expect(onMessage).toBeDefined();
    // A cross-tab graph edit fans out draft_updated (canonical changed_fields) — the
    // team is ALREADY built.
    onMessage!(busFrame('draft_updated', { fields: ['current_graph', 'agent_specs', 'team_proposal', 'trial_status'], version: 5 }));
    // The edit applies (RELOAD), but the phase is NOT yanked back to propose.
    await waitFor(() => expect(api.teamGet).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId('phase-3-graph')).toBeInTheDocument();
    expect(screen.queryByTestId('phase-2-agents')).not.toBeInTheDocument();
  });

  // ─── R-08/R-09: parallel/sequential run-mode control + friendly GRAPH_INVALID ───
  it('R-08: orchestrate run-mode control switches a sequential team to parallel (writes EDGES)', async () => {
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-runmode', name: 'Team', phase: 'orchestrate', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [
        { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'm', config_draft: {} },
        { id: 'a2', name: 'An Lan', archetype: 'transform', mission: 'm', config_draft: {} },
      ],
      // A sequential chain a1->a2: the control reads 'sequential' as current.
      graph: { nodes: [{ id: 'a1', label: 'A1' }, { id: 'a2', label: 'A2' }], edges: [{ source: 'a1', target: 'a2' }], parallel_groups: [] },
      activation: null,
    });
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-runmode']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('phase-3-graph');

    const control = await screen.findByTestId('run-mode-control');
    expect(control).toHaveAttribute('data-current-mode', 'sequential');

    // Choose "parallel" → the control writes EDGES (removes the a1->a2 edge); no add_edge.
    // (The diagram may fire its own mount-seed ops first, so find the run-mode batch by its
    // remove_edge content rather than asserting a fixed call index.)
    await user.click(screen.getByTestId('run-mode-parallel'));
    await waitFor(() => {
      const calls = (api.teamGraphOperations as ReturnType<typeof vi.fn>).mock.calls;
      const removeBatch = calls.map((c) => c[1]).find(
        (ops: Array<{ type: string }>) => ops.some((o) => o.type === 'remove_edge'),
      );
      expect(removeBatch).toEqual([{ type: 'remove_edge', source: 'a1', target: 'a2' }]);
    });
  });

  it('R-09: a GRAPH_INVALID refusal surfaces a friendly reason, not a raw error', async () => {
    const user = userEvent.setup();
    (api.teamGet as ReturnType<typeof vi.fn>).mockResolvedValue({
      session_id: 'sess-runmode-bad', name: 'Team', phase: 'orchestrate', status: 'draft',
      analysis: { confidence: 0.9, requirements: ['R'], domain: 'finance', suggested_agents: [] },
      agents: [
        { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'm', config_draft: {} },
        { id: 'a2', name: 'An Lan', archetype: 'transform', mission: 'm', config_draft: {} },
      ],
      graph: { nodes: [{ id: 'a1', label: 'A1' }, { id: 'a2', label: 'A2' }], edges: [{ source: 'a1', target: 'a2' }], parallel_groups: [] },
      activation: null,
    });
    // The backend refuses making a gate-guarded step parallel (R-09 barrier-ancestor).
    // mockRejectedValue (not Once): the diagram's mount-seed op also calls this and would
    // otherwise consume a single Once — its failure is swallowed (.catch), and the run-mode
    // click's failure is the one the friendly banner surfaces.
    (api.teamGraphOperations as ReturnType<typeof vi.fn>).mockRejectedValue(
      new ApiError(422, 'Unprocessable Entity', JSON.stringify({ error: 'GRAPH_INVALID', validation_errors: ['gate G must precede C'] })),
    );
    function w({ children }: { children: React.ReactNode }) {
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      return (
        <QueryClientProvider client={qc}>
          <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
            <MemoryRouter initialEntries={['/teams/new?session=sess-runmode-bad']}>{children}</MemoryRouter>
          </IntlProvider>
        </QueryClientProvider>
      );
    }
    render(<TeamCreation />, { wrapper: w });
    await screen.findByTestId('phase-3-graph');

    await user.click(screen.getByTestId('run-mode-parallel'));
    // The friendly GateNotice-style banner appears (not a thrown/raw 500).
    const banner = await screen.findByTestId('run-mode-graph-invalid');
    expect(banner).toBeInTheDocument();
    expect(banner).toHaveTextContent('gate G must precede C');
    // Restore the resolving default (mockRejectedValue persists past clearAllMocks).
    (api.teamGraphOperations as ReturnType<typeof vi.fn>).mockResolvedValue({
      applied: [], current_graph: { nodes: [], edges: [], parallel_groups: [] },
    });
  });
});
