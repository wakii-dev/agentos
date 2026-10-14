/**
 * Archetype legend tests (Neon orchestration diagram).
 *
 * The legend shows ONE swatch+label per DISTINCT archetype actually present in
 * the agents set, in canonical ARCHETYPE_COLOR order, with the swatch color
 * sourced from the SAME archetypeColorVar SoT the minimap + node borders use.
 *
 * @xyflow/react is mocked so <ReactFlow> renders its children (the legend Panel)
 * into the DOM; jsdom does not measure layout but DOES render the overlay markup.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, within } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import type { Node } from '@xyflow/react';
import enMessages from '@/i18n/en.json';
import { archetypeColorVar } from '@/components/neon-flow/statusVisual';

vi.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    __esModule: true,
    ReactFlow: (props: { nodes: Node[]; children?: React.ReactNode }) =>
      React.createElement('div', { 'data-testid': 'rf-mock' }, props.children),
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
    useNodesState: (initial: unknown[]) => {
      const [n, setN] = React.useState(initial);
      return [n, setN, vi.fn()];
    },
    useEdgesState: (initial: unknown[]) => {
      const [e, setE] = React.useState(initial);
      return [e, setE, vi.fn()];
    },
    applyNodeChanges: (_changes: unknown, nodes: unknown[]) => nodes,
    applyEdgeChanges: (_changes: unknown, edges: unknown[]) => edges,
    addEdge: (_c: unknown, edges: unknown[]) => edges,
    useReactFlow: () => ({ fitView: vi.fn(), getNodes: () => [], screenToFlowPosition: (p: { x: number; y: number }) => p }),
    getNodesBounds: () => ({ x: 0, y: 0, width: 400, height: 300 }),
    getViewportForBounds: () => ({ x: 0, y: 0, zoom: 1 }),
  };
});

import { NeonOrchestrationDiagram } from '@/components/neon-flow/NeonOrchestrationDiagram';

// fetch ×2, transform ×1, report ×1 → THREE distinct archetypes.
const agents = [
  { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải tờ khai' },
  { id: 'a2', name: 'An Phong', archetype: 'fetch', mission: 'Tải BI' },
  { id: 'a3', name: 'An Thu', archetype: 'transform', mission: 'Chuẩn hoá' },
  { id: 'a4', name: 'An Tín', archetype: 'report', mission: 'Báo cáo' },
];
const edges = [
  { source: 'a1', target: 'a3' },
  { source: 'a2', target: 'a3' },
  { source: 'a3', target: 'a4' },
];

function renderDiagram() {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <NeonOrchestrationDiagram
        agents={agents}
        orchestration={{ edges, parallel_groups: [] }}
        onNodeClick={() => {}}
      />
    </IntlProvider>,
  );
}

describe('Orchestration legend', () => {
  it('renders ONE item per DISTINCT present archetype', () => {
    const { getByTestId } = renderDiagram();
    const legend = getByTestId('neon-legend');
    const items = legend.querySelectorAll('.neon-legend__item');
    // fetch, transform, report → 3 (the two fetch agents collapse to one swatch).
    expect(items.length).toBe(3);
    const archetypes = Array.from(items).map((li) => li.getAttribute('data-archetype'));
    expect(new Set(archetypes)).toEqual(new Set(['fetch', 'transform', 'report']));
    // Canonical order: fetch comes before transform before report.
    expect(archetypes).toEqual(['fetch', 'transform', 'report']);
  });

  it('labels each item from team_creation.group.*', () => {
    const { getByTestId } = renderDiagram();
    const legend = getByTestId('neon-legend');
    const fetchItem = legend.querySelector('.neon-legend__item[data-archetype="fetch"]')!;
    expect(within(fetchItem as HTMLElement).getByText(enMessages['team_creation.group.fetch'])).toBeTruthy();
    const reportItem = legend.querySelector('.neon-legend__item[data-archetype="report"]')!;
    expect(within(reportItem as HTMLElement).getByText(enMessages['team_creation.group.report'])).toBeTruthy();
  });

  it('swatch background === archetypeColorVar(archetype) (shared SoT)', () => {
    const { getByTestId } = renderDiagram();
    const legend = getByTestId('neon-legend');
    for (const archetype of ['fetch', 'transform', 'report']) {
      const swatch = legend.querySelector(
        `.neon-legend__item[data-archetype="${archetype}"] .neon-legend__swatch`,
      ) as HTMLElement;
      expect(swatch).toBeTruthy();
      expect(swatch.style.background).toBe(archetypeColorVar(archetype));
    }
  });
});
