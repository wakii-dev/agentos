// syncAggregationsFromMap — keeps the op-shaped `aggregations` list in lock-step with the
// `agg` map the GroupPicker edits. Guards the "added a column to the group but it still
// errored" bug: the builder PREFERS `aggregations`, so a stale list shadowed the map edit.
import { describe, it, expect } from 'vitest';
import { syncAggregationsFromMap } from '@/pages-next/teamCreation/opChainHelpers';

describe('syncAggregationsFromMap', () => {
  it('adds a NEW map column to the list with a clean `as` (= field, not func_field)', () => {
    const prev = [
      { field: 'DebitAmount', func: 'sum', as: 'DebitAmount' },
      { field: 'DocDate', func: 'first', as: 'DocDate' },
    ];
    const map = { DebitAmount: 'sum', DocDate: 'first', DocNoRSA: 'first' };
    const out = syncAggregationsFromMap(map, prev);
    expect(out).toContainEqual({ field: 'DocNoRSA', func: 'first', as: 'DocNoRSA' });
    expect(out).toHaveLength(3);
  });

  it('PRESERVES an existing output name (`as`) for a retained column', () => {
    const prev = [{ field: 'Amt', func: 'sum', as: 'Total' }];  // custom output name
    const out = syncAggregationsFromMap({ Amt: 'sum' }, prev);
    expect(out).toEqual([{ field: 'Amt', func: 'sum', as: 'Total' }]);
  });

  it('DROPS a column removed from the map (the list follows the map)', () => {
    const prev = [
      { field: 'A', func: 'sum', as: 'A' },
      { field: 'B', func: 'first', as: 'B' },
    ];
    const out = syncAggregationsFromMap({ A: 'sum' }, prev);  // B removed in the map
    expect(out).toEqual([{ field: 'A', func: 'sum', as: 'A' }]);
  });

  it('applies a changed func while keeping the preserved `as`', () => {
    const prev = [{ field: 'A', func: 'sum', as: 'A' }];
    const out = syncAggregationsFromMap({ A: 'first' }, prev);
    expect(out).toEqual([{ field: 'A', func: 'first', as: 'A' }]);
  });

  it('accepts the extractor `column` alias as the field key when preserving `as`', () => {
    const prev = [{ column: 'A', func: 'sum', as: 'Clean' }];
    const out = syncAggregationsFromMap({ A: 'sum' }, prev);
    expect(out).toEqual([{ field: 'A', func: 'sum', as: 'Clean' }]);
  });

  it('treats a missing/invalid prev list as empty → clean `as` for every column', () => {
    expect(syncAggregationsFromMap({ A: 'sum', B: 'max' }, undefined)).toEqual([
      { field: 'A', func: 'sum', as: 'A' },
      { field: 'B', func: 'max', as: 'B' },
    ]);
  });
});
