/**
 * Generic date-range validation guard (FE mirror of
 * services/runtime/date_range_validation.py) — src/lib/dateRange.ts.
 *
 * Pins the early UX gate that blocks a run/test-run when a date range is inverted
 * (from > to). A bad range injected into a portal picker via a programmatic fill
 * bypasses the widget's "to >= from" constraint, so the replay would hang at export
 * until timeout. The guard is generic (pairs by field name), strict (from == to is a
 * valid single-day range) and fail-open (skips anything it cannot parse/pair).
 */
import { describe, it, expect } from 'vitest';
import { parseDateValue, findDateRangeViolations } from '../lib/dateRange';

describe('parseDateValue', () => {
  it.each([
    ['2026-06-30', Date.UTC(2026, 5, 30)],
    ['30/06/2026', Date.UTC(2026, 5, 30)],
    ['30-06-2026', Date.UTC(2026, 5, 30)],
    ['2026/06/30', Date.UTC(2026, 5, 30)],
    ['  30/06/2026  ', Date.UTC(2026, 5, 30)],
  ])('parses %s across known formats', (value, expected) => {
    expect(parseDateValue(value)).toBe(expected);
  });

  it.each([
    '', '   ', 'not-a-date', '2026-13-01', '31/02/2026', undefined, null, 20260630, { x: 1 },
  ])('returns null for unrecognized value %s', (value) => {
    expect(parseDateValue(value)).toBeNull();
  });
});

describe('findDateRangeViolations', () => {
  it('flags from > to', () => {
    const v = findDateRangeViolations({ from_Date: '30/06/2026', to_Date: '01/06/2026' });
    expect(v).toHaveLength(1);
    expect(v[0]).toEqual({ fromKey: 'from_Date', toKey: 'to_Date' });
  });

  it('accepts from < to', () => {
    expect(findDateRangeViolations({ from_Date: '01/06/2026', to_Date: '30/06/2026' })).toEqual([]);
  });

  it('allows from == to (single-day range)', () => {
    expect(findDateRangeViolations({ date_from: '2026-06-01', date_to: '2026-06-01' })).toEqual([]);
  });

  it.each([
    ['from_Date', 'to_Date'],
    ['date_from', 'date_to'],
    ['tu_ngay', 'den_ngay'],
    ['startDate', 'endDate'],
  ])('detects the %s / %s pair across naming conventions', (fromKey, toKey) => {
    const v = findDateRangeViolations({ [fromKey]: '30/06/2026', [toKey]: '01/06/2026' });
    expect(v).toEqual([{ fromKey, toKey }]);
  });

  it('compares correctly across mixed formats on each side', () => {
    expect(findDateRangeViolations({ from_Date: '2026-06-30', to_Date: '01/06/2026' })).toHaveLength(1);
  });

  // ── fail-open guarantees ──────────────────────────────────────────────────
  it('skips an unparseable side (never blocks a legitimate run)', () => {
    expect(findDateRangeViolations({ from_Date: 'sometime', to_Date: '01/06/2026' })).toEqual([]);
  });

  it('skips a pair with a missing side', () => {
    expect(findDateRangeViolations({ from_Date: '30/06/2026' })).toEqual([]);
  });

  it('ignores a lone date field with no from/to marker', () => {
    expect(findDateRangeViolations({ birth_date: '01/01/2020' })).toEqual([]);
  });

  it('ignores an ambiguous field carrying both markers', () => {
    expect(findDateRangeViolations({ from_to_date: '30/06/2026', to_Date: '01/06/2026' })).toEqual([]);
  });

  it.each([
    {},
    { note: 'hello' },
  ])('returns empty when there is no recognizable range: %o', (inputs) => {
    expect(findDateRangeViolations(inputs)).toEqual([]);
  });
});
