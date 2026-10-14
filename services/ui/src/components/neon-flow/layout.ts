import dagre from '@dagrejs/dagre';
import type { Node, Edge } from '@xyflow/react';

/**
 * Shared dagre layout for the orchestration diagrams (Neon + classic).
 *
 * Both views previously duplicated an identical dagre TB layout that ignored
 * `parallel_groups` (it only fed explicit edges to dagre, with a "deferred"
 * comment). This helper is the single source of truth for orchestration layout
 * AND it honours parallel groups so nodes the backend marks as concurrent land
 * on the SAME rank (row).
 *
 * Algorithm:
 *  1. Build a dagre TB graph from the real edges and run layout (as before).
 *  2. For each parallel group, SNAP every member to the group's MEDIAN y so they
 *     truly share one row (this both biases concurrent agents onto a rank and
 *     erases any rank-internal drift dagre left behind).
 *  3. De-overlap that ENTIRE row horizontally — not just the snapped members but
 *     every node dagre already placed on the same y. The backend's
 *     _find_parallel_groups groups by identical predecessor set and does NOT
 *     guarantee a group covers every node on its organic rank, so a non-member
 *     can legitimately share the row; spacing only the members around their
 *     centroid would let a member land on top of that non-member. A single
 *     left-to-right sweep over the whole row enforces nodeW+nodesep between every
 *     adjacent pair, so the no-overlap invariant the dimension tests assert holds
 *     globally.
 *
 * Why post-layout snap instead of dagre "same-rank constraint edges": a zero
 * minlen constraint edge makes dagre emit a same-rank edge with NO `points`
 * array, which crashes its translate pass (`edge.points.forEach`). Doing the
 * row assignment ourselves is deterministic and avoids that internal landmine.
 *
 * Empty / undefined groups → graceful fallback to the plain edge-only layout
 * (no regression vs. today). Unknown/stale member ids (a real backend↔client
 * id-mismatch risk) are filtered out via the laid-out id set, never throwing.
 * The per-node width/height/style hints are NOT touched here — callers own the
 * dimension contract; we only set `position`.
 */

/**
 * Prefix reserved for any synthetic constraint edge. These never enter the
 * rendered React Flow edge set (callers build edges from real orchestration
 * data, never from the dagre graph), so {@link isVirtualConstraintEdge} is a
 * belt-and-suspenders guard and always returns false for real edge ids.
 */
const VIRTUAL_EDGE_PREFIX = '__virtual_pg_';

export interface LayoutDims {
  /** Node width reserved in dagre AND used to centre the node (x - width/2). */
  nodeW: number;
  /** Node height reserved in dagre AND used to centre the node (y - height/2). */
  nodeH: number;
  /** Horizontal separation between nodes on the same rank. */
  nodesep?: number;
  /** Vertical separation between ranks. */
  ranksep?: number;
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid];
}

/**
 * Lay out `nodes` with dagre (TB), then honour `parallelGroups` by snapping each
 * group's members to a shared row and de-overlapping them. Returns NEW node
 * objects with updated `position`; all other node fields (width/height/style/
 * data) are preserved by spread.
 */
export function layoutWithParallelGroups(
  nodes: Node[],
  edges: Edge[],
  parallelGroups: string[][] | undefined,
  dims: LayoutDims,
): Node[] {
  if (nodes.length === 0) return nodes;
  const { nodeW, nodeH, nodesep = 30, ranksep = 60 } = dims;

  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: 'TB', nodesep, ranksep });
  g.setDefaultEdgeLabel(() => ({}));
  nodes.forEach((n) => g.setNode(n.id, { width: nodeW, height: nodeH }));
  edges.forEach((e) => g.setEdge(e.source, e.target));
  dagre.layout(g);

  const positioned = nodes.map((n) => {
    const pos = g.node(n.id);
    if (!pos) return n;
    return { ...n, position: { x: pos.x - nodeW / 2, y: pos.y - nodeH / 2 } };
  });

  // Only consider groups with ≥2 members; smaller/empty groups are no-ops and the
  // whole layout falls back to the plain dagre result (today's behaviour).
  const groups = (parallelGroups ?? []).filter((grp) => Array.isArray(grp) && grp.length >= 2);
  if (groups.length === 0) return positioned;

  const byId = new Map(positioned.map((n) => [n.id, n]));
  const step = nodeW + nodesep;
  // Tolerance for "same row": dagre/median can leave sub-pixel drift, so compare
  // y within half a node height (the same slack the dimension tests use).
  const sameRowEps = nodeH / 2;

  for (const group of groups) {
    // Resolve to laid-out nodes; unknown/stale ids simply drop out here (no throw).
    const members = group.map((id) => byId.get(id)).filter((n): n is Node => !!n);
    if (members.length < 2) continue;

    // 1) Same row: pin every member to the group's median y.
    const rowY = median(members.map((n) => n.position.y));
    members.forEach((n) => {
      n.position = { x: n.position.x, y: rowY };
    });

    // 2) De-overlap the WHOLE row, not just the members. A non-member can already
    //    sit on rowY (the backend does not guarantee a group covers every node on
    //    its rank), so re-spacing only the members around their centroid could
    //    drop a member onto that non-member. Instead collect every node now on
    //    rowY (members + any node dagre placed there), order left-to-right, and
    //    sweep once: keep each node where it is unless it is closer than `step`
    //    to its left neighbour, in which case push it right by exactly the
    //    shortfall. This preserves dagre's relative ordering, keeps the row
    //    roughly in place, and guarantees nodeW+nodesep between every pair.
    const rowNodes = positioned
      .filter((n) => Math.abs(n.position.y - rowY) <= sameRowEps)
      .sort((a, b) => a.position.x - b.position.x);
    if (rowNodes.length < 2) continue;

    // Pin the whole row to a single y so the sweep operates on one rank.
    rowNodes.forEach((n) => {
      n.position = { x: n.position.x, y: rowY };
    });
    for (let i = 1; i < rowNodes.length; i++) {
      const prev = rowNodes[i - 1].position.x;
      const minX = prev + step;
      if (rowNodes[i].position.x < minX) {
        rowNodes[i].position = { x: minX, y: rowY };
      }
    }
  }
  return positioned;
}

/**
 * Returns true when `edgeId` is one of the synthetic constraint-edge ids reserved
 * by this module. Real orchestration edges never use this prefix, so callers can
 * use it as a defensive filter to guarantee no synthetic edge ever renders.
 */
export function isVirtualConstraintEdge(edgeId: string): boolean {
  return edgeId.startsWith(VIRTUAL_EDGE_PREFIX);
}
