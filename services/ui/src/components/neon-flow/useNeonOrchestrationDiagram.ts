import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  useReactFlow,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  type Connection,
  type NodeMouseHandler,
  type IsValidConnection,
  type NodeChange,
} from '@xyflow/react';
import type { GraphOperation } from '@/lib/api';
import { ApiError, extractGraphInvalid } from '@/lib/api-errors';
import { ARCHETYPE_LEGEND } from './statusVisual';
import { exportDiagram } from './exportDiagram';
import {
  EDGE_ANIM_BUDGET,
  VIRTUALIZE_THRESHOLD,
  buildSeeded,
  type NeonOrchestrationDiagramProps,
  type StepNodeData,
} from './NeonOrchestrationDiagramModel';

export function useNeonOrchestrationDiagram({
  agents,
  orchestration,
  onNodeClick,
  onGraphOps,
  addNodeArchetypes,
}: NeonOrchestrationDiagramProps) {
  const { fitView, getNodes, screenToFlowPosition } = useReactFlow<Node<StepNodeData>>();
  const containerRef = useRef<HTMLDivElement>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [forceMountAll, setForceMountAll] = useState(false);
  const [graphInvalidErrors, setGraphInvalidErrors] = useState<string[] | null>(null);
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const editable = Boolean(onGraphOps);

  const seedPersistedRef = useRef(false);

  // Seed identity, as STATICALLY CHECKABLE variables (one per graph facet) so no
  // dependency-rule suppression is needed. Each key changes only when the graph
  // SHAPE changes — never on a position-only update.
  const agentsKey = agents.map((a) => `${a.id}:${a.archetype}:${a.name}`).join('|');
  const nodeIdsKey = (orchestration.nodes ?? []).map((n) => n.id).join('|');
  const edgesKey = (orchestration.edges ?? []).map((e) => `${e.source}->${e.target}`).join('|');
  // Compare parallel_groups BY VALUE (stringified), not by reference. The server
  // returns a FRESH array per op (routes_teams_directives re-derives it via
  // _find_parallel_groups, a new reference each call) even on a pure set_position;
  // comparing the raw array would re-seed on every drag and snap a rapid-sequential
  // drag back. parallel_groups is derived purely from node_ids+edges (both already
  // keyed above), so a by-value compare preserves every legitimate re-seed while
  // position-only ops stop churning.
  const parallelGroupsKey = JSON.stringify(orchestration.parallel_groups ?? []);
  const seedKey = [agentsKey, nodeIdsKey, edgesKey, parallelGroupsKey].join('\u0000');

  // Seed the controlled state ONCE from the incoming graph. After seeding, the
  // local state is authoritative for drags/connects; we re-seed only when the
  // node-id SET changes (a node added/removed elsewhere), never on every render —
  // re-seeding on every render is what made drags snap back.
  //
  // Kept in STATE via React's documented "adjust state when a prop changes" pattern
  // (key + value stored together), NOT in a render-written ref cache and NOT in a
  // `useMemo`:
  //   • `useMemo` cannot express the condition — positions are deliberately excluded
  //     from it — without silencing react-hooks/exhaustive-deps, which is exactly the
  //     suppression this fix removes.
  //   • A ref cache written during render survives a render React ABANDONS (concurrent
  //     interruption). The abandoned key would stay in the ref, so the next render of
  //     the unchanged shape would miss the cache and hand back a NEW seed object —
  //     re-running the sync effect below (snapping live drags back) and re-firing the
  //     one-shot seed persist. A render-phase state update on an abandoned render is
  //     discarded with it, so the committed seed identity can only change when the
  //     shape key actually changes.
  // `buildSeeded` is pure, so recomputing it here is safe and the identity contract the
  // effects below rely on holds: a new `seed` object iff `seedKey` changed.
  const [seedState, setSeedState] = useState(() => ({
    key: seedKey,
    value: buildSeeded(agents, orchestration.nodes, orchestration.edges ?? [], orchestration.parallel_groups),
  }));
  if (seedState.key !== seedKey) {
    setSeedState({
      key: seedKey,
      value: buildSeeded(agents, orchestration.nodes, orchestration.edges ?? [], orchestration.parallel_groups),
    });
  }
  const seed = seedState.value;

  const [nodes, setNodes, onNodesChangeRaw] = useNodesState<Node<StepNodeData>>(seed.nodes);
  const [edges, setEdges, onEdgesChangeRaw] = useEdgesState<Edge>(seed.edges);

  // Live refs to the controlled state. The op handlers are memoized (stable deps),
  // so they must NOT close over `nodes`/`edges` directly — they read the current
  // visual state through these refs to snapshot it before a mutation.
  const nodesRef = useRef(nodes);
  const edgesRef = useRef(edges);
  nodesRef.current = nodes;
  edgesRef.current = edges;

  // Last KNOWN-GOOD visual snapshot — reverted to on a 422 GRAPH_INVALID. This is
  // the true last-confirmed visual state (INCLUDING user drags), not the seed:
  // the seed key intentionally excludes positions, so on a
  // drag→422 the seed identity is unchanged and reverting to seed.nodes would
  // snap every dragged node back to its pre-drag position. `snapshotBeforeMutate`
  // (called by every op handler before issuing the op) keeps this current.
  const lastGoodRef = useRef<{ nodes: Node<StepNodeData>[]; edges: Edge[] }>({ nodes: seed.nodes, edges: seed.edges });

  // Capture the live visual state as the revert target, right before an op is
  // issued. A 422 then restores exactly what the user saw pre-op (drags included).
  const snapshotBeforeMutate = useCallback(() => {
    lastGoodRef.current = { nodes: nodesRef.current, edges: edgesRef.current };
  }, []);

  // Re-apply the seed when its identity changes (id set / edges / agents). This is
  // the controlled→external sync; positions from a confirmed server graph win.
  useEffect(() => {
    setNodes(seed.nodes);
    setEdges(seed.edges);
    lastGoodRef.current = { nodes: seed.nodes, edges: seed.edges };
  }, [seed, setNodes, setEdges]);

  // Persist the dagre-seeded positions ONCE (a batch of set_position ops) so the
  // graph becomes self-describing and never re-seeds. Guarded by a ref so it fires
  // a single time per fresh seed batch; failures are swallowed (next drag re-tries).
  useEffect(() => {
    if (!editable || !onGraphOps || seed.seededIds.length === 0) return;
    if (seedPersistedRef.current) return;
    seedPersistedRef.current = true;
    const byId = new Map(seed.nodes.map((n) => [n.id, n.position]));
    const ops: GraphOperation[] = seed.seededIds
      .map((id) => byId.get(id))
      .map((pos, i) => ({ id: seed.seededIds[i], pos }))
      .filter((x): x is { id: string; pos: { x: number; y: number } } => Boolean(x.pos))
      .map((x) => ({ type: 'set_position', agent_id: x.id, x: Math.round(x.pos.x), y: Math.round(x.pos.y) }));
    if (ops.length) void onGraphOps(ops).catch(() => { /* best-effort seed persist */ });
    // Reset the guard when a new seed batch arrives.
    return () => { seedPersistedRef.current = false; };
  }, [seed, editable, onGraphOps]);

  // ── Node changes: keep local state live (smooth drag) ─────────────────────
  const onNodesChange = useCallback(
    (changes: NodeChange<Node<StepNodeData>>[]) => {
      onNodesChangeRaw(changes);
    },
    [onNodesChangeRaw],
  );

  // ── Drag stop → ONE set_position op (persist only the final position) ──────
  const onNodeDragStop = useCallback(
    (_: unknown, node: Node<StepNodeData>) => {
      if (!editable || !onGraphOps) return;
      // Record the post-drag visual (local state already carries the new position)
      // as the known-good revert target, so a LATER invalid edit's 422 revert keeps
      // this drag instead of snapping it back to the stale seed position.
      snapshotBeforeMutate();
      void onGraphOps([
        { type: 'set_position', agent_id: node.id, x: Math.round(node.position.x), y: Math.round(node.position.y) },
      ]).catch(() => { /* drag persist failed; local state keeps the position */ });
    },
    [editable, onGraphOps, snapshotBeforeMutate],
  );

  const revertToLastGood = useCallback(() => {
    setNodes(lastGoodRef.current.nodes);
    setEdges(lastGoodRef.current.edges);
  }, [setNodes, setEdges]);

  // Surface a 422 GRAPH_INVALID inline + revert local state to last server graph
  // (mirror DirectivePanel's UX). Any other error also reverts (fail-safe — the
  // server graph is unchanged on error). Defined BEFORE the op handlers so they
  // can reference it without a temporal-dead-zone error.
  const handleOpError = useCallback(
    (e: unknown) => {
      let errors: string[] | null = null;
      if (e instanceof ApiError && e.status === 422) {
        const gi = extractGraphInvalid(e.body);
        if (gi) errors = gi.validation_errors;
      }
      setGraphInvalidErrors(errors ?? []);
      revertToLastGood();
    },
    [revertToLastGood],
  );

  // Optimistic client-side gate: reject a connection that is a self-loop, a
  // duplicate, or would CLOSE A CYCLE — so most invalid connects never hit the
  // server (the server still authoritatively validates).
  const isValidConnection: IsValidConnection<Edge> = useCallback(
    (conn: Edge | Connection) => {
      const { source, target } = conn;
      if (!source || !target || source === target) return false;
      if (edges.some((e) => e.source === source && e.target === target)) return false;
      // Cycle pre-check: is `source` reachable FROM `target`? If so, source->target
      // closes a cycle. BFS over the current edge set.
      const adj = new Map<string, string[]>();
      for (const e of edges) {
        const list = adj.get(e.source) ?? [];
        list.push(e.target);
        adj.set(e.source, list);
      }
      const stack = [target];
      const seen = new Set<string>();
      while (stack.length) {
        const cur = stack.pop()!;
        if (cur === source) return false; // target ⇝ source ⇒ adding source->target = cycle
        if (seen.has(cur)) continue;
        seen.add(cur);
        for (const nxt of adj.get(cur) ?? []) stack.push(nxt);
      }
      return true;
    },
    [edges],
  );

  const onConnect = useCallback(
    (params: Connection) => {
      if (!editable || !onGraphOps || !params.source || !params.target) return;
      const source = params.source;
      const target = params.target;
      // Snapshot the PRE-optimistic visual (incl. any prior drags) as the revert
      // target BEFORE we mutate local edges, so a 422 restores exactly this.
      snapshotBeforeMutate();
      // Optimistically add the edge locally for instant feedback.
      const optimistic: Edge = {
        id: `e_${source}_${target}`,
        source,
        target,
        type: 'neonFlow',
        data: { active: true },
      };
      setEdges((eds) => (eds.some((e) => e.id === optimistic.id) ? eds : [...eds, optimistic]));
      void onGraphOps([{ type: 'add_edge', source, target }]).catch((e) => handleOpError(e));
    },
    [editable, onGraphOps, setEdges, snapshotBeforeMutate, handleOpError],
  );

  // ── Delete (node and/or edge) → ONE combined op batch ──────────────────────
  // React Flow v12 fires a SINGLE onDelete with BOTH the deleted nodes AND their
  // auto-collected connected edges (getConnectedEdges) — we previously split this
  // into onNodesDelete→remove_agent and onEdgesDelete→remove_edge, which issued
  // two INDEPENDENT racing POSTs (each read sess.current_graph at entry and wrote
  // the whole graph back → last-writer-wins lost update: the remove_edge POST
  // could overwrite remove_agent's reconnect bridges). Coalescing into one op
  // array makes the engine apply→validate→persist atomically in a single pass.
  const onDelete = useCallback(
    ({ nodes: deletedNodes, edges: deletedEdges }: { nodes: Node<StepNodeData>[]; edges: Edge[] }) => {
      if (!editable || !onGraphOps) return;
      if (deletedNodes.length === 0 && deletedEdges.length === 0) return;
      snapshotBeforeMutate();
      const removedNodeIds = new Set(deletedNodes.map((n) => n.id));
      const ops: GraphOperation[] = [];
      // remove_agent {reconnect:true} already drops the node's incident edges AND
      // bridges incoming→outgoing; so emit remove_edge ONLY for edges NOT incident
      // to a deleted node (pure edge deletions). This keeps the reconnect bridges.
      for (const e of deletedEdges) {
        if (removedNodeIds.has(e.source) || removedNodeIds.has(e.target)) continue;
        ops.push({ type: 'remove_edge', id: e.id });
      }
      for (const n of deletedNodes) {
        ops.push({ type: 'remove_agent', agent_id: n.id, reconnect: true });
      }
      if (ops.length === 0) return;
      void onGraphOps(ops).catch((e) => handleOpError(e));
    },
    [editable, onGraphOps, snapshotBeforeMutate, handleOpError],
  );

  // ── Add node ───────────────────────────────────────────────────────────────
  const addNode = useCallback(
    (archetype: string) => {
      if (!editable || !onGraphOps) return;
      setAddMenuOpen(false);
      // Drop near the viewport centre (screenToFlowPosition of the container centre).
      const rect = containerRef.current?.getBoundingClientRect();
      const center = rect
        ? screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 })
        : { x: 200, y: 200 };
      const name = `${archetype}_${Math.random().toString(36).slice(2, 6)}`;
      snapshotBeforeMutate();
      // needs_spec: TRUE — an editor-added node has a proposal card but NO executable
      // agent_spec yet; flag it so activate can never compile it as a silent noop.
      void onGraphOps([
        { type: 'add_agent', agent: { name, archetype, position: { x: Math.round(center.x), y: Math.round(center.y) }, needs_spec: true } },
      ]).catch((e) => handleOpError(e));
    },
    [editable, onGraphOps, screenToFlowPosition, handleOpError, snapshotBeforeMutate],
  );

  // Distinct archetypes actually present, in canonical legend order.
  const legendArchetypes = useMemo(() => {
    const present = new Set(nodes.map((n) => n.data.archetype));
    return ARCHETYPE_LEGEND.filter((a) => present.has(a));
  }, [nodes]);

  const onNodeClickInternal: NodeMouseHandler<Node<StepNodeData>> = useCallback(
    (_, n) => onNodeClick(n.id),
    [onNodeClick],
  );

  // ── Fullscreen ─────────────────────────────────────────────────────────────
  useEffect(() => {
    const onChange = () => setIsFullscreen(document.fullscreenElement === containerRef.current);
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  const toggleFullscreen = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    if (document.fullscreenElement) {
      void document.exitFullscreen?.();
    } else {
      const req =
        el.requestFullscreen ??
        (el as { webkitRequestFullscreen?: () => Promise<void> }).webkitRequestFullscreen;
      void req?.call(el);
    }
  }, []);

  // ── Export ─────────────────────────────────────────────────────────────────
  const isVirtualized = nodes.length > VIRTUALIZE_THRESHOLD;
  const onExport = useCallback(
    async (format: 'png' | 'svg') => {
      if (isVirtualized) {
        setForceMountAll(true);
        fitView({ padding: 0.15 });
        await new Promise<void>((resolve) =>
          requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
        );
        try {
          await exportDiagram(format, getNodes());
        } finally {
          setForceMountAll(false);
        }
      } else {
        await exportDiagram(format, getNodes());
      }
    },
    [isVirtualized, fitView, getNodes],
  );

  const needsSpecCount = useMemo(() => nodes.filter((n) => n.data.needsSpec).length, [nodes]);
  const lite = edges.length > EDGE_ANIM_BUDGET;

  return {
    containerRef,
    nodes,
    edges,
    editable,
    forceMountAll,
    graphInvalidErrors,
    setGraphInvalidErrors,
    addMenuOpen,
    setAddMenuOpen,
    addNodeArchetypes,
    legendArchetypes,
    needsSpecCount,
    isFullscreen,
    isVirtualized,
    lite,
    onNodesChange,
    onEdgesChangeRaw,
    onNodeDragStop,
    onConnect,
    isValidConnection,
    onDelete,
    onNodeClickInternal,
    addNode,
    toggleFullscreen,
    onExport,
  };
}
