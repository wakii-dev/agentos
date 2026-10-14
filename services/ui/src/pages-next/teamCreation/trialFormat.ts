// ── Trial display formatters (Package 3A.3) ──────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx. Pure, React-free display helpers shared
// by the extracted trial tables: a raw verdict token → a localized label, and a
// duration in ms → a human string. No state, no I/O.
import type { IntlShape } from 'react-intl';

// F-08: a trial verdict ("pass"/"fail"/…) → a friendly localized label so the
// table never shows a raw English status token to a non-technical user. Unknown
// statuses fall back to the raw value (forward-compatible with new verdicts).
export function trialStatusLabel(status: string, intl: IntlShape): string {
  // 'skipped' (spec trial-sample-grounding R-4): the agent was never run because a step it
  // depends on produced nothing. Without it here the table showed the raw English token.
  const KNOWN = new Set(['pass', 'fail', 'warning', 'error', 'simulated', 'running', 'skipped']);
  if (KNOWN.has(status)) {
    return intl.formatMessage({ id: `team_creation.trial.status_value.${status}` });
  }
  return status;
}

// F-08: "8421ms" → "8,4 giây" / "8.4s". Sub-second durations stay in ms so a fast
// step doesn't round to "0 giây".
export function formatTrialDuration(ms: number, intl: IntlShape): string {
  if (!Number.isFinite(ms) || ms < 0) return '—';
  if (ms < 1000) {
    return intl.formatMessage({ id: 'team_creation.trial.duration_ms' }, { ms: Math.round(ms) });
  }
  const seconds = ms / 1000;
  return intl.formatMessage(
    { id: 'team_creation.trial.duration_s' },
    { seconds: intl.formatNumber(seconds, { maximumFractionDigits: 1 }) },
  );
}
