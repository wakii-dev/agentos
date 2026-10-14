/**
 * NeonAgentWorkDAG smoke tests — mirrors AgentWorkDAG coverage on the neon
 * variant: renders agent names, phase headers, maps status to data-status,
 * and surfaces the selected agent on click. xyflow needs ResizeObserver
 * (polyfilled in setup.ts) + ReactFlowProvider (provided by the component).
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { NeonAgentWorkDAG } from '@/components/neon-flow';
import type { AgentWorkResponse } from '@/types/agent-work';

const fixture: AgentWorkResponse = {
  run_id: 'run_test',
  workflow: { id: 'finance.tax_reconciliation.v2', display_name: 'Đối soát thuế CQT vs BI', version: '2.0.0' },
  status: 'running',
  started_at: null,
  finished_at: null,
  phases: [
    { id: 'p1', label_vi: 'Lấy dữ liệu', agent_ids: ['automation_cqt_browser', 'automation_bi_browser'] },
    { id: 'p2', label_vi: 'Chuẩn hoá', agent_ids: ['transform_cqt_v1'] },
  ],
  nodes: [
    {
      task_id: 't1', agent_id: 'automation_cqt_browser', display_name: 'An Quang',
      kind: 'automation_browser', capability: 'fetch.cqt', capability_label_vi: 'Đọc tờ khai CQT',
      status: 'succeeded', duration_ms: 1200,
    },
    {
      task_id: 't2', agent_id: 'automation_bi_browser', display_name: 'An Phong',
      kind: 'automation_browser', capability: 'fetch.bi', capability_label_vi: 'Đọc dữ liệu BI',
      status: 'succeeded',
    },
    {
      task_id: 't3', agent_id: 'transform_cqt_v1', display_name: 'An Thu',
      kind: 'data_transform', capability: 'transform.cqt', capability_label_vi: 'Chuẩn hoá tờ khai CQT',
      status: 'running',
    },
  ],
  edges: [
    { from: 't1', to: 't3', type: 'control' },
    { from: 't2', to: 't3', type: 'control' },
  ],
  trust_signals: null,
};

function wrap(ui: React.ReactNode) {
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      {ui}
    </IntlProvider>
  );
}

describe('NeonAgentWorkDAG', () => {
  it('renders all agent display names', () => {
    render(wrap(<NeonAgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(screen.getByText('An Quang')).toBeInTheDocument();
    expect(screen.getByText('An Phong')).toBeInTheDocument();
    expect(screen.getByText('An Thu')).toBeInTheDocument();
  });

  it('reflects runtime status via data-status (drives neon glow)', () => {
    render(wrap(<NeonAgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(document.querySelector('[data-testid="neon-agent-t1"]')).toHaveAttribute(
      'data-status',
      'succeeded',
    );
    expect(document.querySelector('[data-testid="neon-agent-t3"]')).toHaveAttribute(
      'data-status',
      'running',
    );
  });

  it('renders one PhaseHeader per phase', () => {
    render(wrap(<NeonAgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(screen.getByTestId('phase-header-p1')).toBeInTheDocument();
    expect(screen.getByTestId('phase-header-p2')).toBeInTheDocument();
  });

  it('surfaces the selected agent on node click', () => {
    const onSelect = vi.fn();
    render(wrap(<NeonAgentWorkDAG data={fixture} onSelectAgent={onSelect} />));
    fireEvent.click(screen.getByText('An Quang'));
    expect(onSelect).toHaveBeenCalledWith('t1', expect.objectContaining({ task_id: 't1' }));
  });
});
