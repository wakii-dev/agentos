import type { Edge, Node } from '@xyflow/react';
import type { GraphOperation } from '@/lib/api';
import { archetypeColorVar } from './statusVisual';
import { layoutWithParallelGroups } from './layout';

// Dimension contract (MUST agree across three places, see neon-flow.css):
//  1. dagre node-size constants below (reserve layout space)
//  2. the rendered node size — `.react-flow__node-neonStep .neon-node` is pinned
//     to NODE_W × NODE_H in neon-flow.css
//  3. the per-node width/height/style hints below (so React Flow reserves the
//     right wrapper size + the MiniMap gets non-degenerate bounds on first paint)
export const NODE_W = 240;
export const NODE_H = 80;
export const EDGE_ANIM_BUDGET = 80;
export const VIRTUALIZE_THRESHOLD = 150;

// A node lacks a REAL persisted position iff its position is the legacy
// designer default {100, 100 + i*120} (the designer hardcodes this; the FE never
// read it back before the editor). We seed-once with dagre only for such nodes;
// a node carrying any other position is treated as user-placed and preserved.
function isLegacyDefaultPosition(pos: { x: number; y: number } | undefined, index: number): boolean {
  if (!pos) return true;
  return pos.x === 100 && pos.y === 100 + index * 120;
}

export interface NeonOrchestrationAgent {
  id: string;
  name: string;
  archetype: string;
  mission: string;
}

// A graph node as carried in the reducer's GraphData.nodes (the shape the page
// passes in): position + type live at the TOP level (not under `data`), having
// been normalised out of the raw current_graph DSL by handleGraphUpdate/teamGet.
// The editor is SEEDED from these (not derived from `agents`), so positions and
// node kinds round-trip and dragged nodes never snap back.
export interface OrchestrationGraphNode {
  id: string;
  label?: string;
  type?: string;
  position?: { x: number; y: number };
  needs_spec?: boolean;
  parallel_group?: string;
}

export interface NeonOrchestrationDiagramProps {
  agents: NeonOrchestrationAgent[];
  orchestration: {
    nodes?: OrchestrationGraphNode[];
    edges: Array<{ source: string; target: string }>;
    parallel_groups: string[][];
  };
  onNodeClick: (id: string) => void;
  /** Apply a batch of deterministic graph ops (drag/connect/delete/add). The page
   *  POSTs them and dispatches the returned current_graph. When omitted the
   *  diagram is read-only (presentation mode — back-compat). */
  onGraphOps?: (ops: GraphOperation[]) => Promise<void>;
  /** Archetype ids valid for a newly-added node (so it is bindable). When present
   *  with onGraphOps, the add-node palette renders. */
  addNodeArchetypes?: string[];
}

function cleanMission(mission: string): string {
  // The node clamps to 2 lines in CSS (.neon-node__sub--clamp2); pass the full
  // first paragraph (strip a leading bullet) instead of hard-cutting at 60 chars,
  // so a longer mission wraps rather than getting silently truncated mid-word (V1).
  return mission.split('\n')[0]?.replace(/^[•\-]\s*/, '').trim() || '';
}

export type StepNodeData = {
  label: string;
  archetype: string;
  desc: string;
  mission: string;
  needsSpec?: boolean;
};

/** Build the controlled node/edge sets from the full graph (positions + type)
 *  joined with the agents list (name/archetype/mission for display). When a node
 *  lacks a real persisted position we lay the whole graph out with dagre (seed),
 *  and report which ids were seeded so the caller can persist them. */
export function buildSeeded(
  agents: NeonOrchestrationAgent[],
  graphNodes: OrchestrationGraphNode[] | undefined,
  edgePairs: Array<{ source: string; target: string }>,
  parallelGroups: string[][],
): { nodes: Node<StepNodeData>[]; edges: Edge[]; seededIds: string[] } {
  const agentById = new Map(agents.map((a) => [a.id, a]));

  // Prefer the full graph nodes (carry position + type). Fall back to agents when
  // the graph has no nodes yet (first propose paint before current_graph syncs).
  const baseNodes: OrchestrationGraphNode[] = (graphNodes && graphNodes.length)
    ? graphNodes
    : agents.map((a) => ({ id: a.id, type: a.archetype, label: a.name }));

  const rfNodes: Node<StepNodeData>[] = baseNodes.map((gn, i) => {
    const agent = agentById.get(gn.id);
    const label = gn.label || agent?.name || gn.id;
    const archetype = gn.type || agent?.archetype || 'transform';
    const mission = agent?.mission || '';
    const persisted = gn.position && !isLegacyDefaultPosition(gn.position, i) ? gn.position : null;
    return {
      id: gn.id,
      type: 'neonStep',
      position: persisted ?? { x: 0, y: 0 },
      width: NODE_W,
      height: NODE_H,
      style: { width: NODE_W, height: NODE_H },
      data: { label, archetype, desc: cleanMission(mission), mission, needsSpec: gn.needs_spec },
      draggable: true,
      selectable: true,
    };
  });

  const archetypeById = new Map(rfNodes.map((n) => [n.id, n.data.archetype]));
  const rfEdges: Edge[] = edgePairs.map((e) => ({
    id: `e_${e.source}_${e.target}`,
    source: e.source,
    target: e.target,
    type: 'neonFlow',
    data: { color: archetypeColorVar(archetypeById.get(e.source) ?? ''), active: true },
  }));

  // Which nodes need a layout seed (no real persisted position)?
  const seededIds = baseNodes
    .filter((gn, i) => !(gn.position && !isLegacyDefaultPosition(gn.position, i)))
    .map((gn) => gn.id);

  // Only run dagre if at least one node needs seeding; otherwise keep persisted
  // positions verbatim (user drags WIN — never re-layout placed nodes).
  if (seededIds.length === 0) {
    return { nodes: rfNodes, edges: rfEdges, seededIds };
  }
  const laidOut = layoutWithParallelGroups(rfNodes, rfEdges, parallelGroups, {
    nodeW: NODE_W,
    nodeH: NODE_H,
    nodesep: 30,
    ranksep: 60,
  }) as Node<StepNodeData>[];
  // For a node that DID have a persisted position, keep it; only seeded nodes take
  // the dagre position. (Mixed graphs: most are placed, one new node is seeded.)
  const seededSet = new Set(seededIds);
  const merged = laidOut.map((n, i) => {
    if (seededSet.has(n.id)) return n;
    return rfNodes[i];
  });
  return { nodes: merged, edges: rfEdges, seededIds };
}
