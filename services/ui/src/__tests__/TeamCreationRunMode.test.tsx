// teams-unified-flow R-08 (parallel/sequential authoring writes EDGES) + R-12 (trial
// preview mirrors the runtime frontier batching). Pure unit coverage of the exported
// edge-topology helpers — no render, no API. These are the load-bearing logic the
// orchestrate run-mode control + the trial concurrent-badge derive from.
import { describe, it, expect } from 'vitest';
import {
  currentRunMode,
  edgeOpsForRunMode,
  computeFrontierBatches,
  frontierBatchIndex,
} from '@/pages-next/TeamCreation';

const A = { id: 'a' };
const B = { id: 'b' };
const C = { id: 'c' };

describe('R-08 currentRunMode', () => {
  it('a single agent reads as sequential (degenerate)', () => {
    expect(currentRunMode([A], [])).toBe('sequential');
  });

  it('no edges between agents => parallel (frontier runs them together)', () => {
    expect(currentRunMode([A, B, C], [])).toBe('parallel');
  });

  it('a single chain A->B->C => sequential', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
    expect(currentRunMode([A, B, C], edges)).toBe('sequential');
  });

  it('a fan-out (A->B, A->C) => mixed (not a single chain)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }];
    expect(currentRunMode([A, B, C], edges)).toBe('mixed');
  });

  it('ignores edges to/from non-agent (gate/barrier) nodes when classifying', () => {
    // a->b chain among agents; a gate node 'g' edge is not an agent-agent edge.
    const edges = [{ source: 'a', target: 'b' }, { source: 'g', target: 'b' }];
    expect(currentRunMode([A, B], edges)).toBe('sequential');
  });
});

describe('R-08 edgeOpsForRunMode (writes EDGES only)', () => {
  it('parallel => removes every agent-agent edge, adds none', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
    const ops = edgeOpsForRunMode([A, B, C], edges, 'parallel');
    expect(ops.filter((o) => o.type === 'remove_edge')).toHaveLength(2);
    expect(ops.some((o) => o.type === 'add_edge')).toBe(false);
  });

  it('sequential from a parallel team => adds the A->B->C chain', () => {
    const ops = edgeOpsForRunMode([A, B, C], [], 'sequential');
    const adds = ops.filter((o) => o.type === 'add_edge') as Array<{ source: string; target: string }>;
    expect(adds).toEqual([
      { type: 'add_edge', source: 'a', target: 'b' },
      { type: 'add_edge', source: 'b', target: 'c' },
    ]);
  });

  it('sequential rebuilds from a clean slate (drops a custom fan-out first)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }];
    const ops = edgeOpsForRunMode([A, B, C], edges, 'sequential');
    // both existing edges removed, then the linear chain added
    expect(ops.filter((o) => o.type === 'remove_edge')).toHaveLength(2);
    expect(ops.filter((o) => o.type === 'add_edge')).toHaveLength(2);
  });

  it('leaves barrier/gate edges untouched (only agent-agent edges are rewritten)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'g', target: 'b' }];
    const ops = edgeOpsForRunMode([A, B], edges, 'parallel');
    // only the a->b agent-agent edge is removed; the gate edge g->b is never emitted
    expect(ops).toEqual([{ type: 'remove_edge', source: 'a', target: 'b' }]);
  });
});

describe('R-12 computeFrontierBatches / frontierBatchIndex', () => {
  it('independent agents land in ONE concurrent batch', () => {
    expect(computeFrontierBatches([A, B, C], [])).toEqual([['a', 'b', 'c']]);
  });

  it('a chain produces one agent per batch (strict order)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
    expect(computeFrontierBatches([A, B, C], edges)).toEqual([['a'], ['b'], ['c']]);
  });

  it('a fan-out runs B and C concurrently AFTER A (mirrors _run_frontier)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }];
    const batches = computeFrontierBatches([A, B, C], edges);
    expect(batches[0]).toEqual(['a']);
    expect(new Set(batches[1])).toEqual(new Set(['b', 'c']));
  });

  it('frontierBatchIndex maps each agent to its 1-based batch', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }];
    const idx = frontierBatchIndex([A, B, C], edges);
    expect(idx.get('a')).toBe(1);
    expect(idx.get('b')).toBe(2);
    expect(idx.get('c')).toBe(2);
  });

  it('a cyclic/broken graph degrades to a single batch, never throws', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'a' }];
    const batches = computeFrontierBatches([A, B], edges);
    expect(batches.flat().sort()).toEqual(['a', 'b']);
  });
});
