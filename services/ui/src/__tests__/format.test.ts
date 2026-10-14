/**
 * Unit coverage for the date/duration formatters (src/lib/format.ts).
 *
 * formatTime / formatAbsolute use Intl.DateTimeFormat('vi-VN', …) — locale data
 * is available in the Node test runtime, but exact glyphs vary, so we assert on
 * structural properties (non-empty, contains the day-of-month, falsy → sentinel,
 * invalid-date → catch branch) rather than exact strings. formatDuration is a
 * pure integer-math function and is asserted exactly. formatRelative is exercised
 * with a fake IntlShape that records which message id / values it was called with,
 * so every threshold branch is covered.
 */
import { describe, it, expect } from 'vitest';
import type { IntlShape } from 'react-intl';
import { formatTime, formatDuration, formatRelative, formatAbsolute } from '@/lib/format';

// A minimal IntlShape stand-in: formatMessage echoes back what it was asked for.
function fakeIntl(): { intl: IntlShape; calls: Array<{ id: string; values?: Record<string, unknown> }> } {
  const calls: Array<{ id: string; values?: Record<string, unknown> }> = [];
  const intl = {
    formatMessage: (desc: { id: string }, values?: Record<string, unknown>) => {
      calls.push({ id: desc.id, values });
      return values && 'n' in values ? `${desc.id}:${values.n}` : desc.id;
    },
  } as unknown as IntlShape;
  return { intl, calls };
}

describe('formatTime', () => {
  it('returns the em-dash sentinel for falsy input', () => {
    expect(formatTime(undefined)).toBe('—');
    expect(formatTime(null)).toBe('—');
    expect(formatTime('')).toBe('—');
  });

  it('formats a valid ISO timestamp to a non-empty localized string', () => {
    const out = formatTime('2026-06-22T09:30:00Z');
    expect(out).not.toBe('—');
    expect(out.length).toBeGreaterThan(0);
  });

  it('honours custom Intl options', () => {
    const out = formatTime('2026-06-22T09:30:00Z', { year: 'numeric' });
    expect(out).toMatch(/2026/);
  });

  it('falls back to the raw input string in the catch branch (bad options)', () => {
    // An invalid option value makes Intl.DateTimeFormat throw → catch returns iso.
    // @ts-expect-error — intentionally invalid option to trip the try/catch
    const out = formatTime('2026-06-22T09:30:00Z', { hour: 'not-a-valid-value' });
    expect(out).toBe('2026-06-22T09:30:00Z');
  });
});

describe('formatDuration', () => {
  it('returns the sentinel for falsy or sub-second durations', () => {
    expect(formatDuration(undefined)).toBe('—');
    expect(formatDuration(null)).toBe('—');
    expect(formatDuration(0)).toBe('—');
    expect(formatDuration(999)).toBe('—');
  });

  it('formats seconds-only durations', () => {
    expect(formatDuration(1000)).toBe('1s');
    expect(formatDuration(45_000)).toBe('45s');
    expect(formatDuration(59_999)).toBe('59s');
  });

  it('formats minutes with and without a remainder', () => {
    expect(formatDuration(60_000)).toBe('1m');
    expect(formatDuration(135_000)).toBe('2m 15s');
    expect(formatDuration(3_540_000)).toBe('59m');
  });

  it('formats hours with and without a minute remainder', () => {
    expect(formatDuration(3_600_000)).toBe('1h');
    expect(formatDuration(3_600_000 + 30 * 60_000)).toBe('1h 30m');
    expect(formatDuration(2 * 3_600_000)).toBe('2h');
  });
});

describe('formatRelative', () => {
  it('returns empty string for falsy / invalid input', () => {
    const { intl } = fakeIntl();
    expect(formatRelative(undefined, intl)).toBe('');
    expect(formatRelative(null, intl)).toBe('');
    expect(formatRelative('not-a-date', intl)).toBe('');
  });

  it('uses justNow for < 10s ago', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 3_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.justNow');
  });

  it('uses secondsAgo for < 60s ago and passes the count', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 30_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.secondsAgo');
    expect(calls.at(-1)?.values?.n).toBeGreaterThanOrEqual(29);
  });

  it('uses minutesAgo for < 60m ago', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 5 * 60_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.minutesAgo');
  });

  it('uses hoursAgo for < 24h ago', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 3 * 3_600_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.hoursAgo');
  });

  it('uses "yesterday" for exactly one day ago', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 25 * 3_600_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.yesterday');
  });

  it('uses daysAgo for more than one day', () => {
    const { intl, calls } = fakeIntl();
    formatRelative(new Date(Date.now() - 5 * 24 * 3_600_000).toISOString(), intl);
    expect(calls.at(-1)?.id).toBe('common.relative.daysAgo');
    expect(calls.at(-1)?.values?.n).toBe(5);
  });
});

describe('formatAbsolute', () => {
  it('returns empty string for falsy input', () => {
    expect(formatAbsolute(undefined)).toBe('');
    expect(formatAbsolute(null)).toBe('');
    expect(formatAbsolute('')).toBe('');
  });

  it('formats a valid ISO timestamp to a non-empty string containing the year', () => {
    const out = formatAbsolute('2026-06-22T09:30:00Z');
    expect(out).toMatch(/2026/);
  });
});
