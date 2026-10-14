import { describe, it, expect } from 'vitest';
import {
  isRelativeDescriptor,
  composeRelative,
  parseRelative,
} from '@/components/schedule/RelativeDateInputs';

describe('relative-date helpers', () => {
  it('isRelativeDescriptor detects descriptor objects', () => {
    expect(isRelativeDescriptor({ relative: 'D-1' })).toBe(true);
    expect(isRelativeDescriptor({ relative: 'M-1:EOM', format: 'dd/MM/yyyy' })).toBe(true);
    expect(isRelativeDescriptor({ relative: '' })).toBe(false);
    expect(isRelativeDescriptor({ relative: '   ' })).toBe(false);
    expect(isRelativeDescriptor('08/07/2026')).toBe(false);
    expect(isRelativeDescriptor(null)).toBe(false);
    expect(isRelativeDescriptor({ from: 'x' })).toBe(false);
  });

  it('composeRelative builds tokens (offset 0 explicit, anchor appended)', () => {
    expect(composeRelative('D', -1, '')).toBe('D-1');
    expect(composeRelative('D', -2, '')).toBe('D-2');
    expect(composeRelative('W', -1, '')).toBe('W-1');
    expect(composeRelative('M', 0, 'SOM')).toBe('M0:SOM');
    expect(composeRelative('M', -1, 'EOM')).toBe('M-1:EOM');
    expect(composeRelative('Y', -1, 'SOY')).toBe('Y-1:SOY');
    expect(composeRelative('D', 1, '')).toBe('D1');
  });

  it('parseRelative round-trips composeRelative', () => {
    for (const [unit, offset, anchor] of [
      ['D', -1, ''], ['D', -2, ''], ['W', -1, ''], ['M', -1, 'EOM'], ['Y', -1, 'SOY'], ['M', 0, 'SOM'],
    ] as const) {
      const token = composeRelative(unit, offset, anchor);
      const parsed = parseRelative(token);
      expect(parsed).toEqual({ unit, offset, anchor });
    }
  });

  it('parseRelative falls back to defaults on garbage', () => {
    expect(parseRelative('nonsense')).toEqual({ unit: 'D', offset: 0, anchor: '' });
    expect(parseRelative('')).toEqual({ unit: 'D', offset: 0, anchor: '' });
    // bare unit → offset 0
    expect(parseRelative('M')).toEqual({ unit: 'M', offset: 0, anchor: '' });
  });
});
