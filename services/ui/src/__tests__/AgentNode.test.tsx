/**
 * F2 — AgentNode unit coverage.
 * Verifies each status renders without crash and sets data-status attribute.
 * Note: Full visual rendering requires xyflow context which is limited in jsdom.
 */
import { describe, it, expect } from 'vitest';
import type { ComponentProps } from 'react';
import { render } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { IntlProvider } from 'react-intl';
import { AgentNode } from '@/components/RunDetail/AgentNode';
import type { AgentWorkNode, AgentStatus } from '@/types/agent-work';
import viMessages from '@/i18n/vi.json';

function makeNode(status: AgentStatus): AgentWorkNode {
  return {
    task_id: `t-${status}`,
    agent_id: 'automation_cqt_browser',
    display_name: 'An Quang',
    kind: 'automation_browser',
    capability: 'fetch.cqt',
    capability_label_vi: 'Đọc tờ khai CQT',
    status,
  };
}

function renderNode(node: AgentWorkNode, selected = false) {
  return render(
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <ReactFlowProvider>
        <AgentNode
          {...({ data: { node }, selected } as unknown as ComponentProps<typeof AgentNode>)}
        />
      </ReactFlowProvider>
    </IntlProvider>,
  );
}

const STATUSES: AgentStatus[] = ['pending', 'queued', 'running', 'succeeded', 'failed', 'skipped', 'cancelled'];

describe('AgentNode (F2)', () => {
  it.each(STATUSES)('status "%s" → renders with data-status attribute', (status) => {
    const { getByTestId } = renderNode(makeNode(status));
    const el = getByTestId(`agent-node-t-${status}`);
    expect(el).toHaveAttribute('data-status', status);
    // Component renders without crash
    expect(el).toBeInTheDocument();
  });

  it('selected node gets ring-2 class', () => {
    const { getByTestId } = renderNode(makeNode('running'), true);
    const el = getByTestId('agent-node-t-running');
    expect(el.className).toContain('ring-2');
  });

  it('unknown status renders without crash', () => {
    const node = { ...makeNode('pending'), status: 'weird' as AgentStatus, task_id: 't-weird' };
    const { getByTestId } = renderNode(node);
    const el = getByTestId('agent-node-t-weird');
    expect(el).toHaveAttribute('data-status', 'weird');
  });

  it('cross-domain node renders accountability role + domain badges', () => {
    const node: AgentWorkNode = {
      ...makeNode('succeeded'),
      task_id: 't-gov',
      role: 'accountable',
      domain: 'bank_reconciliation',
    };
    const { getByTestId } = renderNode(node);
    expect(getByTestId('agent-role-accountable')).toBeInTheDocument();
    expect(getByTestId('agent-domain-bank_reconciliation')).toBeInTheDocument();
  });

  it('single-domain node (no role/domain) omits the badges', () => {
    const { queryByTestId } = renderNode(makeNode('succeeded'));
    expect(queryByTestId('agent-role-contributor')).toBeNull();
  });
});
