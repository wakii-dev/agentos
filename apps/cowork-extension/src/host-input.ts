/** Pure readers for host-frame members: nothing guessed, nothing coerced. */

/**
 * `start_url` as given (http/https only — the host validated it, this is the
 * second check), `undefined` when absent or empty, `null` when unusable.
 */
export function readStartUrl(raw: unknown): string | undefined | null {
  if (raw === undefined || raw === null || raw === "") {
    return undefined;
  }
  if (typeof raw !== "string") {
    return null;
  }
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? raw : null;
  } catch {
    return null;
  }
}

/** `dynamic_params` as a string map; anything else is ignored, not guessed. */
export function readParams(raw: unknown): Record<string, string> {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === "string") {
      out[key] = value;
    }
  }
  return out;
}

/**
 * `stop_before_seq` (spec mcp-enablement R-13): `undefined` when absent, the
 * number when it is a non-negative integer, `null` for anything else —
 * `null` included. Fail closed: a present-but-unreadable stop must never be
 * read as "no stop", or the commit step would run without the person's say.
 */
export function readStopBeforeSeq(raw: unknown): number | undefined | null {
  if (raw === undefined) {
    return undefined;
  }
  return typeof raw === "number" && Number.isInteger(raw) && raw >= 0 ? raw : null;
}
