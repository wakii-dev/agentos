/**
 * Cost of waiting (spec R-21, §Design "src/domain/delay.ts"). Pure; money is USD (R-29), never converted.
 *
 *   waitHours [h]            = (now − waitingSince) / 3 600 000          ; since unknown ⇒ null
 *   costOfDelayUsd [USD]     = rate == null ? null : waitHours × rate    ; rate [USD/h]
 *   groupDelayUsd [USD]      = Σ costOfDelayUsd ; an item that is N/A is left out, the total reads "≥ x"
 *                              with the number of N/A items; every item N/A ⇒ null
 *
 * The rate is the delay rate of the department's process: Demo from the script (demo/backlog.ts, with its
 * reason), Live only from the assumption table (R-32) and then "assumed"; otherwise null, shown as N/A.
 * A wait for an approver is a control step (human-in-the-loop), not an error: its cost is the price of the
 * control, shown so it can be weighed, never coloured as a failure (that is the UI's job).
 */
import { provenanceOf } from "./assumptions";
import type { DepartmentId, Provenance, WorkFeed } from "./types";

export const MS_PER_HOUR = 3_600_000;

const isNonNegative = (x: number | null): x is number => x !== null && Number.isFinite(x) && x >= 0;

/** Hours waited so far; null when the start is unknown. A start after `now` (clock skew) counts as 0. */
export function waitHours(waitingSince: number | null, now: number): number | null {
  if (waitingSince === null || !Number.isFinite(waitingSince) || !Number.isFinite(now)) return null;
  return Math.max(0, now - waitingSince) / MS_PER_HOUR;
}

/** USD lost to one wait: hours × USD/hour. Null (N/A) when either is unknown, negative or not finite. */
export function costOfDelayUsd(hours: number | null, ratePerHourUsd: number | null): number | null {
  if (!isNonNegative(hours) || !isNonNegative(ratePerHourUsd)) return null;
  return hours * ratePerHourUsd;
}

export interface GroupDelay {
  /** Sum over the items with a known cost; null when there are items and none has one. 0 for no items. */
  usd: number | null;
  /** Items whose cost is N/A (unknown start or no rate). */
  naCount: number;
  /** Items counted. */
  count: number;
  /** Some items are N/A, so the true total is at least `usd`: shown as "≥ x". */
  atLeast: boolean;
}

/** Cost of waiting of a department: one rate for its process, one entry per waiting item (null = start unknown). */
export function groupDelayUsd(hours: readonly (number | null)[], ratePerHourUsd: number | null): GroupDelay {
  let usd = 0;
  let known = 0;
  for (const h of hours) {
    const c = costOfDelayUsd(h, ratePerHourUsd);
    if (c === null) continue;
    usd += c;
    known++;
  }
  const naCount = hours.length - known;
  return { usd: hours.length > 0 && known === 0 ? null : usd, naCount, count: hours.length, atLeast: naCount > 0 && known > 0 };
}

export interface DelayRate {
  ratePerHourUsd: number | null;
  provenance: Provenance;
}

/**
 * The delay rate of a department. Demo: the scripted rate the caller passes (demo/backlog.ts), "simulated".
 * Live: the assumption table's cell, "assumed"; an empty cell or no table ⇒ null (N/A), the scripted rate
 * is never used in Live.
 */
export function delayRateOf(feed: Pick<WorkFeed, "mode" | "assumptions">, groupId: DepartmentId, scriptedRatePerHourUsd: number | null): DelayRate {
  if (feed.mode === "demo") {
    return { ratePerHourUsd: isNonNegative(scriptedRatePerHourUsd) ? scriptedRatePerHourUsd : null, provenance: provenanceOf("demo", false) };
  }
  const cell = feed.assumptions?.delayRatePerHourUsd[groupId];
  const rate = cell === undefined ? null : cell;
  return isNonNegative(rate)
    ? { ratePerHourUsd: rate, provenance: provenanceOf("live", true) }
    : { ratePerHourUsd: null, provenance: provenanceOf("live", false) };
}
