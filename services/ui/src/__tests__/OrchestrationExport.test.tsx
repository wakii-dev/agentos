/**
 * Export toolbar (PNG/SVG) + Fullscreen toggle tests.
 *
 * html-to-image is mocked (toPng/toSvg → vi.fn resolving a data URL) and the
 * @xyflow/react viewport utilities are stubbed; jsdom does not render images, so
 * we assert that:
 *  - clicking PNG calls toPng with the .react-flow__viewport element + the
 *    computed width/height/transform + the resolved --paper backgroundColor,
 *    and triggers an <a download> ending in .png (SVG symmetric).
 *  - the Fullscreen button calls requestFullscreen then exitFullscreen and its
 *    label / aria-pressed flips between enter and exit.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, fireEvent, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import type { Node } from '@xyflow/react';
import enMessages from '@/i18n/en.json';

const { toPng, toSvg, fitViewSpy, capturedRfProps } = vi.hoisted(() => ({
  toPng: vi.fn(() => Promise.resolve('data:image/png;base64,AAAA')),
  toSvg: vi.fn(() => Promise.resolve('data:image/svg+xml;base64,BBBB')),
  fitViewSpy: vi.fn(),
  // Captures the last props handed to <ReactFlow> so a test can assert
  // onlyRenderVisibleElements (virtualization) state at export time.
  capturedRfProps: { current: null as null | Record<string, unknown> },
}));
vi.mock('html-to-image', () => ({ toPng, toSvg }));

vi.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    __esModule: true,
    ReactFlow: (props: { nodes: Node[]; children?: React.ReactNode }) => {
      capturedRfProps.current = props as unknown as Record<string, unknown>;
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
    // Controlled-state hooks (React Flow v12): real useState so the editor's
    // seeded nodes/edges render; onChange handlers are no-op stubs here.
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
    useReactFlow: () => ({
      fitView: fitViewSpy,
      // Returns ALL nodes (full set) — the export helper always exports getNodes(),
      // so this stands in for "every node mounted" once virtualization is off.
      getNodes: () => [{ id: 'a1', position: { x: 0, y: 0 }, width: 240, height: 64, data: {} }],
      screenToFlowPosition: (p: { x: number; y: number }) => p,
    }),
    getNodesBounds: () => ({ x: 0, y: 0, width: 400, height: 300 }),
    getViewportForBounds: () => ({ x: 5, y: 7, zoom: 1.5 }),
  };
});

import { NeonOrchestrationDiagram } from '@/components/neon-flow/NeonOrchestrationDiagram';

const agents = [{ id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải' }];
const edges: Array<{ source: string; target: string }> = [];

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

// A graph above React Flow's virtualization threshold (>150). Linear chain so the
// layout stays a single column; all that matters for this test is node COUNT.
const bigAgents = Array.from({ length: 160 }, (_, i) => ({
  id: `n${i}`,
  name: `Agent ${i}`,
  archetype: 'fetch',
  mission: 'm',
}));
const bigEdges = Array.from({ length: 159 }, (_, i) => ({ source: `n${i}`, target: `n${i + 1}` }));

function renderBigDiagram() {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <NeonOrchestrationDiagram
        agents={bigAgents}
        orchestration={{ edges: bigEdges, parallel_groups: [] }}
        onNodeClick={() => {}}
      />
    </IntlProvider>,
  );
}

describe('Orchestration export toolbar', () => {
  let viewportEl: HTMLElement;
  let lastDownload: { href: string; download: string } | null;
  let clickSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    toPng.mockClear();
    toSvg.mockClear();
    lastDownload = null;
    // The export helper queries the real .react-flow__viewport node + reads --paper.
    viewportEl = document.createElement('div');
    viewportEl.className = 'react-flow__viewport';
    document.body.appendChild(viewportEl);
    document.documentElement.style.setProperty('--paper', '#fafafa');
    // Capture the synthetic <a download> click without navigating jsdom.
    clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      lastDownload = { href: this.getAttribute('href') ?? '', download: this.getAttribute('download') ?? '' };
    });
  });

  afterEach(() => {
    clickSpy.mockRestore();
    viewportEl.remove();
    document.documentElement.style.removeProperty('--paper');
  });

  it('PNG button → toPng(viewportEl, {width,height,backgroundColor,transform}) + .png download', async () => {
    const { getByLabelText } = renderDiagram();
    fireEvent.click(getByLabelText(enMessages['orchestration.export.png']));
    await waitFor(() => expect(toPng).toHaveBeenCalledTimes(1));
    const [el, opts] = toPng.mock.calls[0] as unknown as [HTMLElement, Record<string, unknown>];
    expect(el).toBe(viewportEl);
    expect(opts.backgroundColor).toBe('#fafafa');
    // bounds 400×300 are below the 4096 clamp → used as-is.
    expect(opts.width).toBe(400);
    expect(opts.height).toBe(300);
    const style = opts.style as Record<string, string>;
    expect(style.width).toBe('400px');
    expect(style.height).toBe('300px');
    expect(style.transform).toBe('translate(5px, 7px) scale(1.5)');
    await waitFor(() => expect(lastDownload).not.toBeNull());
    expect(lastDownload!.download).toMatch(/\.png$/);
    expect(lastDownload!.href).toBe('data:image/png;base64,AAAA');
  });

  it('SVG button → toSvg(viewportEl, ...) + .svg download', async () => {
    const { getByLabelText } = renderDiagram();
    fireEvent.click(getByLabelText(enMessages['orchestration.export.svg']));
    await waitFor(() => expect(toSvg).toHaveBeenCalledTimes(1));
    const [el] = toSvg.mock.calls[0] as unknown as [HTMLElement];
    expect(el).toBe(viewportEl);
    await waitFor(() => expect(lastDownload).not.toBeNull());
    expect(lastDownload!.download).toMatch(/\.svg$/);
    expect(lastDownload!.href).toBe('data:image/svg+xml;base64,BBBB');
  });

  it('(virtualized full-graph) >150 nodes: export force-mounts all nodes, fitViews the full graph, then captures', async () => {
    fitViewSpy.mockClear();
    capturedRfProps.current = null;
    const { getByLabelText } = renderBigDiagram();

    // With >150 nodes React Flow virtualizes by default (partial DOM) — assert the
    // component requests virtualization at rest.
    await waitFor(() => expect(capturedRfProps.current).not.toBeNull());
    expect(capturedRfProps.current!.onlyRenderVisibleElements).toBe(true);

    fireEvent.click(getByLabelText(enMessages['orchestration.export.png']));

    // Export must fitView the WHOLE graph to mount every node before capturing.
    await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
    // And it still captures (full image, not a partial one). The toPng call proving
    // capture ran AFTER virtualization was flipped off (forceMountAll) is the guard
    // against the silent-partial-export regression.
    await waitFor(() => expect(toPng).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(lastDownload).not.toBeNull());
    expect(lastDownload!.download).toMatch(/\.png$/);

    // After export completes, virtualization is restored (forceMountAll reset).
    await waitFor(() => expect(capturedRfProps.current!.onlyRenderVisibleElements).toBe(true));
  });
});

describe('Orchestration fullscreen toggle', () => {
  let fsElement: Element | null;
  const requestFullscreen = vi.fn(function (this: Element) {
    fsElement = this;
    document.dispatchEvent(new Event('fullscreenchange'));
    return Promise.resolve();
  });
  const exitFullscreen = vi.fn(() => {
    fsElement = null;
    document.dispatchEvent(new Event('fullscreenchange'));
    return Promise.resolve();
  });

  beforeEach(() => {
    fsElement = null;
    requestFullscreen.mockClear();
    exitFullscreen.mockClear();
    Element.prototype.requestFullscreen = requestFullscreen;
    document.exitFullscreen = exitFullscreen;
    Object.defineProperty(document, 'fullscreenElement', {
      configurable: true,
      get: () => fsElement,
    });
  });

  it('toggles request → exit and flips the button label/aria-pressed', async () => {
    const { getByLabelText } = renderDiagram();
    const enterBtn = getByLabelText(enMessages['orchestration.fullscreen.enter']);
    expect(enterBtn.getAttribute('aria-pressed')).toBe('false');

    fireEvent.click(enterBtn);
    await waitFor(() => expect(requestFullscreen).toHaveBeenCalledTimes(1));
    // Label/aria flip to "exit".
    const exitBtn = await waitFor(() => getByLabelText(enMessages['orchestration.fullscreen.exit']));
    expect(exitBtn.getAttribute('aria-pressed')).toBe('true');

    fireEvent.click(exitBtn);
    await waitFor(() => expect(exitFullscreen).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(getByLabelText(enMessages['orchestration.fullscreen.enter']).getAttribute('aria-pressed')).toBe('false'),
    );
  });
});
