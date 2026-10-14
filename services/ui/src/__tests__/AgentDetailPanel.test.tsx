/**
 * F2 — AgentDetailPanel unit coverage (backlog §6 F2).
 *
 * Covers: null agent → renders nothing; identity + overview render; tab
 * switch to Input shows the empty-state; rerun button fires onRerun for a
 * terminal agent and is disabled for a non-terminal one; Esc closes the panel.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { AgentDetailPanel } from '@/components/RunDetail/AgentDetailPanel';
import type { AgentWorkNode } from '@/types/agent-work';

const agent: AgentWorkNode = {
  task_id: 'reconcile',
  agent_id: 'reconcile_bi_cqt_v1',
  display_name: 'An Hoa',
  kind: 'data_transform',
  capability: 'reconcile.bi_cqt',
  capability_label_vi: 'Đối soát BI vs CQT',
  status: 'failed',
  error: 'amount_mismatch',
  rerun_count: 1,
};

function wrap(ui: React.ReactNode) {
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      {ui}
    </IntlProvider>
  );
}

describe('AgentDetailPanel (F2)', () => {
  it('renders nothing when no agent is provided', () => {
    const { container } = render(
      wrap(<AgentDetailPanel open agent={null} onClose={vi.fn()} />),
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('renders identity + overview, and switches to the Input tab', async () => {
    const user = userEvent.setup();
    render(wrap(<AgentDetailPanel open agent={agent} onClose={vi.fn()} onRerun={vi.fn()} />));

    // display_name appears both in the title heading and the overview row,
    // so target the heading specifically.
    expect(screen.getByRole('heading', { name: 'An Hoa' })).toBeInTheDocument();
    // overview tab is default → error block visible.
    expect(screen.getByText('amount_mismatch')).toBeInTheDocument();

    // Radix Tabs activate on focus+click — userEvent drives the real events.
    await user.click(screen.getByRole('tab', { name: 'Input' }));
    expect(await screen.findByText('Chưa có dữ liệu đầu vào.')).toBeInTheDocument();
  });

  it('rerun button fires onRerun for a failed (terminal) agent', () => {
    const onRerun = vi.fn();
    render(wrap(<AgentDetailPanel open agent={agent} onClose={vi.fn()} onRerun={onRerun} />));

    const btn = screen.getByTestId('rerun-agent-btn');
    expect(btn).not.toBeDisabled();
    fireEvent.click(btn);
    expect(onRerun).toHaveBeenCalledWith(agent);
  });

  it('disables rerun for a non-terminal (pending) agent', () => {
    render(
      wrap(
        <AgentDetailPanel
          open
          agent={{ ...agent, status: 'pending' }}
          onClose={vi.fn()}
          onRerun={vi.fn()}
        />,
      ),
    );
    expect(screen.getByTestId('rerun-agent-btn')).toBeDisabled();
  });

  it('Escape key closes the panel', () => {
    const onClose = vi.fn();
    render(wrap(<AgentDetailPanel open agent={agent} onClose={onClose} onRerun={vi.fn()} />));
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalled();
  });
});
