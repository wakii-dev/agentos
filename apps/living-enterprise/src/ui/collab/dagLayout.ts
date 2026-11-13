/**
 * Layered DAG layout for mission steps (pure, tested). Depth = longest path from a source step;
 * depth → row (vertical flow suits the 400 px column), index within the row → column, rows are
 * centred. Edges are cubic curves from a parent's bottom centre to the child's top centre.
 */
import type { MissionStep } from "@/domain/types";

export interface DagNode { id: string; depth: number; col: number; x: number; y: number }
export interface DagEdge { from: string; to: string; path: string; x1: number; y1: number; x2: number; y2: number; c1y: number; c2y: number }
export interface DagLayout { nodes: DagNode[]; edges: DagEdge[]; width: number; height: number; nodeW: number; nodeH: number }

export interface DagOptions {
  /** Fixed node width, or the minimum when `fitWidth` is set. */
  nodeW?: number;
  /** Widen nodes so the widest row fills this width (up to `maxNodeW`). */
  fitWidth?: number;
  maxNodeW?: number;
  nodeH?: number; gapX?: number; gapY?: number; minWidth?: number; padding?: number;
}

/** Longest-path depth per step; throws on a cycle (a scripted mission must be acyclic). */
export function stepDepths(steps: readonly MissionStep[]): Map<string, number> {
  const byId = new Map(steps.map((s) => [s.id, s] as const));
  const depth = new Map<string, number>();
  const visiting = new Set<string>();
  const visit = (id: string): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    if (visiting.has(id)) throw new Error(`dagLayout: cycle through step "${id}"`);
    visiting.add(id);
    const s = byId.get(id);
    if (!s) throw new Error(`dagLayout: unknown step "${id}"`);
    const d = s.inputs.length ? 1 + Math.max(...s.inputs.map(visit)) : 0;
    visiting.delete(id);
    depth.set(id, d);
    return d;
  };
  for (const s of steps) visit(s.id);
  return depth;
}

export function layoutDag(steps: readonly MissionStep[], opts: DagOptions = {}): DagLayout {
  const nodeH = opts.nodeH ?? 46;
  const gapX = opts.gapX ?? 14;
  const gapY = opts.gapY ?? 34;
  const padding = opts.padding ?? 8;
  const depths = stepDepths(steps);
  const levels: string[][] = [];
  for (const s of steps) {
    const d = depths.get(s.id) ?? 0;
    (levels[d] ??= []).push(s.id);
  }
  const widest = levels.reduce((m, l) => Math.max(m, l.length), 0);
  const minNodeW = opts.nodeW ?? 150;
  const nodeW = opts.fitWidth !== undefined && widest > 0
    ? Math.min(opts.maxNodeW ?? 280, Math.max(minNodeW, (opts.fitWidth - padding * 2 - gapX * (widest - 1)) / widest))
    : minNodeW;
  const rowW = (n: number) => n * nodeW + (n - 1) * gapX;
  const width = Math.max(opts.minWidth ?? 0, rowW(widest) + padding * 2);
  const nodes: DagNode[] = [];
  const pos = new Map<string, DagNode>();
  levels.forEach((ids, depth) => {
    const startX = (width - rowW(ids.length)) / 2;
    ids.forEach((id, col) => {
      const n: DagNode = { id, depth, col, x: startX + col * (nodeW + gapX), y: padding + depth * (nodeH + gapY) };
      nodes.push(n);
      pos.set(id, n);
    });
  });
  const edges: DagEdge[] = [];
  for (const s of steps) {
    const to = pos.get(s.id);
    if (!to) continue;
    for (const dep of s.inputs) {
      const from = pos.get(dep);
      if (!from) continue;
      const x1 = from.x + nodeW / 2;
      const y1 = from.y + nodeH;
      const x2 = to.x + nodeW / 2;
      const y2 = to.y;
      const c1y = y1 + gapY / 2;
      const c2y = y2 - gapY / 2;
      edges.push({ from: dep, to: s.id, x1, y1, x2, y2, c1y, c2y, path: `M${x1},${y1} C${x1},${c1y} ${x2},${c2y} ${x2},${y2}` });
    }
  }
  const height = padding * 2 + levels.length * nodeH + Math.max(0, levels.length - 1) * gapY;
  return { nodes, edges, width, height, nodeW, nodeH };
}

/** Point on the edge's cubic Bézier at `u` ∈ [0, 1] (for the travelling handoff dot). */
export function pointOnEdge(e: DagEdge, u: number): { x: number; y: number } {
  const k = 1 - u;
  const b = (p0: number, p1: number, p2: number, p3: number) => k * k * k * p0 + 3 * k * k * u * p1 + 3 * k * u * u * p2 + u * u * u * p3;
  return { x: b(e.x1, e.x1, e.x2, e.x2), y: b(e.y1, e.c1y, e.c2y, e.y2) };
}
