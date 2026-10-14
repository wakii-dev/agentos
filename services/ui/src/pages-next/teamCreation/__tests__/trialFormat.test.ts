/**
 * Trial display formatters (MR !394 Package 3A.3).
 *
 * `trialStatusLabel` / `formatTrialDuration` moved out of TeamCreation.tsx into
 * trialFormat.ts. Only the seconds path and the known-status path were reachable from
 * the table tests, so these pin the branches nothing else exercises: the sub-second
 * millisecond path, the invalid-duration fallback and the unknown-verdict passthrough
 * that keeps the table forward-compatible with a new backend status.
 */
import { describe, it, expect } from 'vitest';
import { createIntl } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { trialStatusLabel, formatTrialDuration } from '../trialFormat';

const intl = createIntl({ locale: 'en', messages: enMessages as Record<string, string> });

describe('trialStatusLabel', () => {
  it('localizes every known verdict instead of showing the raw token', () => {
    expect(trialStatusLabel('pass', intl)).toBe('Passed');
    expect(trialStatusLabel('fail', intl)).toBe('Failed');
    expect(trialStatusLabel('warning', intl)).toBe('Needs a look');
    expect(trialStatusLabel('error', intl)).toBe('Error');
    expect(trialStatusLabel('simulated', intl)).toBe('Simulated');
    expect(trialStatusLabel('running', intl)).toBe('Running');
    // spec trial-sample-grounding R-4 — without this the table showed the raw English token
    // through the unknown-verdict passthrough below.
    expect(trialStatusLabel('skipped', intl)).toBe('Skipped');
  });

  it('passes an unknown verdict straight through (forward-compatible, never throws)', () => {
    expect(trialStatusLabel('quarantined', intl)).toBe('quarantined');
    expect(trialStatusLabel('', intl)).toBe('');
  });
});

describe('formatTrialDuration', () => {
  it('keeps a sub-second run in milliseconds so a fast step never reads as 0s', () => {
    expect(formatTrialDuration(0, intl)).toBe('0 ms');
    expect(formatTrialDuration(1, intl)).toBe('1 ms');
    expect(formatTrialDuration(999, intl)).toBe('999 ms');
    // Rounded, not truncated.
    expect(formatTrialDuration(12.6, intl)).toBe('13 ms');
  });

  it('switches to seconds at 1000 ms with at most one decimal', () => {
    expect(formatTrialDuration(1000, intl)).toBe('1s');
    expect(formatTrialDuration(8421, intl)).toBe('8.4s');
    expect(formatTrialDuration(60000, intl)).toBe('60s');
  });

  it('renders an em dash for a missing or nonsensical duration', () => {
    expect(formatTrialDuration(Number.NaN, intl)).toBe('—');
    expect(formatTrialDuration(Number.POSITIVE_INFINITY, intl)).toBe('—');
    expect(formatTrialDuration(-1, intl)).toBe('—');
  });
});
