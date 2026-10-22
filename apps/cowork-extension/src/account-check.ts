/**
 * The account check (spec teach-recorded-workflow-e2e R-8, D-5 `check`, D-7).
 *
 * A person signs in by hand — one account per row of a param set — so the
 * replay must prove it is in the RIGHT account before it downloads anything:
 * at the recorded step `step_seq` it reads the element that step names (the
 * account / tax-id badge the person pointed at while teaching) and compares it
 * with the row's value (`expected`, else `dynamic_params[key]`). A mismatch
 * stops the replay with `account_mismatch` before that step or any later one
 * runs — so no file of the wrong account is ever downloaded.
 *
 * Deterministic, never fuzzy: `equals` (or `contains`, the contract's other
 * `op` — the badge holds more than the value) after trimming, whitespace
 * collapse (the page's line breaks are layout, not data) and Unicode NFC — case
 * counts.
 * Neither value is logged or reported — only the `key` and `step_seq`, which are
 * the recording's own names.
 */
import type { CdpSession } from "./cdp";
import type { AccountCheck } from "./host-input";
import { readElementText } from "./locate";
import { type Step, stepTimeoutMs } from "./steps";

export type { AccountCheck } from "./host-input";

/** The outcome that ends a replay in the wrong account. */
export type AccountMismatch = { status: "account_mismatch"; step_seq: number; key: string };

/** What a failed check ends with (a check that could not be performed). */
export type CheckFailed = { status: "failed"; reason: string };

/** Comparison form: one space, trimmed, NFC. */
export function normalizeAccount(raw: string): string {
  return raw.normalize("NFC").replace(/\s+/g, " ").trim();
}

/** `true` when the page value equals the expected one under [`normalizeAccount`]. */
export function accountEquals(onPage: string, expected: string): boolean {
  return accountMatches(onPage, expected, "equals");
}

/** `op` under [`normalizeAccount`]: `equals` = the same text, `contains` = a part of it. */
export function accountMatches(onPage: string, expected: string, op: AccountCheck["op"]): boolean {
  const want = normalizeAccount(expected);
  const seen = normalizeAccount(onPage);
  return want.length > 0 && (op === "contains" ? seen.includes(want) : seen === want);
}

/**
 * Runs every check bound to `step`. `null` = all passed (or none bound) and the
 * step may run; otherwise the outcome that ends the replay.
 *
 * A bound check that cannot be performed — no selector on the step, no value
 * for the key, an element that is not there — is a failed step, never a pass:
 * "could not tell" must not download.
 */
export async function runAccountChecks(
  session: CdpSession,
  step: Step,
  checks: readonly AccountCheck[],
  params: Readonly<Record<string, string>>,
): Promise<AccountMismatch | CheckFailed | null> {
  for (const check of checks) {
    if (check.step_seq !== step.seq) {
      continue;
    }
    const expected = check.expected ?? params[check.key];
    if (typeof expected !== "string" || expected.trim() === "") {
      return { status: "failed", reason: `account_check_param_missing:${check.key}` };
    }
    const selectors = step.selectors ?? [];
    if (selectors.length === 0) {
      return { status: "failed", reason: `step_${step.seq}_no_selector` };
    }
    const onPage = await readElementText(session, selectors, stepTimeoutMs(step));
    if (onPage === null) {
      return { status: "failed", reason: `step_${step.seq}_element_not_found` };
    }
    if (!accountMatches(onPage, expected, check.op)) {
      return { status: "account_mismatch", step_seq: step.seq, key: check.key };
    }
  }
  return null;
}

/**
 * Checks bound to a seq the recording does not have can never run — which
 * would silently skip the account check. Refused up front with the first such
 * seq, before anything is clicked.
 */
export function unboundCheck(steps: readonly Step[], checks: readonly AccountCheck[]): number | null {
  const seqs = new Set(steps.map((step) => step.seq));
  const missing = checks.find((check) => !seqs.has(check.step_seq));
  return missing ? missing.step_seq : null;
}
