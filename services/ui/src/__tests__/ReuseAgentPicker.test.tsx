import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { listReusableAgents: vi.fn() },
}));

import { api } from '@/lib/api';
import { ReuseAgentPicker } from '@/components/builder/ReuseAgentPicker';
import type { ReusableAgent } from '@/lib/api';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

function mkAgent(over: Partial<ReusableAgent> & { reuse_id: string; source_workflow: { id: string; name: string } }): ReusableAgent {
  return {
    display_name: 'An X', archetype: 'fetch', mission: 'm', op_count: 2,
    has_recording: true, recording_id: 'rec_1',
    agent_spec: { agent_id: 'x', name: 'An X', archetype: 'fetch', mission: '', inputs: [], outputs: [], operations: [{ id: 'op', kind: 'fetch', params: {} }], acceptance_criteria: [], version: 1 } as ReusableAgent['agent_spec'],
    ...over,
  };
}

const okResp = (agents: ReusableAgent[], enabled = true) => ({ enabled, scope: 'tenant', agents });

describe('ReuseAgentPicker', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('fetches eagerly on mount (to learn the enabled flag before opening)', async () => {
    (api.listReusableAgents as ReturnType<typeof vi.fn>).mockResolvedValue(okResp([]));
    render(<ReuseAgentPicker archetype="fetch" onSelect={vi.fn()} />, { wrapper });
    await waitFor(() => expect(api.listReusableAgents).toHaveBeenCalledWith('fetch'));
    expect(screen.getByTestId('reuse-agent-trigger')).toBeInTheDocument();
  });

  it('hides the picker entirely when the feature is disabled (enabled:false)', async () => {
    (api.listReusableAgents as ReturnType<typeof vi.fn>).mockResolvedValue(okResp([], false));
    const { container } = render(<ReuseAgentPicker archetype="fetch" onSelect={vi.fn()} />, { wrapper });
    await waitFor(() => expect(api.listReusableAgents).toHaveBeenCalled());
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it('renders nothing when disabled prop is set (and does not fetch)', () => {
    const { container } = render(<ReuseAgentPicker archetype="fetch" onSelect={vi.fn()} disabled />, { wrapper });
    expect(container).toBeEmptyDOMElement();
    expect(api.listReusableAgents).not.toHaveBeenCalled();
  });

  it('shows the empty state when no candidates match', async () => {
    (api.listReusableAgents as ReturnType<typeof vi.fn>).mockResolvedValue(okResp([]));
    const user = userEvent.setup();
    render(<ReuseAgentPicker archetype="fetch" onSelect={vi.fn()} />, { wrapper });
    await waitFor(() => expect(api.listReusableAgents).toHaveBeenCalled());
    await user.click(screen.getByTestId('reuse-agent-trigger'));
    expect(await screen.findByTestId('reuse-agent-empty')).toBeInTheDocument();
  });

  it('groups candidates by workflow: one row per workflow with an agent count', async () => {
    (api.listReusableAgents as ReturnType<typeof vi.fn>).mockResolvedValue(okResp([
      mkAgent({ reuse_id: 'wf_a::a1', display_name: 'An Phết', source_workflow: { id: 'wf_a', name: 'Đối soát CQT' } }),
      mkAgent({ reuse_id: 'wf_a::a2', display_name: 'An Tải', source_workflow: { id: 'wf_a', name: 'Đối soát CQT' } }),
      mkAgent({ reuse_id: 'wf_b::b1', display_name: 'An Khác', source_workflow: { id: 'wf_b', name: 'BI Report' } }),
    ]));
    const user = userEvent.setup();
    render(<ReuseAgentPicker archetype="fetch" onSelect={vi.fn()} />, { wrapper });
    await waitFor(() => expect(api.listReusableAgents).toHaveBeenCalled());
    await user.click(screen.getByTestId('reuse-agent-trigger'));
    const rows = await screen.findAllByTestId('reuse-workflow-row');
    expect(rows).toHaveLength(2); // 2 distinct workflows (wf_a groups 2 agents)
    expect(rows[0]).toHaveTextContent('Đối soát CQT');
    expect(rows[0]).toHaveTextContent('2 agents');
    expect(rows[1]).toHaveTextContent('BI Report');
    expect(rows[1]).toHaveTextContent('1 agent');
  });
});
