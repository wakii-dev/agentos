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
