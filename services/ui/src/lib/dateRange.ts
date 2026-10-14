/**
 * Generic date-range validation for run / test-run forms (FE mirror of
 * services/runtime/date_range_validation.py).
 *
 * Why: a recording-fetch agent injects the run's from/to dates into a portal date
 * picker via a programmatic fill that bypasses the widget's own "to >= from" guard.
 * An inverted range (from > to) never commits, so the replay hangs at export until
 * timeout and fails opaquely ("downloaded no file"). This is the early, actionable
 * UX gate; the backend enforces the same rule authoritatively (422 INVALID_DATE_RANGE).
 *
 * Generic (detects from/to pairs by field NAME — no per-use-case hardcode) and
 * fail-open (only a STRICT from > to is a violation; from == to is a valid single-day
 * range; unparseable/absent sides are skipped so a legitimate run is never blocked).
 */

const FROM_MARKERS = new Set(['from', 'start', 'begin', 'tu', 'dau']);
const TO_MARKERS = new Set(['to', 'end', 'den', 'cuoi']);

/** Parse a date string across the platform's known formats → epoch ms, or null when
 *  the value is empty / not a string / unrecognized (treated as "cannot compare"). */
export function parseDateValue(value: unknown): number | null {
  if (typeof value !== 'string') return null;
  const v = value.trim();
  if (!v) return null;
  // ISO yyyy-mm-dd (also yyyy/mm/dd).
  let m = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(v);
  if (m) return toMs(+m[1], +m[2], +m[3]);
  // dd/mm/yyyy (also dd-mm-yyyy).
  m = /^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$/.exec(v);
  if (m) return toMs(+m[3], +m[2], +m[1]);
  return null;
}

function toMs(year: number, month: number, day: number): number | null {
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  const d = new Date(Date.UTC(year, month - 1, day));
  // Reject overflow (e.g. 31/02 rolling into March) so a bad date fails open, not silently.
  if (d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day) {
    return null;
  }
  return d.getTime();
}

/** Split a field name into lowercase tokens across separators AND camelCase. */
function tokenize(key: string): string[] {
  return key
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .split(/[^A-Za-z0-9]+/)
    .filter(Boolean)
    .map((t) => t.toLowerCase());
}

/** Classify a field name as a range endpoint → {role, base} or null (not a clear endpoint). */
function classify(key: string): { role: 'from' | 'to'; base: string } | null {
  const tokens = tokenize(key);
  const fromHits = tokens.filter((t) => FROM_MARKERS.has(t));
  const toHits = tokens.filter((t) => TO_MARKERS.has(t));
  if (fromHits.length + toHits.length !== 1) return null; // ambiguous / none
  const role = fromHits.length ? 'from' : 'to';
  const marker = (fromHits.length ? fromHits : toHits)[0];
  const base = tokens.filter((t) => t !== marker).join('');
  return { role, base };
}

export interface DateRangeViolation {
  fromKey: string;
  toKey: string;
}

/**
 * Detect inverted date ranges (from > to) among form values, grouping (from, to) pairs
 * that share the same base token. Returns one record per violating pair (empty when valid
 * or when no recognizable range is present).
 */
export function findDateRangeViolations(values: Record<string, unknown>): DateRangeViolation[] {
  if (!values || typeof values !== 'object') return [];
  const buckets = new Map<string, { from: Array<[string, number]>; to: Array<[string, number]> }>();
  for (const [key, raw] of Object.entries(values)) {
    const cls = classify(key);
    if (!cls) continue;
    const ms = parseDateValue(raw);
    if (ms === null) continue; // fail-open on an unparseable/empty side
    const bucket = buckets.get(cls.base) ?? { from: [], to: [] };
    bucket[cls.role].push([key, ms]);
    buckets.set(cls.base, bucket);
  }
  const out: DateRangeViolation[] = [];
  for (const { from, to } of buckets.values()) {
    for (const [fromKey, fromMs] of from) {
      for (const [toKey, toMs] of to) {
        if (fromMs > toMs) out.push({ fromKey, toKey }); // strict — from == to allowed
      }
    }
  }
  return out;
}
