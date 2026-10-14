/**
 * NeonOrchestrationDiagram — dimension contract + interactive editor tests.
 *
 * Two concerns are covered:
 *  (A) DIMENSION CONTRACT (legacy): when the diagram is seeded WITHOUT persisted
 *      positions it lays out via dagre (the shared parallel-group helper); the
 *      node width/height/style hints + same-rank non-overlap invariant must hold
 *      (fixes the blank-minimap + sibling-overlap defect class).
 *  (B) INTERACTIVE EDITOR (R-3): seed FROM current_graph.nodes positions (not
 *      dagre when positions are present); onNodeDragStop → one set_position op;
 *      onConnect that would cycle is blocked by isValidConnection (no server
 *      call); onEdgesDelete/onNodesDelete emit the right ops; a 422 GRAPH_INVALID
 *      reverts local state + shows the inline error.
 *
 * jsdom does NOT measure layout, so we DO NOT assert rendered pixels. We mock
 * @xyflow/react to CAPTURE the props handed to <ReactFlow> (incl. the controlled
 * node/edge state + the event handlers) and drive them directly.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, fireEvent, waitFor, act } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import type { Node, Edge, Connection } from '@xyflow/react';
import enMessages from '@/i18n/en.json';
import { ApiError } from '@/lib/api-errors';

// ── Capture the props passed to ReactFlow (controlled state + handlers) ───────
let capturedNodes: Node[] = [];
let capturedProps: Record<string, unknown> = {};

vi.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    __esModule: true,
    ReactFlow: (props: Record<string, unknown>) => {
      capturedNodes = props.nodes as Node[];
      capturedProps = props;
      return React.createElement('div', { 'data-testid': 'rf-mock' }, props.children as React.ReactNode);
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
    useNodesState: (initial: unknown[]) => {
      const [n, setN] = React.useState(initial);
      // A faithful change-applier: position changes mutate local node state (the
      // real RF drag path), so a drag-then-revert test can observe the moved
      // position surviving a 422 revert.
      const onChange = React.useCallback((changes: Array<{ id: string; type?: string; position?: { x: number; y: number } }>) => {
        setN((cur: Array<{ id: string; position?: unknown }>) =>
          cur.map((node) => {
            const ch = changes.find((c) => c.id === node.id && c.position);
            return ch ? { ...node, position: ch.position } : node;
          }),
        );
      }, []);
      return [n, setN, onChange];
    },
    useEdgesState: (initial: unknown[]) => {
      const [e, setE] = React.useState(initial);
      return [e, setE, vi.fn()];
    },
    applyNodeChanges: (_changes: unknown, nodes: unknown[]) => nodes,
    applyEdgeChanges: (_changes: unknown, edges: unknown[]) => edges,
    addEdge: (_c: unknown, edges: unknown[]) => edges,
    useReactFlow: () => ({
      fitView: vi.fn(),
      getNodes: () => capturedNodes,
      screenToFlowPosition: (p: { x: number; y: number }) => p,
    }),
    getNodesBounds: () => ({ x: 0, y: 0, width: 400, height: 300 }),
    getViewportForBounds: () => ({ x: 0, y: 0, zoom: 1 }),
  };
});

// Import AFTER the mock is registered (vi.mock is hoisted, so this is safe).
import { NeonOrchestrationDiagram } from '@/components/neon-flow/NeonOrchestrationDiagram';

const NODE_W = 240;
const NODE_H = 80;

const agents = [
  { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải tờ khai CQT' },
  { id: 'a2', name: 'An Phong', archetype: 'fetch', mission: 'Tải dữ liệu BI' },
  { id: 'a3', name: 'An Thu', archetype: 'transform', mission: 'Chuẩn hoá' },
  { id: 'a4', name: 'An Tín', archetype: 'report', mission: 'Báo cáo' },
];
const edges = [
  { source: 'a1', target: 'a3' },
  { source: 'a2', target: 'a3' },
  { source: 'a3', target: 'a4' },
];

const chainAgents = [
  { id: 'a1', name: 'An Quang', archetype: 'fetch', mission: 'Tải' },
  { id: 'a2', name: 'An Phong', archetype: 'transform', mission: 'Chuẩn hoá' },
  { id: 'a3', name: 'An Tín', archetype: 'report', mission: 'Báo cáo' },
];
const chainEdges = [
  { source: 'a1', target: 'a2' },
  { source: 'a2', target: 'a3' },
];

function renderDiagram(parallelGroups: string[][] = []) {
  capturedNodes = [];
  render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <NeonOrchestrationDiagram
        agents={agents}
        orchestration={{ edges, parallel_groups: parallelGroups }}
        onNodeClick={() => {}}
      />
    </IntlProvider>,
  );
  return capturedNodes;
}

function renderChain(parallelGroups: string[][]) {
  capturedNodes = [];
  render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <NeonOrchestrationDiagram
        agents={chainAgents}
        orchestration={{ edges: chainEdges, parallel_groups: parallelGroups }}
        onNodeClick={() => {}}
      />
    </IntlProvider>,
  );
  return capturedNodes;
}

describe('NeonOrchestrationDiagram — dimension contract (dagre seed)', () => {
  it('(b-minimap) every node carries width 240 && height NODE_H && a matching style', () => {
    const nodes = renderDiagram();
    expect(nodes.length).toBe(agents.length);
    for (const n of nodes) {
      expect(n.width).toBe(NODE_W);
      expect(n.height).toBe(NODE_H);
      expect(n.style).toBeTruthy();
      expect(n.style?.width).toBe(NODE_W);
      expect(n.style?.height).toBe(NODE_H);
    }
  });

  it('(a-overlap) same-rank sibling positions are pairwise non-overlapping', () => {
    const nodes = renderDiagram();
    const byId = new Map(nodes.map((n) => [n.id, n.position]));
    const p1 = byId.get('a1')!;
    const p2 = byId.get('a2')!;
    expect(Math.abs(p1.x - p2.x) >= NODE_W || Math.abs(p1.y - p2.y) >= NODE_H).toBe(true);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i].position;
        const b = nodes[j].position;
        expect(Math.abs(a.x - b.x) >= NODE_W || Math.abs(a.y - b.y) >= NODE_H).toBe(true);
      }
    }
  });

  it('(a-overlap) a NON-member sharing a snapped group row is not overlapped', () => {
    const nodes = renderChain([['a1', 'a3']]);
    expect(nodes.length).toBe(chainAgents.length);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i].position;
        const b = nodes[j].position;
        expect(Math.abs(a.x - b.x) >= NODE_W || Math.abs(a.y - b.y) >= NODE_H).toBe(true);
      }
    }
  });

  it('(c-parallel) parallel_groups places grouped nodes on the SAME rank (same y)', () => {
    const nodes = renderDiagram([['a1', 'a2']]);
    const byId = new Map(nodes.map((n) => [n.id, n.position]));
    expect(Math.abs(byId.get('a1')!.y - byId.get('a2')!.y)).toBeLessThanOrEqual(NODE_H / 2);
    expect(Math.abs(byId.get('a1')!.x - byId.get('a2')!.x) >= NODE_W).toBe(true);
  });
});

// ── Interactive editor (R-3) ─────────────────────────────────────────────────

// Full graph nodes carrying REAL persisted positions (not the legacy default).
const seededGraphNodes = [
  { id: 'a1', label: 'An Quang', type: 'fetch', position: { x: 10, y: 20 } },
  { id: 'a2', label: 'An Phong', type: 'fetch', position: { x: 300, y: 20 } },
  { id: 'a3', label: 'An Thu', type: 'transform', position: { x: 150, y: 200 } },
  { id: 'a4', label: 'An Tín', type: 'report', position: { x: 150, y: 380 } },
];

function renderEditor(opts: {
  onGraphOps?: (ops: unknown[]) => Promise<void>;
  graphNodes?: typeof seededGraphNodes;
} = {}) {
  capturedNodes = [];
  capturedProps = {};
  const onGraphOps = opts.onGraphOps ?? vi.fn(() => Promise.resolve());
  render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <NeonOrchestrationDiagram
        agents={agents}
        orchestration={{
          nodes: opts.graphNodes ?? seededGraphNodes,
          edges,
          parallel_groups: [],
        }}
        onNodeClick={() => {}}
        onGraphOps={onGraphOps}
        addNodeArchetypes={['fetch', 'transform', 'report']}
      />
    </IntlProvider>,
  );
  return { onGraphOps };
}

describe('NeonOrchestrationDiagram — interactive editor', () => {
  beforeEach(() => {
    capturedNodes = [];
    capturedProps = {};
  });

  it('seeds from current_graph.nodes positions (NOT dagre) when positions are present', () => {
    renderEditor();
    const byId = new Map(capturedNodes.map((n) => [n.id, n.position]));
    expect(byId.get('a1')).toEqual({ x: 10, y: 20 });
    expect(byId.get('a2')).toEqual({ x: 300, y: 20 });
    expect(byId.get('a3')).toEqual({ x: 150, y: 200 });
    // Editor mode: nodes are draggable + connectable.
    expect(capturedProps.nodesDraggable).toBe(true);
    expect(capturedProps.nodesConnectable).toBe(true);
  });

  it('onNodeDragStop fires exactly one teamGraphOperations (set_position) call', async () => {
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const onNodeDragStop = capturedProps.onNodeDragStop as (e: unknown, n: Node) => void;
    await act(async () => {
      onNodeDragStop({}, { id: 'a1', position: { x: 42, y: 99 } } as Node);
    });
    expect(onGraphOps).toHaveBeenCalledTimes(1);
    expect(onGraphOps).toHaveBeenCalledWith([{ type: 'set_position', agent_id: 'a1', x: 42, y: 99 }]);
  });

  it('onConnect that would CLOSE A CYCLE is blocked by isValidConnection (no server call)', () => {
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const isValid = capturedProps.isValidConnection as (c: Connection) => boolean;
    // a4 -> a1 would close the cycle a1->a3->a4 (a4 reaches back to a1). Blocked.
    expect(isValid({ source: 'a4', target: 'a1', sourceHandle: null, targetHandle: null })).toBe(false);
    // a2 -> a4 is a NEW acyclic edge → allowed.
    expect(isValid({ source: 'a2', target: 'a4', sourceHandle: null, targetHandle: null })).toBe(true);
    // A duplicate of an existing edge is rejected.
    expect(isValid({ source: 'a1', target: 'a3', sourceHandle: null, targetHandle: null })).toBe(false);
    // Self-loop rejected.
    expect(isValid({ source: 'a1', target: 'a1', sourceHandle: null, targetHandle: null })).toBe(false);
    // isValidConnection blocking happens client-side → no op was sent.
    expect(onGraphOps).not.toHaveBeenCalled();
  });

  it('onConnect (valid) emits one add_edge op', async () => {
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const onConnect = capturedProps.onConnect as (c: Connection) => void;
    await act(async () => {
      onConnect({ source: 'a2', target: 'a4', sourceHandle: null, targetHandle: null });
    });
    expect(onGraphOps).toHaveBeenCalledWith([{ type: 'add_edge', source: 'a2', target: 'a4' }]);
  });

  it('onDelete (pure edge delete) emits one remove_edge op', async () => {
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const onDelete = capturedProps.onDelete as (p: { nodes: Node[]; edges: Edge[] }) => void;
    await act(async () => {
      onDelete({ nodes: [], edges: [{ id: 'e_a1_a3', source: 'a1', target: 'a3' } as Edge] });
    });
    expect(onGraphOps).toHaveBeenCalledTimes(1);
    expect(onGraphOps).toHaveBeenCalledWith([{ type: 'remove_edge', id: 'e_a1_a3' }]);
  });

  it('onDelete (combined node-delete from v12) emits ONE batch: remove_agent only, NOT a separate remove_edge for the node\'s incident edges', async () => {
    // React Flow v12 fires a SINGLE onDelete carrying the node AND its connected
    // edges. We must coalesce into ONE POST: remove_agent{reconnect} for the node,
    // and SUPPRESS remove_edge for edges incident to the deleted node (so the
    // reconnect bridges are not lost to a racing POST). The combined delete of a3
    // includes its edges e_a1_a3, e_a2_a3, e_a3_a4.
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const onDelete = capturedProps.onDelete as (p: { nodes: Node[]; edges: Edge[] }) => void;
    await act(async () => {
      onDelete({
        nodes: [{ id: 'a3', position: { x: 0, y: 0 }, data: {} } as Node],
        edges: [
          { id: 'e_a1_a3', source: 'a1', target: 'a3' } as Edge,
          { id: 'e_a2_a3', source: 'a2', target: 'a3' } as Edge,
          { id: 'e_a3_a4', source: 'a3', target: 'a4' } as Edge,
        ],
      });
    });
    // EXACTLY one POST (no racing second POST).
    expect(onGraphOps).toHaveBeenCalledTimes(1);
    const ops = (onGraphOps as ReturnType<typeof vi.fn>).mock.calls[0][0] as Array<Record<string, unknown>>;
    // Only the remove_agent op — every remove_edge for an incident edge is suppressed.
    expect(ops).toEqual([{ type: 'remove_agent', agent_id: 'a3', reconnect: true }]);
    expect(ops.some((o) => o.type === 'remove_edge')).toBe(false);
  });

  it('onDelete (node + an UNRELATED edge) keeps the unrelated remove_edge in the SAME batch', async () => {
    // Deleting node a3 AND an unrelated edge e_... not touching a3 → one batch with
    // both the remove_edge (unrelated) and the remove_agent.
    const { onGraphOps } = renderEditor();
    (onGraphOps as ReturnType<typeof vi.fn>).mockClear();
    const onDelete = capturedProps.onDelete as (p: { nodes: Node[]; edges: Edge[] }) => void;
    await act(async () => {
      onDelete({
        nodes: [{ id: 'a3', position: { x: 0, y: 0 }, data: {} } as Node],
        edges: [
          { id: 'e_a1_a3', source: 'a1', target: 'a3' } as Edge, // incident → suppressed
          { id: 'e_a1_a2', source: 'a1', target: 'a2' } as Edge, // unrelated → kept
        ],
      });
    });
    expect(onGraphOps).toHaveBeenCalledTimes(1);
    const ops = (onGraphOps as ReturnType<typeof vi.fn>).mock.calls[0][0] as Array<Record<string, unknown>>;
    expect(ops).toContainEqual({ type: 'remove_edge', id: 'e_a1_a2' });
    expect(ops).toContainEqual({ type: 'remove_agent', agent_id: 'a3', reconnect: true });
    expect(ops).not.toContainEqual({ type: 'remove_edge', id: 'e_a1_a3' });
  });

  it('a drag (onNodeDragStop) then a 422 connect PRESERVES the dragged position (no snap-back to seed)', async () => {
    // P1 regression: lastGoodRef must track the live visual (incl. drags), not the
    // stale seed. Drag a1 to a new position (which round-trips fine), then trigger
    // a cycle-closing connect that 422s — the revert must keep a1's DRAGGED
    // position, not snap it back to its seed position {10,20}.
    let rejectNext = false;
    const onGraphOps = vi.fn((ops: Array<{ type: string }>) => {
      // set_position (the drag) succeeds; the cycle connect 422s.
      if (rejectNext && ops[0]?.type === 'add_edge') {
        return Promise.reject(new ApiError(
          422, 'Unprocessable Entity',
          JSON.stringify({ detail: { error: 'GRAPH_INVALID', validation_errors: ['Graph contains a cycle'] } }),
        ));
      }
      return Promise.resolve();
    });
    render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps as unknown as (ops: unknown[]) => Promise<void>}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    // 1. Simulate the live drag: RF emits a position change for a1, then drag stop.
    const onNodesChange = capturedProps.onNodesChange as (c: unknown[]) => void;
    const onNodeDragStop = capturedProps.onNodeDragStop as (e: unknown, n: Node) => void;
    await act(async () => {
      onNodesChange([{ id: 'a1', type: 'position', position: { x: 500, y: 500 } }]);
      onNodeDragStop({}, { id: 'a1', position: { x: 500, y: 500 } } as Node);
    });
    // The dragged position is live in local state.
    expect(new Map(capturedNodes.map((n) => [n.id, n.position])).get('a1')).toEqual({ x: 500, y: 500 });

    // 2. Now an invalid connect that 422s → revert.
    rejectNext = true;
    const onConnect = capturedProps.onConnect as (c: Connection) => void;
    await act(async () => {
      // a4 -> a1 would close the cycle a1->a3->a4; but isValidConnection blocks it
      // before onConnect runs in real RF. To exercise the SERVER 422 revert path,
      // drive onConnect directly with a connection the client gate would allow
      // (a2 -> a4) but make the server reject it.
      onConnect({ source: 'a2', target: 'a4', sourceHandle: null, targetHandle: null });
    });
    // The 422 reverted local state — but the dragged a1 position MUST be preserved
    // (lastGoodRef captured the post-drag visual, not the stale seed {10,20}).
    await waitFor(() => {
      const a1 = new Map((capturedProps.nodes as Node[]).map((n) => [n.id, n.position])).get('a1');
      expect(a1).toEqual({ x: 500, y: 500 });
    });
  });

  it('a NEW parallel_groups array reference (same node-id set) does NOT re-seed a dragged node', async () => {
    // P2 regression: parallel_groups must be compared BY VALUE in the seed memo
    // deps. The server returns a fresh array per op; a by-reference compare would
    // re-seed on every drag and snap a node back. Re-render with a brand-new
    // parallel_groups array (same VALUE, same id-set) and assert the dragged
    // position survives.
    const onGraphOps = vi.fn(() => Promise.resolve());
    const { rerender } = render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [['a1', 'a2']] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    // Drag a1 to a new position (live state).
    const onNodesChange = capturedProps.onNodesChange as (c: unknown[]) => void;
    await act(async () => {
      onNodesChange([{ id: 'a1', type: 'position', position: { x: 999, y: 888 } }]);
    });
    expect(new Map(capturedNodes.map((n) => [n.id, n.position])).get('a1')).toEqual({ x: 999, y: 888 });

    // Re-render with a STRUCTURALLY-EQUAL but NEW parallel_groups reference + same
    // node-id set/edges. The seed memo must NOT recompute → no re-seed → a1 keeps
    // its dragged position.
    rerender(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [['a1', 'a2']] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    const a1 = new Map((capturedProps.nodes as Node[]).map((n) => [n.id, n.position])).get('a1');
    expect(a1).toEqual({ x: 999, y: 888 });
  });

  it('a CHANGED node-id set DOES re-seed (shape change invalidates the seed cache)', async () => {
    // Counterpart to the test above: the seed is cached by graph SHAPE, so a real
    // shape change (a node added elsewhere) MUST rebuild it — otherwise a node
    // added by another client would never appear.
    const onGraphOps = vi.fn(() => Promise.resolve());
    const { rerender } = render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    expect((capturedProps.nodes as Node[]).map((n) => n.id)).not.toContain('a5');

    rerender(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={[...agents, { id: 'a5', name: 'An Bình', archetype: 'report', mission: 'Gửi báo cáo' }]}
          orchestration={{
            nodes: [...seededGraphNodes, { id: 'a5', label: 'An Bình', type: 'report', position: { x: 400, y: 380 } }],
            edges,
            parallel_groups: [],
          }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    await waitFor(() => {
      expect((capturedProps.nodes as Node[]).map((n) => n.id)).toContain('a5');
    });
  });

  it('add-node palette emits add_agent with the picked archetype + needs_spec', async () => {
    const onGraphOps = vi.fn((_ops: unknown[]) => Promise.resolve());
    const { getByTestId } = render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch', 'transform']}
        />
      </IntlProvider>,
    );
    fireEvent.click(getByTestId('neon-add-node'));
    fireEvent.click(getByTestId('neon-add-node-transform'));
    await waitFor(() => expect(onGraphOps).toHaveBeenCalled());
    const callArg = onGraphOps.mock.calls.at(-1)![0] as unknown as Array<Record<string, unknown>>;
    expect(callArg[0].type).toBe('add_agent');
    const agent = callArg[0].agent as Record<string, unknown>;
    expect(agent.archetype).toBe('transform');
    expect(agent.needs_spec).toBe(true);
  });

  it('a 422 GRAPH_INVALID reverts local state + shows the inline error', async () => {
    const err = new ApiError(
      422,
      'Unprocessable Entity',
      JSON.stringify({ detail: { error: 'GRAPH_INVALID', validation_errors: ['Graph contains a cycle'] } }),
    );
    const onGraphOps = vi.fn(() => Promise.reject(err));
    const { findByTestId } = render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [] }}
          onNodeClick={() => {}}
          onGraphOps={onGraphOps}
          addNodeArchetypes={['fetch']}
        />
      </IntlProvider>,
    );
    const onConnect = capturedProps.onConnect as (c: Connection) => void;
    await act(async () => {
      onConnect({ source: 'a2', target: 'a4', sourceHandle: null, targetHandle: null });
    });
    // The inline error panel renders with the server's validation_errors.
    const panel = await findByTestId('neon-graph-invalid');
    expect(panel.textContent).toContain('Graph contains a cycle');
    // Local state reverted: the optimistic e_a2_a4 edge is gone (back to 3 edges).
    await waitFor(() => {
      const edgeIds = (capturedProps.edges as Edge[]).map((e) => e.id);
      expect(edgeIds).not.toContain('e_a2_a4');
    });
  });

  it('is read-only (not draggable/connectable) when onGraphOps is omitted', () => {
    render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <NeonOrchestrationDiagram
          agents={agents}
          orchestration={{ nodes: seededGraphNodes, edges, parallel_groups: [] }}
          onNodeClick={() => {}}
        />
      </IntlProvider>,
    );
    expect(capturedProps.nodesDraggable).toBe(false);
    expect(capturedProps.nodesConnectable).toBe(false);
  });
});
