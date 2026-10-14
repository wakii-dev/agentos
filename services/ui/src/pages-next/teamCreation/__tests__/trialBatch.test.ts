import { describe, it, expect } from 'vitest';
import { computeFrontierBatches, frontierBatchIndex } from '../trialBatch';

/**
 * TD-0094 — pin the frontier-batching helpers in their new leaf home. They were moved
 * VERBATIM out of the TeamCreation page component so a trial hook can import them without a
 * host↔hook import cycle. These cases mirror the R-12 coverage in TeamCreationRunMode.test but
 * source the functions directly from the leaf module (proving it stands alone).
 */
const A = { id: 'a' };
const B = { id: 'b' };
const C = { id: 'c' };

describe('trialBatch — frontier batching (TD-0094 leaf module)', () => {
  it('independent agents (no edges) collapse into one concurrent batch', () => {
    expect(computeFrontierBatches([A, B, C], [])).toEqual([['a', 'b', 'c']]);
  });

  it('a chain A->B->C is three sequential batches', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
    expect(computeFrontierBatches([A, B, C], edges)).toEqual([['a'], ['b'], ['c']]);
  });

  it('frontierBatchIndex maps each agent to its 1-based batch', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }];
    const idx = frontierBatchIndex([A, B, C], edges);
    expect(idx.get('a')).toBe(1);
    expect(idx.get('b')).toBe(2);
    expect(idx.get('c')).toBe(3);
  });

  it('a cyclic graph degrades to a single total batch (never throws)', () => {
    const edges = [{ source: 'a', target: 'b' }, { source: 'b', target: 'a' }];
    expect(computeFrontierBatches([A, B], edges).flat().sort()).toEqual(['a', 'b']);
  });
});
