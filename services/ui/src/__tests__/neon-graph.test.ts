/**
 * Neon-flow pure helpers — graph lineage + status/archetype token mapping.
 */
import { describe, it, expect } from 'vitest';
import { buildAdjacency, lineageOf } from '@/components/neon-flow/graph';
import {
  statusOf,
  dotClass,
  statusColorVar,
  archetypeColorVar,
} from '@/components/neon-flow/statusVisual';

const edges = [
  { from: 'a', to: 'b' },
  { from: 'b', to: 'c' },
  { from: 'b', to: 'd' },
];

describe('neon graph', () => {
  it('builds adjacency in both directions', () => {
    const adj = buildAdjacency(edges);
    expect(adj.forward.get('b')).toEqual(['c', 'd']);
    expect(adj.backward.get('c')).toEqual(['b']);
  });

  it('lineageOf includes the node + all upstream + downstream', () => {
    const adj = buildAdjacency(edges);
    expect([...lineageOf('b', adj)].sort()).toEqual(['a', 'b', 'c', 'd']);
  });

  it('lineageOf is safe on cycles', () => {
    const adj = buildAdjacency([
      { from: 'a', to: 'b' },
      { from: 'b', to: 'a' },
    ]);
    expect([...lineageOf('a', adj)].sort()).toEqual(['a', 'b']);
  });
});

describe('neon statusVisual', () => {
  it('normalises unknown status to pending', () => {
    expect(statusOf('weird')).toBe('pending');
    expect(statusOf('running')).toBe('running');
  });

  it('picks shape class + token colors (no hardcoded hex)', () => {
    expect(dotClass('failed')).toContain('neon-dot--failed');
    expect(statusColorVar('running')).toBe('var(--accent)');
    expect(statusColorVar('succeeded')).toBe('var(--status-ok)');
    expect(archetypeColorVar('approval')).toBe('var(--status-err)');
    expect(archetypeColorVar('unknown')).toBe('var(--status-neutral)');
  });
});
