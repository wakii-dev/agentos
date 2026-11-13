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

/**
 * One account check (spec teach-recorded-workflow-e2e R-8, D-5 `check`): read
 * the element of step `step_seq` and compare it with `expected` — the row's
 * value the server resolved — or, without one, `dynamic_params[key]`.
 */
export type AccountCheck = { step_seq: number; key: string; op: AccountCheckOp; expected?: string };

/** `RecordingParamCheck.op` (contract): the whole badge, or a part of it. */
export type AccountCheckOp = "equals" | "contains";

/**
 * `checks`: `[]` when absent, the list when every entry is well-formed, `null`
 * otherwise. Fail closed: a check that cannot be read must not be read as "no
 * check", or a run in the wrong account would download that account's data.
 */
export function readChecks(raw: unknown): AccountCheck[] | null {
  if (raw === undefined) {
    return [];
  }
  if (!Array.isArray(raw) || raw.length > 20) {
    return null;
  }
  const checks: AccountCheck[] = [];
  for (const item of raw) {
    if (typeof item !== "object" || item === null || Array.isArray(item)) {
      return null;
    }
    const { step_seq: seq, key, op, expected } = item as Record<string, unknown>;
    if (typeof seq !== "number" || !Number.isInteger(seq) || seq < 0) {
      return null;
    }
    if (typeof key !== "string" || !/^[A-Za-z0-9_.-]{1,64}$/.test(key)
      || (op !== "equals" && op !== "contains")) {
      return null;
    }
    if (expected !== undefined && typeof expected !== "string") {
      return null;
    }
    checks.push(expected === undefined ? { step_seq: seq, key, op } : { step_seq: seq, key, op, expected });
  }
  return checks;
}

/**
 * The one `tab` value a `replay.start` may carry (spec cowork-sheet-row-enrich
 * R-6): run in a window the extension opens for the job. Pinned against the
 * host's `jobs::pace::DEDICATED_TAB` by `src-tauri/tests/native_bridge.rs`.
 */
export const DEDICATED_TAB = "dedicated";

/**
 * `tab`: `undefined` when absent (the person's active tab, as before),
 * `"dedicated"` for its own window, `null` for anything else — refused rather
 * than run in the person's tab, which is exactly what the host asked to avoid.
 */
export function readTab(raw: unknown): typeof DEDICATED_TAB | undefined | null {
  if (raw === undefined) {
    return undefined;
  }
  return raw === DEDICATED_TAB ? DEDICATED_TAB : null;
}

/**
 * The one `capture` value a `replay.start` may carry (H12 §1): the host reads
 * the page from `replay.chunk` frames.
 */
export const NATIVE_CAPTURE = "native";

/**
 * `capture` (spec cowork-sheet-row-enrich R-18/R-19, H12 §1): `undefined` when
 * absent (an older host: `capture_page` keeps the download path), `"native"`
 * when the host reads the page from `replay.chunk` frames, `null` for anything
 * else — refused like every other unreadable member, never guessed.
 */
export function readCapture(raw: unknown): typeof NATIVE_CAPTURE | undefined | null {
  if (raw === undefined) {
    return undefined;
  }
  return raw === NATIVE_CAPTURE ? NATIVE_CAPTURE : null;
}

/**
 * `test_mode` (R-6): `false` when absent, the boolean when one, `null` for
 * anything else — a test run that cannot be told apart from a real one is
 * refused, never run as the real one (which may submit).
 */
export function readTestMode(raw: unknown): boolean | null {
  if (raw === undefined) {
    return false;
  }
  return typeof raw === "boolean" ? raw : null;
}
