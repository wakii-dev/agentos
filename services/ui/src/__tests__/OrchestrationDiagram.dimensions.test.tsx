/**
 * Classic OrchestrationDiagram (TeamCreation) dimension-contract test.
 *
 * Closes the unguarded leg of the SAME blank-minimap defect class that the two
 * neon diagrams (NeonOrchestrationDiagram, NeonAgentWorkDAG) already have capture
 * tests for. The classic OrchestrationDiagramInner pins its node size via the
 * `style` object (ORCH_NODE_W × ORCH_NODE_H = 200 × 80); if `height` is ever
 * dropped again the MiniMap bounds go degenerate (blank) on first paint.
 *
 * jsdom does NOT measure layout, so we DO NOT assert rendered pixels. Instead we
 * mock @xyflow/react to CAPTURE the `nodes` prop handed to <ReactFlow> and assert
 * the dimension contract (style.width/height) + dagre same-rank non-overlap.
 *
 * This file mocks @xyflow/react at module scope; it is intentionally separate from
 * TeamCreation.test.tsx (whose full-page render relies on the REAL library) so the
 * hoisted mock cannot leak into those tests — the same isolation rationale used for
 * NeonOrchestrationDiagram.test.tsx and NeonAgentWorkDAG.dimensions.test.tsx.
 */
import { describe, it, expect, vi } from 'vitest';
import { render } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import type { Node } from '@xyflow/react';
import enMessages from '@/i18n/en.json';
import type { AgentData } from '@/pages-next/teamCreation/draftReducer';

// ── Capture the nodes prop passed to ReactFlow ───────────────────────────────
let capturedNodes: Node[] = [];

vi.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    __esModule: true,
    ReactFlow: (props: { nodes: Node[]; children?: React.ReactNode }) => {
      capturedNodes = props.nodes;
      return React.createElement('div', { 'data-testid': 'rf-mock' }, props.children);
    },
    ReactFlowProvider: ({ children }: { children: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
    Background: () => null,
    BackgroundVariant: { Dots: 'dots' },
    Controls: () => null,
    MiniMap: () => null,
    Panel: ({ children, ...rest }: { children: React.ReactNode }) =>
      React.createElement('div', rest, children),
    Handle: () => null,
    Position: { Top: 'top', Bottom: 'bottom', Left: 'left', Right: 'right' },
  };
});

// OrchestrationDiagramInner reads the archetype registry via useAgentTypes()
// (react-query → GET /archetypes). Stub the API so it resolves empty (the
// component falls back to the raw archetype id, which is all we need here).
vi.mock('@/lib/api', () => ({
  api: {
    getArchetypes: vi.fn(() => Promise.resolve([])),
  },
  // TeamCreation imports these value-enums at runtime — the mock must mirror them.
  AnalyzeStatus: { Analyzing: 'analyzing', Analyzed: 'analyzed', Failed: 'failed' },
  TeamStatus: { Draft: 'draft', Activated: 'activated', Deactivated: 'deactivated' },
}));

// Import AFTER the mocks are registered (vi.mock is hoisted, so this is safe).
import { OrchestrationDiagram } from '@/pages-next/TeamCreation';

// Must mirror the ORCH_NODE_W / ORCH_NODE_H constants in TeamCreation.tsx.
const NODE_W = 200;
const NODE_H = 80;

const agents: AgentData[] = [
  { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải tờ khai CQT', config_draft: {} },
  { id: 'a2', name: 'An Phong', archetype: 'fetch', mission: 'Tải dữ liệu BI', config_draft: {} },
  { id: 'a3', name: 'An Thu', archetype: 'transform', mission: 'Chuẩn hoá', config_draft: {} },
  { id: 'a4', name: 'An Tín', archetype: 'report', mission: 'Báo cáo', config_draft: {} },
];
// a1 & a2 are roots (same rank); a3 depends on both; a4 depends on a3.
const edges = [
  { source: 'a1', target: 'a3' },
  { source: 'a2', target: 'a3' },
  { source: 'a3', target: 'a4' },
];

// Chain a1->a2->a3 where a2 is a NON-member of the parallel group — exercises the
// whole-row de-overlap sweep in the shared layout helper for the classic view too.
const chainAgents: AgentData[] = [
  { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải', config_draft: {} },
  { id: 'a2', name: 'An Phong', archetype: 'transform', mission: 'Chuẩn hoá', config_draft: {} },
  { id: 'a3', name: 'An Tín', archetype: 'report', mission: 'Báo cáo', config_draft: {} },
];
const chainEdges = [
  { source: 'a1', target: 'a2' },
  { source: 'a2', target: 'a3' },
];

function renderWith(list: AgentData[], edgeList: typeof edges, parallelGroups: string[][]): Node[] {
  capturedNodes = [];
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <OrchestrationDiagram
          agents={list}
          orchestration={{ edges: edgeList, parallel_groups: parallelGroups }}
          onNodeClick={() => {}}
        />
      </IntlProvider>
    </QueryClientProvider>,
  );
  return capturedNodes;
}

function renderDiagram(parallelGroups: string[][] = []): Node[] {
  return renderWith(agents, edges, parallelGroups);
}

describe('OrchestrationDiagram (classic) — dimension contract', () => {
  it('(b-minimap) every node carries style.width 200 && style.height 80', () => {
    const nodes = renderDiagram();
    expect(nodes.length).toBe(agents.length);
    for (const n of nodes) {
      expect(n.style).toBeTruthy();
      expect(n.style?.width).toBe(NODE_W);
      expect(n.style?.height).toBe(NODE_H);
    }
  });

  it('(a-overlap) same-rank sibling positions are pairwise non-overlapping', () => {
    const nodes = renderDiagram();
    const byId = new Map(nodes.map((n) => [n.id, n.position]));
    // a1 & a2 share the root rank (same y); they must not overlap horizontally.
    const p1 = byId.get('a1')!;
    const p2 = byId.get('a2')!;
    expect(Math.abs(p1.x - p2.x) >= NODE_W || Math.abs(p1.y - p2.y) >= NODE_H).toBe(true);

    // General invariant: NO pair of nodes overlaps (separated on X or Y by ≥ size).
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i].position;
        const b = nodes[j].position;
        const dx = Math.abs(a.x - b.x);
        const dy = Math.abs(a.y - b.y);
        expect(dx >= NODE_W || dy >= NODE_H).toBe(true);
      }
    }
  });

  it('(a-overlap) a NON-member sharing a snapped group row is not overlapped (chain a1->a2->a3, group [a1,a3])', () => {
    // Snapping group [a1,a3] onto the midpoint rank lands the members on a2's row;
    // the whole-row de-overlap must keep a2 (non-member) from being collided into.
    const nodes = renderWith(chainAgents, chainEdges, [['a1', 'a3']]);
    expect(nodes.length).toBe(chainAgents.length);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i].position;
        const b = nodes[j].position;
        const dx = Math.abs(a.x - b.x);
        const dy = Math.abs(a.y - b.y);
        expect(dx >= NODE_W || dy >= NODE_H).toBe(true);
      }
    }
  });

  it('(c-parallel) parallel_groups places grouped nodes on the SAME rank (same y)', () => {
    const nodes = renderDiagram([['a1', 'a2']]);
    expect(nodes.length).toBe(agents.length);
    const byId = new Map(nodes.map((n) => [n.id, n.position]));
    const y1 = byId.get('a1')!.y;
    const y2 = byId.get('a2')!.y;
    expect(Math.abs(y1 - y2)).toBeLessThanOrEqual(NODE_H / 2);
    expect(Math.abs(byId.get('a1')!.x - byId.get('a2')!.x) >= NODE_W).toBe(true);
  });
});
