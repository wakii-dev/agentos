import { describe, expect, it } from 'vitest';
import { computeMissingOfflineUploads, normalizeColumnMap } from './runNewDerivations';

describe('normalizeColumnMap', () => {
  it('normalizes absent and malformed form values to the canonical shape', () => {
    expect(normalizeColumnMap(undefined)).toEqual({ cqt: {}, bi: {} });
    expect(normalizeColumnMap({ cqt: null, bi: 'invalid' })).toEqual({ cqt: {}, bi: {} });
  });

  it('preserves both mapping domains without sharing their mutable objects', () => {
    const input = { cqt: { taxCode: 'mst' }, bi: { revenue: 'sales' } };
    const result = normalizeColumnMap(input);
    expect(result).toEqual(input);
    expect(result.cqt).not.toBe(input.cqt);
    expect(result.bi).not.toBe(input.bi);
  });
});

describe('computeMissingOfflineUploads', () => {
  const workflow = {
    id: 'wf-tax', name: 'Tax', inputs: [
      { name: 'required_file', type: 'file[]', required: true },
      { name: 'optional_file', type: 'file', required: false },
    ],
  };

  it('gates only required upload fields in session-gated offline mode', () => {
    expect(computeMissingOfflineUploads(workflow, true, false, {})).toEqual(['required_file']);
    expect(computeMissingOfflineUploads(workflow, true, false, { required_file: ['key'] })).toEqual([]);
  });

  it('does not arm the offline gate for live or generic runs', () => {
    expect(computeMissingOfflineUploads(workflow, true, true, {})).toEqual([]);
    expect(computeMissingOfflineUploads(workflow, false, false, {})).toEqual([]);
  });
});
