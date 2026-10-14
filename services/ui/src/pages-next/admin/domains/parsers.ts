/** Shared parsers for the domain governance editors (config-sot P1). */

/** Parse a comma/newline-separated text input into a trimmed, non-empty list. */
export function parseList(raw: string): string[] {
  return raw.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean);
}

/** Parse a `key=value` per-line block into an object. Values are JSON-parsed when
 *  possible (so `true`/`42` round-trip as bool/number), else kept as string. */
export function parseExtra(raw: string): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const line of raw.split('\n')) {
    const idx = line.indexOf('=');
    if (idx < 0) continue;
    const key = line.slice(0, idx).trim();
    if (!key) continue;
    const valRaw = line.slice(idx + 1).trim();
    try { out[key] = JSON.parse(valRaw); } catch { out[key] = valRaw; }
  }
  return out;
}

/** Render an `extra` object back to a `key=value` per-line block for editing. */
export function stringifyExtra(extra: Record<string, unknown>): string {
  return Object.entries(extra)
    .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join('\n');
}
