/**
 * Phase A3 — RerunAgentModal smoke test.
 *
 * Verifies the modal renders agent name, requires a reason (≥3 chars), and
 * fires onConfirm with the typed reason when the user confirms.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { RerunAgentModal } from '@/components/RunDetail/RerunAgentModal';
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
  rerun_count: 0,
};

function wrap(ui: React.ReactNode) {
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      {ui}
    </IntlProvider>
  );
}

describe('RerunAgentModal (Phase A3)', () => {
  it('renders agent display name in the title', () => {
    render(wrap(
      <RerunAgentModal open agent={agent} onClose={vi.fn()} onConfirm={vi.fn()} />,
    ));
    expect(screen.getByText(/An Hoa/)).toBeInTheDocument();
  });

  it('confirm button stays disabled until reason ≥ 3 chars', () => {
    const onConfirm = vi.fn();
    render(wrap(
      <RerunAgentModal open agent={agent} onClose={vi.fn()} onConfirm={onConfirm} />,
    ));
    const btn = screen.getByTestId('rerun-confirm-btn');
    expect(btn).toBeDisabled();
    fireEvent.change(screen.getByTestId('rerun-reason-input'), { target: { value: 'ok' } });
    expect(btn).toBeDisabled();
    fireEvent.change(screen.getByTestId('rerun-reason-input'), { target: { value: 'manual retry' } });
    expect(btn).not.toBeDisabled();
    fireEvent.click(btn);
    expect(onConfirm).toHaveBeenCalledWith('manual retry');
  });

  it('returns null when no agent is provided', () => {
    const { container } = render(wrap(
      <RerunAgentModal open agent={null} onClose={vi.fn()} onConfirm={vi.fn()} />,
    ));
    expect(container).toBeEmptyDOMElement();
  });
});
