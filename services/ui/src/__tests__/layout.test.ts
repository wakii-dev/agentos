/**
 * Pure-function tests for the shared orchestration layout helper.
 *
 * jsdom does NOT measure layout, but this helper is a PURE dagre computation
 * (no DOM), so we can assert directly on the returned node positions + the
 * virtual-edge contract. Covers:
 *  - grouped ids land on the SAME rank (same y)
 *  - edges-only fallback when groups = [] (no throw, normal DAG)
 *  - synthetic constraint edges NEVER leak into the rendered edge set
 *  - unknown / stale group ids are ignored (no throw)
 */
import { describe, it, expect } from 'vitest';
import type { Node, Edge } from '@xyflow/react';
import { layoutWithParallelGroups, isVirtualConstraintEdge } from '@/components/neon-flow/layout';

const NODE_W = 240;
const NODE_H = 64;
const DIMS = { nodeW: NODE_W, nodeH: NODE_H, nodesep: 30, ranksep: 60 };

function mkNodes(ids: string[]): Node[] {
  return ids.map((id) => ({
    id,
    position: { x: 0, y: 0 },
    width: NODE_W,
    height: NODE_H,
    data: {},
  }));
}

// a1,a2 roots; a3 depends on both; a4 depends on a3.
const EDGES: Edge[] = [
  { id: 'e1', source: 'a1', target: 'a3' },
  { id: 'e2', source: 'a2', target: 'a3' },
  { id: 'e3', source: 'a3', target: 'a4' },
];

describe('layoutWithParallelGroups', () => {
  it('places grouped ids on the SAME rank (same y within NODE_H/2)', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    // Force a3 onto a1's rank via an explicit group even though a3 is deeper.
    const out = layoutWithParallelGroups(nodes, EDGES, [['a1', 'a2', 'a3']], DIMS);
    const byId = new Map(out.map((n) => [n.id, n.position]));
    const ys = ['a1', 'a2', 'a3'].map((id) => byId.get(id)!.y);
    const maxSpread = Math.max(...ys) - Math.min(...ys);
    expect(maxSpread).toBeLessThanOrEqual(NODE_H / 2);
  });

  it('snaps a same-rank pair to one row', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    const out = layoutWithParallelGroups(nodes, EDGES, [['a1', 'a2']], DIMS);
    const byId = new Map(out.map((n) => [n.id, n.position]));
    expect(byId.get('a1')!.y).toBe(byId.get('a2')!.y);
  });

  // Global no-overlap invariant helper: no two boxes collide on BOTH axes.
  function assertNoOverlap(out: Node[]): void {
    for (let i = 0; i < out.length; i++) {
      for (let j = i + 1; j < out.length; j++) {
        const a = out[i].position;
        const b = out[j].position;
        const dx = Math.abs(a.x - b.x);
        const dy = Math.abs(a.y - b.y);
        expect(dx >= NODE_W || dy >= NODE_H).toBe(true);
      }
    }
  }

  it('(reproduction-1) chain a1->a2->a3 + group [a1,a3]: a2 shares the snapped row but does NOT overlap', () => {
    // a2 is a NON-member that lands on the row the group snaps to (the midpoint
    // rank). The de-overlap must consider a2, not just the members, or a member
    // lands on top of it. Regression guard for layout.ts row sweep.
    const nodes = mkNodes(['a1', 'a2', 'a3']);
    const chain: Edge[] = [
      { id: 'c1', source: 'a1', target: 'a2' },
      { id: 'c2', source: 'a2', target: 'a3' },
    ];
    const out = layoutWithParallelGroups(nodes, chain, [['a1', 'a3']], DIMS);
    const byId = new Map(out.map((n) => [n.id, n.position]));
    // a1 & a3 (members) share one row.
    expect(Math.abs(byId.get('a1')!.y - byId.get('a3')!.y)).toBeLessThanOrEqual(NODE_H / 2);
    // a2 (non-member) ended up on the same row — and is NOT overlapped.
    expect(Math.abs(byId.get('a2')!.y - byId.get('a1')!.y)).toBeLessThanOrEqual(NODE_H / 2);
    assertNoOverlap(out);
  });

  it('(reproduction-2) three roots sharing a leaf + group [a1,a3]: non-member root a2 is not overlapped', () => {
    // a1,a2,a3 are roots on one organic rank; group covers only a1 & a3. a2 sits
    // between them at dagre x; respacing only members around their centroid would
    // drop one onto a2. The whole-row sweep must keep all three apart.
    const nodes = mkNodes(['a1', 'a2', 'a3', 'leaf']);
    const fan: Edge[] = [
      { id: 'f1', source: 'a1', target: 'leaf' },
      { id: 'f2', source: 'a2', target: 'leaf' },
      { id: 'f3', source: 'a3', target: 'leaf' },
    ];
    const out = layoutWithParallelGroups(nodes, fan, [['a1', 'a3']], DIMS);
    assertNoOverlap(out);
  });

  it('falls back to edge-only layout when groups = [] (no throw, DAG preserved)', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    let out: Node[] = [];
    expect(() => {
      out = layoutWithParallelGroups(nodes, EDGES, [], DIMS);
    }).not.toThrow();
    expect(out.length).toBe(4);
    const byId = new Map(out.map((n) => [n.id, n.position]));
    // a1 (root) must sit on an earlier rank than a4 (leaf): smaller y.
    expect(byId.get('a1')!.y).toBeLessThan(byId.get('a4')!.y);
    // roots a1 & a2 share the root rank organically.
    expect(byId.get('a1')!.y).toBe(byId.get('a2')!.y);
  });

  it('falls back when groups is undefined', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    expect(() => layoutWithParallelGroups(nodes, EDGES, undefined, DIMS)).not.toThrow();
  });

  it('ignores unknown / stale group ids without throwing', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    let out: Node[] = [];
    expect(() => {
      // 'ghost' and 'stale' do not exist as nodes — must be skipped, not throw.
      out = layoutWithParallelGroups(nodes, EDGES, [['a1', 'ghost', 'a2'], ['stale']], DIMS);
    }).not.toThrow();
    expect(out.length).toBe(4);
    // The real members of the partially-unknown group still align.
    const byId = new Map(out.map((n) => [n.id, n.position]));
    expect(byId.get('a1')!.y).toBe(byId.get('a2')!.y);
  });

  it('returns ONLY real nodes — virtual constraint edges never appear as nodes', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    const out = layoutWithParallelGroups(nodes, EDGES, [['a1', 'a2']], DIMS);
    expect(out.map((n) => n.id).sort()).toEqual(['a1', 'a2', 'a3', 'a4']);
    // No returned node carries a synthetic id.
    expect(out.some((n) => isVirtualConstraintEdge(n.id))).toBe(false);
  });

  it('does not mutate the caller edge array (virtual edges live only in dagre)', () => {
    const nodes = mkNodes(['a1', 'a2', 'a3', 'a4']);
    const edges: Edge[] = EDGES.map((e) => ({ ...e }));
    const before = edges.length;
    layoutWithParallelGroups(nodes, edges, [['a1', 'a2']], DIMS);
    expect(edges.length).toBe(before);
    expect(edges.some((e) => isVirtualConstraintEdge(e.id))).toBe(false);
  });

  it('returns the input unchanged for an empty node set', () => {
    expect(layoutWithParallelGroups([], EDGES, [['a1', 'a2']], DIMS)).toEqual([]);
  });

  it('isVirtualConstraintEdge only flags the synthetic prefix', () => {
    expect(isVirtualConstraintEdge('__virtual_pg_0')).toBe(true);
    expect(isVirtualConstraintEdge('e_a1_a2_0')).toBe(false);
  });
});
