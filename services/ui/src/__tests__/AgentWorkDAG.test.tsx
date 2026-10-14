/**
 * Phase A2 — Agent DAG smoke tests.
 *
 * Asserts the DAG canvas renders all agent display names, PhaseHeader
 * collapse behaviour hides nodes, and click event surfaces the selected
 * agent. xyflow needs ReactFlowProvider (provided by the component itself)
 * and ResizeObserver (polyfilled in `setup.ts`).
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import viMessages from '@/i18n/vi.json';
import { AgentWorkDAG } from '@/components/RunDetail/AgentWorkDAG';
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

describe('AgentWorkDAG (Phase A2)', () => {
  it('renders all agent display names from fixture', () => {
    render(wrap(<AgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(screen.getByText('An Quang')).toBeInTheDocument();
    expect(screen.getByText('An Phong')).toBeInTheDocument();
    expect(screen.getByText('An Thu')).toBeInTheDocument();
  });

  it('renders one PhaseHeader per phase', () => {
    render(wrap(<AgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(screen.getByTestId('phase-header-p1')).toBeInTheDocument();
    expect(screen.getByTestId('phase-header-p2')).toBeInTheDocument();
  });

  it('collapses phase nodes when PhaseHeader is clicked', () => {
    render(wrap(<AgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />));
    expect(screen.queryByText('An Quang')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('phase-header-p1'));
    // After collapse, An Quang + An Phong nodes (phase p1) are hidden.
    expect(screen.queryByText('An Quang')).not.toBeInTheDocument();
    expect(screen.queryByText('An Phong')).not.toBeInTheDocument();
    // p2 node still visible.
    expect(screen.queryByText('An Thu')).toBeInTheDocument();
  });

  it('cross-domain run renders per-domain swimlane phases + nodes', () => {
    const crossDomain: AgentWorkResponse = {
      run_id: 'run_cd',
      workflow: { id: 'cross_domain.tax_bank.v1', display_name: 'Tax × Bank', version: '2.0.0' },
      status: 'succeeded',
      started_at: null,
      finished_at: null,
      domains: ['bank_reconciliation', 'tax_reconciliation'],
      phases: [
        { id: 'domain_bank_reconciliation', label_vi: 'bank_reconciliation',
          domain: 'bank_reconciliation', agent_ids: ['reconcile_bank_txn_v1'] },
        { id: 'domain_tax_reconciliation', label_vi: 'tax_reconciliation',
          domain: 'tax_reconciliation', agent_ids: ['reconcile_bi_cqt_v1'] },
      ],
      nodes: [
        { task_id: 'tax_step', agent_id: 'reconcile_bi_cqt_v1', display_name: 'An Hoa',
          kind: 'data_transform', capability: 'reconcile.bi_cqt', capability_label_vi: 'Đối soát',
          status: 'succeeded', role: 'contributor', domain: 'tax_reconciliation' },
        { task_id: 'bank_step', agent_id: 'reconcile_bank_txn_v1', display_name: 'An Binh',
          kind: 'data_transform', capability: 'reconcile.bank_txn', capability_label_vi: 'Đối soát NH',
          status: 'succeeded', role: 'contributor', domain: 'bank_reconciliation' },
      ],
      edges: [
        { from: 'tax_step', to: 'bank_step', type: 'cross_domain_handoff',
          from_domain: 'tax_reconciliation', to_domain: 'bank_reconciliation' },
      ],
      trust_signals: null,
    };
    render(wrap(<AgentWorkDAG data={crossDomain} onSelectAgent={vi.fn()} />));
    // Per-domain swimlane phase headers render.
    expect(screen.getByTestId('phase-header-domain_tax_reconciliation')).toBeInTheDocument();
    expect(screen.getByTestId('phase-header-domain_bank_reconciliation')).toBeInTheDocument();
    // Both domains' agents render.
    expect(screen.getByText('An Hoa')).toBeInTheDocument();
    expect(screen.getByText('An Binh')).toBeInTheDocument();
    // Cross-domain role badge surfaces.
    expect(screen.getAllByTestId('agent-role-contributor').length).toBeGreaterThan(0);
  });
});
