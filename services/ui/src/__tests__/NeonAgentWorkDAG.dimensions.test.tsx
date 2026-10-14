/**
 * NeonAgentWorkDAG dimension-contract test (analogue of the orchestration one).
 *
 * The RunDetail "Agent Work Graph" had a BLANK MiniMap by the same defect class:
 * its node objects carried no width/height hints, so React Flow's first-paint
 * bounding box was degenerate. We mock @xyflow/react to capture the `nodes` prop
 * and assert each node carries width/height/style === its NODE_W/NODE_H.
 *
 * Separate from NeonAgentWorkDAG.test.tsx (which renders the REAL library to check
 * node text + data-status) so this module-scope mock cannot leak into it.
 */
import { describe, it, expect, vi } from 'vitest';
import { render } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import type { Node } from '@xyflow/react';
import viMessages from '@/i18n/vi.json';
import type { AgentWorkResponse } from '@/types/agent-work';

let capturedNodes: Node[] = [];

vi.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    __esModule: true,
    ReactFlow: (props: { nodes: Node[] }) => {
      capturedNodes = props.nodes;
      return React.createElement('div', { 'data-testid': 'rf-mock' });
    },
    ReactFlowProvider: ({ children }: { children: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
    Background: () => null,
    BackgroundVariant: { Dots: 'dots' },
    Controls: () => null,
    MiniMap: () => null,
    Handle: () => null,
    Position: { Top: 'top', Bottom: 'bottom', Left: 'left', Right: 'right' },
  };
});

import { NeonAgentWorkDAG } from '@/components/neon-flow/NeonAgentWorkDAG';

// Must mirror the constants in NeonAgentWorkDAG.tsx.
const NODE_W = 240;
const NODE_H = 120;

const fixture: AgentWorkResponse = {
  run_id: 'run_test',
  workflow: { id: 'finance.tax.v2', display_name: 'Đối soát', version: '2.0.0' },
  status: 'running',
  started_at: null,
  finished_at: null,
  phases: [
    { id: 'p1', label_vi: 'Lấy dữ liệu', agent_ids: ['a_cqt', 'a_bi'] },
    { id: 'p2', label_vi: 'Chuẩn hoá', agent_ids: ['a_tf'] },
  ],
  nodes: [
    { task_id: 't1', agent_id: 'a_cqt', display_name: 'An Quang', kind: 'automation_browser', capability: 'fetch.cqt', capability_label_vi: 'CQT', status: 'succeeded', duration_ms: 1200 },
    { task_id: 't2', agent_id: 'a_bi', display_name: 'An Phong', kind: 'automation_browser', capability: 'fetch.bi', capability_label_vi: 'BI', status: 'succeeded' },
    { task_id: 't3', agent_id: 'a_tf', display_name: 'An Thu', kind: 'data_transform', capability: 'transform.cqt', capability_label_vi: 'Chuẩn hoá', status: 'running' },
  ],
  edges: [
    { from: 't1', to: 't3', type: 'control' },
    { from: 't2', to: 't3', type: 'control' },
  ],
  trust_signals: null,
};

describe('NeonAgentWorkDAG — dimension contract', () => {
  it('every node carries width 240 && height 120 && a matching style (non-degenerate minimap bounds)', () => {
    capturedNodes = [];
    render(
      <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
        <NeonAgentWorkDAG data={fixture} onSelectAgent={vi.fn()} />
      </IntlProvider>,
    );
    expect(capturedNodes.length).toBe(fixture.nodes.length);
    for (const n of capturedNodes) {
      expect(n.width).toBe(NODE_W);
      expect(n.height).toBe(NODE_H);
      expect(n.style).toBeTruthy();
      expect(n.style?.width).toBe(NODE_W);
      expect(n.style?.height).toBe(NODE_H);
    }
  });
});
