import { describe, expect, it } from 'vitest';
import { ancestorIds } from '@/components/builder/BuilderCanvas';

describe('ancestorIds', () => {
  it('returns direct and transitive ancestors but excludes unrelated sinks', () => {
    const edges = [
      { id: 'e1', source: 'persist-ancestor', target: 'middle' },
      { id: 'e2', source: 'middle', target: 'read' },
      { id: 'e3', source: 'persist-unrelated', target: 'other' },
    ];
    expect([...ancestorIds('read', edges)]).toEqual(expect.arrayContaining([
      'middle', 'persist-ancestor',
    ]));
    expect(ancestorIds('read', edges).has('persist-unrelated')).toBe(false);
  });
});
