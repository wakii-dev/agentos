/**
 * useBuilderGraph — hook + pure-export coverage.
 *
 * The pure exports (`validateGraph`, the cycle/label/edge validators) already have
 * Builder.test.ts; this file covers the rest of the module that was previously
 * untested (≈33% → exercise the 16 hook fns + the pure helpers):
 *   - getNodeId (monotonic id generator)
 *   - applyDagreLayout (empty short-circuit + positions a real DAG)
 *   - useBuilderStepTypes (API canonical merge + FE-synthetic append + fallback)
 *   - useBuilderGraph: the full handler surface (onConnect / onDragOver / onDrop /
 *     onNodeClick / handleNodeUpdate / autoLayout), the load-from-workflow +
 *     load-draft effects, and every mutation (saveDraft create+update, validate
 *     ok+local-fail+dsl-fail, dryRun ok+errors, publish ok+no-draft).
 *
 * `@/lib/api` is fully mocked (resolved fixtures, no network). xyflow needs a
 * ReactFlowProvider + the DOMRect/ResizeObserver polyfills from setup.ts; the
 * hook reads useParams (MemoryRouter) and useIntl (IntlProvider) + a QueryClient.
 */
import { describe, it, expect, vi, beforeEach, type Mock } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { IntlProvider } from 'react-intl';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { ReactFlowProvider } from '@xyflow/react';
import enMessages from '@/i18n/en.json';
import type { Node, Edge } from '@xyflow/react';

// ── API mock: every method the hook touches resolves a controllable fixture ──
// vi.hoisted so the factory (which is hoisted above the file) can see these.
const { apiMock, toastSuccess, toastError } = vi.hoisted(() => ({
  apiMock: {
    listDrafts: vi.fn(),
    getDraft: vi.fn(),
    workflow: vi.fn(),
    getAgents: vi.fn(),
    getBuilderKinds: vi.fn(),
    createDraft: vi.fn(),
    updateDraft: vi.fn(),
    publishDraft: vi.fn(),
    publishWorkflow: vi.fn(),
    validateWorkflow: vi.fn(),
    dryRunWorkflow: vi.fn(),
  },
  // sonner toast is a fire-and-forget side effect — spy so we can assert it fired
  // without rendering a Toaster.
  toastSuccess: vi.fn(),
  toastError: vi.fn(),
}));
vi.mock('@/lib/api', () => ({ api: apiMock }));
vi.mock('sonner', () => ({
  toast: {
    success: (...a: unknown[]) => toastSuccess(...a),
    error: (...a: unknown[]) => toastError(...a),
  },
}));

// Imported after the mocks are registered.
import {
  useBuilderGraph,
  useBuilderStepTypes,
  getNodeId,
  applyDagreLayout,
  validateGraph,
  STEP_TYPES,
} from '@/hooks/useBuilderGraph';
import { __resetBuilderKindsCache } from '@/hooks/useBuilderKinds';

// ── Wrapper: Router(:templateId) + QueryClient + Intl + ReactFlowProvider ────
function makeWrapper(templateId = 't1') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(
      MemoryRouter,
      { initialEntries: [`/builder/${templateId}`] },
      createElement(
        Routes,
        null,
        createElement(Route, {
          path: '/builder/:templateId',
          element: createElement(
            QueryClientProvider,
            { client: qc },
            createElement(
              IntlProvider,
              { locale: 'en', messages: enMessages as Record<string, string> },
              createElement(ReactFlowProvider, null, children as ReactNode),
            ),
          ),
        }),
      ),
    );
  return { qc, wrapper };
}

function renderGraph(templateId = 't1') {
  const { wrapper } = makeWrapper(templateId);
  return renderHook(() => useBuilderGraph(), { wrapper });
}

/** A DataTransfer stub for the drop handlers (jsdom has no real DnD). */
function makeDataTransfer(values: Record<string, string>) {
  return {
    dropEffect: '',
    getData: (k: string) => values[k] ?? '',
    setData: () => {},
  } as unknown as DataTransfer;
}

beforeEach(() => {
  vi.clearAllMocks();
  __resetBuilderKindsCache();
  // Sensible defaults: no drafts, a workflow with two dependent steps, one agent.
  apiMock.listDrafts.mockResolvedValue([]);
  apiMock.workflow.mockResolvedValue({
    id: 't1',
    name: 'WF',
    steps: [
      { id: 's1', type: 'transform', title: 'Step 1', capability: 'cap.a', depends_on: [] },
      { id: 's2', type: 'report', title: 'Step 2', capability: 'cap.b', depends_on: ['s1'] },
    ],
  });
  apiMock.getAgents.mockResolvedValue([
    { agent_id: 'a1', display_name: 'An Quang', owner_role: 'r', capabilities: ['cap.a'] },
  ]);
  apiMock.getBuilderKinds.mockResolvedValue({
    op_kinds: ['transform'],
    ac_kinds: ['output_schema'],
    step_types: ['transform', 'reconcile', 'report', 'newkind'],
  });
});

// ── Pure exports ─────────────────────────────────────────────────────────────
describe('useBuilderGraph — pure exports', () => {
  it('getNodeId yields monotonically increasing unique ids', () => {
    const a = getNodeId();
    const b = getNodeId();
    expect(a).toMatch(/^step_\d+$/);
    expect(b).toMatch(/^step_\d+$/);
    expect(a).not.toBe(b);
  });

  it('applyDagreLayout returns the same array for an empty graph (short-circuit)', () => {
    const empty: Node[] = [];
    expect(applyDagreLayout(empty, [])).toBe(empty);
  });

  it('applyDagreLayout assigns positions to a connected DAG', () => {
    const nodes = [
      { id: 'a', type: 'transform', position: { x: 0, y: 0 }, data: { label: 'A' } },
      { id: 'b', type: 'report', position: { x: 0, y: 0 }, data: { label: 'B' } },
    ] as Node[];
    const edges = [{ id: 'e', source: 'a', target: 'b' }] as Edge[];
    const out = applyDagreLayout(nodes, edges);
    expect(out).toHaveLength(2);
    // dagre places the source above the target (rankdir TB) → distinct y.
    expect(out[0].position.y).not.toBe(out[1].position.y);
    expect(typeof out[0].position.x).toBe('number');
  });

  it('validateGraph composes cycle + label + edge validators', () => {
    const errs = validateGraph(
      [{ id: 'x', type: 'transform', position: { x: 0, y: 0 }, data: { label: '' } }] as Node[],
      [{ id: 'e', source: 'x', target: 'ghost' }] as Edge[],
    );
    expect(errs.some((e) => e.includes('thiếu tên'))).toBe(true);
    expect(errs.some((e) => e.includes('không tồn tại'))).toBe(true);
  });

  it('STEP_TYPES is the FE presentation catalog (superset incl synthetic kinds)', () => {
    const types = STEP_TYPES.map((s) => s.type);
    expect(types).toContain('transform');
    expect(types).toContain('rules'); // FE-synthetic palette affordance
    expect(types).toContain('governance_gate');
  });
});

// ── useBuilderStepTypes ──────────────────────────────────────────────────────
describe('useBuilderStepTypes', () => {
  function intlWrapper({ children }: { children: ReactNode }) {
    return createElement(
      IntlProvider,
      { locale: 'en', messages: enMessages as Record<string, string> },
      children,
    );
  }

  it('merges API canonical kinds (enriching unknowns) then appends FE-synthetic kinds', async () => {
    const { result } = renderHook(() => useBuilderStepTypes(), { wrapper: intlWrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));

    const types = result.current.stepTypes.map((s) => s.type);
    // Canonical (from the mocked /builder/kinds) come first, in order.
    expect(types.slice(0, 4)).toEqual(['transform', 'reconcile', 'report', 'newkind']);
    // An unknown canonical kind gets a synthesised label/color.
    const unknown = result.current.stepTypes.find((s) => s.type === 'newkind')!;
    expect(unknown.label).toBe('builder.step.newkind');
    expect(unknown.color).toBe('var(--accent)');
    // A known canonical kind keeps its presentation metadata.
    const known = result.current.stepTypes.find((s) => s.type === 'transform')!;
    expect(known.label).toBe('builder.step.transform');
    // FE-synthetic palette kinds the API didn't carry are appended (not dropped).
    expect(types).toContain('rules');
    expect(types).toContain('governance_gate');
    expect(types).toContain('action');
    // No duplicates of a canonical type.
    expect(types.filter((t) => t === 'transform')).toHaveLength(1);
  });
});

// ── The hook: load + handlers + mutations ────────────────────────────────────
describe('useBuilderGraph — hook surface', () => {
  it('auto-loads from the workflow when there are no drafts', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    expect(apiMock.workflow).toHaveBeenCalledWith('t1');
    // Edge derived from depends_on (s1 → s2).
    expect(result.current.edges).toHaveLength(1);
    expect(result.current.edges[0].source).toBe('s1');
    // Agent display_name mapped onto the node whose capability matches.
    const s1 = result.current.nodes.find((n) => n.id === 's1')!;
    expect((s1.data as { agentName: string }).agentName).toBe('An Quang');
    expect(result.current.dirty).toBe(false);
  });

  it('does NOT query drafts/workflow for a "new" template', async () => {
    const { result } = renderGraph('new');
    // Give effects a tick.
    await act(async () => { await Promise.resolve(); });
    expect(apiMock.listDrafts).not.toHaveBeenCalled();
    expect(apiMock.workflow).not.toHaveBeenCalled();
    expect(result.current.templateId).toBe('new');
    expect(result.current.nodes).toHaveLength(0);
  });

  it('auto-loads the first draft when drafts exist (load-draft path)', async () => {
    apiMock.listDrafts.mockResolvedValue([{ id: 'd1', template_id: 't1', nodes: [], edges: [] }]);
    apiMock.getDraft.mockResolvedValue({
      id: 'd1',
      template_id: 't1',
      nodes: [],
      edges: [],
      definition_json: {
        nodes: [{ id: 'n1', type: 'transform', position: { x: 0, y: 0 }, data: { label: 'Draft step' } }],
        edges: [],
      },
    });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.currentDraftId).toBe('d1'));
    expect(apiMock.getDraft).toHaveBeenCalledWith('t1', 'd1');
    expect(result.current.nodes).toHaveLength(1);
    expect(toastSuccess).toHaveBeenCalled(); // draftLoaded toast
  });

  it('onDragOver prevents default and sets the move drop-effect', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const preventDefault = vi.fn();
    const evt = { preventDefault, dataTransfer: { dropEffect: '' } } as unknown as React.DragEvent;
    act(() => result.current.onDragOver(evt));
    expect(preventDefault).toHaveBeenCalled();
    expect(evt.dataTransfer.dropEffect).toBe('move');
  });

  it('onDrop with a plain step type appends a palette node', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const before = result.current.nodes.length;
    const evt = {
      preventDefault: vi.fn(),
      clientX: 10,
      clientY: 20,
      dataTransfer: makeDataTransfer({ 'application/reactflow': 'transform' }),
    } as unknown as React.DragEvent;
    act(() => result.current.onDrop(evt));
    await waitFor(() => expect(result.current.nodes.length).toBe(before + 1));
    const added = result.current.nodes[result.current.nodes.length - 1];
    expect(added.type).toBe('transform');
  });

  it('onDrop with an agent-json payload appends an agent node carrying display_name', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const before = result.current.nodes.length;
    const evt = {
      preventDefault: vi.fn(),
      clientX: 5,
      clientY: 5,
      dataTransfer: makeDataTransfer({
        'application/reactflow': 'report',
        'application/agent-json': JSON.stringify({ display_name: 'An Thu', config_json: { k: 1 } }),
      }),
    } as unknown as React.DragEvent;
    act(() => result.current.onDrop(evt));
    await waitFor(() => expect(result.current.nodes.length).toBe(before + 1));
    const added = result.current.nodes[result.current.nodes.length - 1];
    expect((added.data as { label: string }).label).toBe('An Thu');
    expect((added.data as { agentName: string }).agentName).toBe('An Thu');
  });

  it('onDrop with no step type is a no-op', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const before = result.current.nodes.length;
    const evt = {
      preventDefault: vi.fn(),
      clientX: 0,
      clientY: 0,
      dataTransfer: makeDataTransfer({}),
    } as unknown as React.DragEvent;
    act(() => result.current.onDrop(evt));
    await act(async () => { await Promise.resolve(); });
    expect(result.current.nodes.length).toBe(before);
  });

  it('onConnect adds an edge between two nodes', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const before = result.current.edges.length;
    act(() => result.current.onConnect({ source: 's2', target: 's1', sourceHandle: null, targetHandle: null }));
    await waitFor(() => expect(result.current.edges.length).toBe(before + 1));
  });

  it('onNodeClick selects the clicked node', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    const node = result.current.nodes[0];
    act(() => result.current.onNodeClick({} as React.MouseEvent, node));
    expect(result.current.selectedNode?.id).toBe(node.id);
  });

  it('handleNodeUpdate merges data into the node and the selection + toasts', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    act(() => result.current.onNodeClick({} as React.MouseEvent, result.current.nodes[0]));
    const id = result.current.nodes[0].id;
    act(() => result.current.handleNodeUpdate(id, { label: 'Renamed' }));
    const updated = result.current.nodes.find((n) => n.id === id)!;
    expect((updated.data as { label: string }).label).toBe('Renamed');
    expect((result.current.selectedNode?.data as { label: string }).label).toBe('Renamed');
    expect(toastSuccess).toHaveBeenCalled();
  });

  it('autoLayout re-lays out the existing nodes', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    act(() => result.current.autoLayout());
    // Still 2 nodes, positions recomputed (no throw = layout ran).
    expect(result.current.nodes).toHaveLength(2);
  });

  it('dirty flips true after a structural edit', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    expect(result.current.dirty).toBe(false);
    act(() =>
      result.current.setNodes((nds) =>
        nds.concat({ id: 'extra', type: 'transform', position: { x: 1, y: 1 }, data: { label: 'X' } } as Node),
      ),
    );
    await waitFor(() => expect(result.current.dirty).toBe(true));
  });

  it('setShowDiff toggles the diff flag', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    expect(result.current.showDiff).toBe(false);
    act(() => result.current.setShowDiff(true));
    expect(result.current.showDiff).toBe(true);
  });
});

// ── Mutations ────────────────────────────────────────────────────────────────
describe('useBuilderGraph — mutations', () => {
  it('saveDraft CREATES when there is no current draft, then adopts the returned id', async () => {
    apiMock.createDraft.mockResolvedValue({ id: 'newd', template_id: 't1', nodes: [], edges: [] });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));

    await act(async () => { await result.current.saveDraft.mutateAsync(); });
    expect(apiMock.createDraft).toHaveBeenCalledWith('t1', expect.objectContaining({ nodes: expect.any(Array) }));
    await waitFor(() => expect(result.current.currentDraftId).toBe('newd'));
    expect(result.current.dirty).toBe(false);
  });

  it('saveDraft UPDATES when a draft id is already loaded', async () => {
    apiMock.listDrafts.mockResolvedValue([{ id: 'd1', template_id: 't1', nodes: [], edges: [] }]);
    apiMock.getDraft.mockResolvedValue({
      id: 'd1', template_id: 't1', nodes: [], edges: [],
      definition_json: { nodes: [{ id: 'n1', type: 'transform', position: { x: 0, y: 0 }, data: { label: 'L' } }], edges: [] },
    });
    apiMock.updateDraft.mockResolvedValue({ id: 'd1', template_id: 't1', nodes: [], edges: [] });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.currentDraftId).toBe('d1'));

    await act(async () => { await result.current.saveDraft.mutateAsync(); });
    expect(apiMock.updateDraft).toHaveBeenCalledWith('t1', 'd1', expect.any(Object));
    expect(apiMock.createDraft).not.toHaveBeenCalled();
  });

  it('validateMutation succeeds when local + DSL validation both pass', async () => {
    apiMock.validateWorkflow.mockResolvedValue({ valid: true, errors: [] });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));

    await act(async () => { await result.current.validateMutation.mutateAsync(); });
    expect(apiMock.validateWorkflow).toHaveBeenCalledWith('t1', expect.any(Object));
    expect(toastSuccess).toHaveBeenCalled();
  });

  it('validateMutation rejects (and skips the API) when LOCAL validation fails', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    // Introduce a local error: a node with an empty label.
    act(() =>
      result.current.setNodes((nds) =>
        nds.concat({ id: 'bad', type: 'transform', position: { x: 0, y: 0 }, data: { label: '' } } as Node),
      ),
    );
    await waitFor(() => expect(result.current.nodes.some((n) => n.id === 'bad')).toBe(true));

    await expect(
      act(async () => { await result.current.validateMutation.mutateAsync(); }),
    ).rejects.toThrow();
    expect(apiMock.validateWorkflow).not.toHaveBeenCalled();
    // onError (toast.error) runs on a microtask after the rejection settles.
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });

  it('validateMutation rejects when the DSL validator returns valid:false', async () => {
    apiMock.validateWorkflow.mockResolvedValue({ valid: false, errors: ['bad dsl'] });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));

    await expect(
      act(async () => { await result.current.validateMutation.mutateAsync(); }),
    ).rejects.toThrow(/bad dsl/);
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });

  it('dryRunMutation stores a successful result and toasts ok', async () => {
    apiMock.dryRunWorkflow.mockResolvedValue({
      success: true, steps_executed: 2, outputs_per_step: [], errors: [], total_duration_ms: 42,
    });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));

    await act(async () => { await result.current.dryRunMutation.mutateAsync(); });
    expect(apiMock.dryRunWorkflow).toHaveBeenCalledWith('t1', expect.objectContaining({ sample_input: {} }));
    await waitFor(() => expect(result.current.dryRunResult?.success).toBe(true));
    expect(result.current.dryRunResult?.steps_executed).toBe(2);
  });

  it('dryRunMutation stores a FAILED result and toasts the errors branch', async () => {
    apiMock.dryRunWorkflow.mockResolvedValue({
      success: false, steps_executed: 1, outputs_per_step: [], errors: ['boom'], total_duration_ms: 5,
    });
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));

    await act(async () => { await result.current.dryRunMutation.mutateAsync(); });
    await waitFor(() => expect(result.current.dryRunResult?.success).toBe(false));
    expect(toastError).toHaveBeenCalled();
  });

  it('publishMutation rejects with the no-draft message when nothing is saved yet', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    expect(result.current.currentDraftId).toBeNull();

    await expect(
      act(async () => { await result.current.publishMutation.mutateAsync(); }),
    ).rejects.toThrow();
    expect(apiMock.publishDraft).not.toHaveBeenCalled();
    await waitFor(() => expect(toastError).toHaveBeenCalled());
  });

  it('publishMutation publishes the draft then the workflow when a draft exists', async () => {
    apiMock.listDrafts.mockResolvedValue([{ id: 'd1', template_id: 't1', nodes: [], edges: [] }]);
    apiMock.getDraft.mockResolvedValue({
      id: 'd1', template_id: 't1', nodes: [], edges: [],
      definition_json: { nodes: [{ id: 'n1', type: 'transform', position: { x: 0, y: 0 }, data: { label: 'L' } }], edges: [] },
    });
    apiMock.publishDraft.mockResolvedValue({});
    apiMock.publishWorkflow.mockResolvedValue({});
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.currentDraftId).toBe('d1'));

    await act(async () => { await result.current.publishMutation.mutateAsync(); });
    expect(apiMock.publishDraft).toHaveBeenCalledWith('t1', 'd1');
    expect(apiMock.publishWorkflow).toHaveBeenCalledWith('t1');
    expect(result.current.dirty).toBe(false);
  });

  it('exposes validationErrors derived from the current graph', async () => {
    const { result } = renderGraph();
    await waitFor(() => expect(result.current.nodes.length).toBe(2));
    // A clean auto-loaded graph has no validation errors.
    expect(result.current.validationErrors).toEqual([]);
    (apiMock.getDraft as Mock).mockClear();
  });
});
