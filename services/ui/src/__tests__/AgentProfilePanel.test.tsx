import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock('react-router-dom', () => ({
  useNavigate: () => vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  api: {
    getAgentSpec: vi.fn(),
    updateAgentSpec: vi.fn(),
    teamPropose: vi.fn(),
    teamSpecEdit: vi.fn(),
    teamSpecEditApprove: vi.fn(),
    // AgentSpecForm + ToolPicker (mounted only on the non-degraded path) read these.
    listTools: vi.fn(() => Promise.resolve([])),
    getArchetypes: vi.fn(() => Promise.resolve([])),
    getBuilderKinds: vi.fn(() => Promise.resolve({
      op_kinds: ['merge', 'transform'], ac_kinds: ['output_schema'],
      step_types: ['fetch', 'transform'],
    })),
  },
}));

import { api } from '@/lib/api';
import { AgentProfilePanel } from '@/components/builder/AgentProfilePanel';
import { ApiError } from '@/lib/api-errors';
import type { AgentSpec } from '@/types/agent-spec';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const AGENT = {
  id: 'an_khoa',
  name: 'An Khoa',
  archetype: 'transform',
  mission: 'Merge and clean files',
  config_draft: {},
};

const SPEC: AgentSpec = {
  agent_id: 'an_khoa',
  name: 'An Khoa',
  archetype: 'transform',
  mission: 'Merge and clean files',
  inputs: [{ name: 'cqt_files', type: 'file[]', source: 'user' }],
  outputs: [{ name: 'cqt_clean', type: 'table' }],
  operations: [{ id: 'op_merge', kind: 'merge', input_ref: 'cqt_files' }],
  acceptance_criteria: [{ id: 'AC-1', kind: 'output_schema', expect: 'ok' }],
  version: 1,
};

function spec404(): ApiError {
  return new ApiError(404, 'Not Found', JSON.stringify({ detail: { error: 'SPEC_NOT_FOUND' } }));
}

describe('AgentProfilePanel — spec-missing degrade (R-1)', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('shows the friendly degrade state (not a dead error) when getAgentSpec 404s', async () => {
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockRejectedValue(spec404());
    const user = userEvent.setup();
    render(
      <AgentProfilePanel agent={AGENT} open onClose={() => {}} sessionId="sess-1" />,
      { wrapper },
    );

    // Switch to the Spec tab.
    await user.click(screen.getByTestId('agent-spec-tab'));

    // Friendly degrade block with the regenerate action — no dead load-error block.
    await waitFor(() => expect(screen.getByTestId('agent-spec-missing')).toBeInTheDocument());
    expect(screen.getByText('No spec has been generated for this teammate yet')).toBeInTheDocument();
    expect(screen.getByTestId('agent-spec-regenerate')).toBeInTheDocument();
    expect(screen.queryByTestId('agent-spec-load-error')).not.toBeInTheDocument();

    // The rest of the panel stays usable: both tabs remain navigable, so the user
    // can switch back to the profile (the panel is not stuck on a dead error).
    expect(screen.getByTestId('agent-profile-tab')).toBeInTheDocument();
    expect(screen.getByTestId('agent-spec-tab')).toBeInTheDocument();
  });

  it('regenerate calls teamPropose and re-fetches the now-present spec', async () => {
    // First fetch 404s, after regenerate the spec resolves.
    (api.getAgentSpec as ReturnType<typeof vi.fn>)
      .mockRejectedValueOnce(spec404())
      .mockResolvedValue(SPEC);
    (api.teamPropose as ReturnType<typeof vi.fn>).mockResolvedValue({
      agents: [{ ...AGENT, agent_spec: SPEC }], new_types_needed: [],
      orchestration: { nodes: [], edges: [] },
    });
    const user = userEvent.setup();
    render(
      <AgentProfilePanel agent={AGENT} open onClose={() => {}} sessionId="sess-1" />,
      { wrapper },
    );

    await user.click(screen.getByTestId('agent-spec-tab'));
    await waitFor(() => expect(screen.getByTestId('agent-spec-missing')).toBeInTheDocument());

    await user.click(screen.getByTestId('agent-spec-regenerate'));

    // teamPropose drives the BE ensure-and-attach spec backfill.
    await waitFor(() => expect(api.teamPropose).toHaveBeenCalledWith('sess-1'));
    // After regeneration the degrade state clears and the spec form renders.
    await waitFor(() => expect(screen.queryByTestId('agent-spec-missing')).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
  });

  it('renders the editable spec form (no degrade) when the spec exists', async () => {
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue(SPEC);
    const user = userEvent.setup();
    render(
      <AgentProfilePanel agent={AGENT} open onClose={() => {}} sessionId="sess-1" />,
      { wrapper },
    );
    await user.click(screen.getByTestId('agent-spec-tab'));
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.queryByTestId('agent-spec-missing')).not.toBeInTheDocument();
  });
});
