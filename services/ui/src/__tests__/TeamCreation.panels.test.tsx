import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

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
import { DirectivePanel } from '@/components/builder/DirectivePanel';
import { AgentProfilePanel } from '@/components/builder/AgentProfilePanel';
import { wrapper } from './teamCreationTestKit';

// ─── DirectivePanel Tests ────────────────────────────────────────────────────

describe('DirectivePanel', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('renders textarea and send button', () => {
    render(
      <DirectivePanel sessionId="s1" currentGraph={{ nodes: [], edges: [] }} onApplied={() => {}} onUndone={() => {}} />,
      { wrapper },
    );
    expect(screen.getByPlaceholderText(/Directive/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument();
  });

  it('shows suggestion chips after directive response', async () => {
    const user = userEvent.setup();
    (api.teamDirective as ReturnType<typeof vi.fn>).mockResolvedValue({
      directive_id: 'd1',
      interpretation: 'Move step',
      operations: [],
      changes: [{ type: 'reorder', description: 'Moved approval before report' }],
      preview_graph: { nodes: [], edges: [] },
      validation_errors: [],
      suggestions: ['Add monitoring', 'Remove redundant step'],
    });

    render(
      <DirectivePanel sessionId="s1" currentGraph={{ nodes: [], edges: [] }} onApplied={() => {}} onUndone={() => {}} />,
      { wrapper },
    );

    const textarea = screen.getByPlaceholderText(/Directive/);
    await user.type(textarea, 'move approval');
    await user.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => {
      expect(screen.getByText('Add monitoring')).toBeInTheDocument();
      expect(screen.getByText('Remove redundant step')).toBeInTheDocument();
    });
    expect(screen.getByText('Move step')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Approve/ })).toBeInTheDocument();
  });
});

// ─── AgentProfilePanel Tests ─────────────────────────────────────────────────

describe('AgentProfilePanel', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  const mockAgent = { id: 'a1', name: 'TestAgent', archetype: 'analyst', mission: 'Analyze data', config_draft: { key: 'val' }, delegation_level: 2 };

  it('opens on agent data and closes on Esc', async () => {
    const onClose = vi.fn();
    render(
      <AgentProfilePanel agent={mockAgent} open={true} onClose={onClose} sessionId="s1" />,
      { wrapper },
    );

    expect(screen.getByText('TestAgent')).toBeInTheDocument();
    // archetype 'analyst' maps to group.transform → "Team Processing" in en.json
    // Just verify the agent name is shown and the panel is open
    expect(screen.getByTestId('agent-profile-panel')).toBeInTheDocument();

    // Press Escape to close (Sheet handles this via Radix)
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => {
      expect(onClose).toHaveBeenCalled();
    });
  });

  it('shows Mission and Configuration sections', () => {
    render(
      <AgentProfilePanel agent={mockAgent} open={true} onClose={() => {}} sessionId="s1" />,
      { wrapper },
    );

    // Section headings rendered via i18n keys agent_profile.section.mission / agent_profile.section.config.
    // T-3.3: the config dump now sits behind a "Technical details" disclosure.
    expect(screen.getByText('Mission')).toBeInTheDocument();
    expect(screen.getByText('Technical details')).toBeInTheDocument();
    // Mission text is shown
    expect(screen.getByText('Analyze data')).toBeInTheDocument();
  });

  it('prefers the loaded spec mission over the stale card mission (one current mission)', async () => {
    // The card carries an OLD mission; the freshly fetched spec carries the new one.
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({
      agent_id: 'a1', name: 'TestAgent', archetype: 'analyst',
      mission: 'Analyze data v2 (updated)',
      inputs: [], outputs: [], operations: [], acceptance_criteria: [], version: 2,
    });
    render(
      <AgentProfilePanel agent={mockAgent} open={true} onClose={() => {}} sessionId="s1" />,
      { wrapper },
    );
    // Once the spec loads, the new mission wins and the stale one is gone.
    await waitFor(() => expect(screen.getByText('Analyze data v2 (updated)')).toBeInTheDocument());
    expect(screen.queryByText('Analyze data')).not.toBeInTheDocument();
  });

  it('refreshes the team card (onTeamChanged) after a normal spec-edit save', async () => {
    const user = userEvent.setup();
    const onTeamChanged = vi.fn();
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({
      agent_id: 'a1', name: 'TestAgent', archetype: 'analyst', mission: 'Analyze data',
      inputs: [], outputs: [], operations: [], acceptance_criteria: [], version: 1,
    });
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({
      spec: {
        agent_id: 'a1', name: 'TestAgent', archetype: 'analyst', mission: 'Analyze data',
        inputs: [], outputs: [], operations: [], acceptance_criteria: [], version: 2,
      },
      version: 2,
    });

    render(
      <AgentProfilePanel agent={mockAgent} open={true} onClose={() => {}} sessionId="s1" onTeamChanged={onTeamChanged} />,
      { wrapper },
    );

    // Jump to the Spec (Đặc tả) tab where the editable form lives.
    await user.click(screen.getByTestId('agent-spec-tab'));
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    await user.click(screen.getByTestId('spec-save'));

    // After a successful save the propose-view card is told to refresh.
    await waitFor(() => expect(onTeamChanged).toHaveBeenCalled());
  });
});
