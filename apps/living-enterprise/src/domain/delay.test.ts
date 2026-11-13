// @vitest-environment node
/** Cost of waiting (spec R-21, §Design "src/domain/delay.ts"): one table of cases per formula. */
import { describe, expect, it } from "vitest";
import { costOfDelayUsd, delayRateOf, groupDelayUsd, MS_PER_HOUR, waitHours } from "./delay";
import type { AssumptionSet } from "./types";

const NOW = Date.UTC(2026, 10, 9, 6, 0);
const SET: AssumptionSet = {
  version: 3, savedAt: "2026-11-08", enteredByRole: "Giám đốc tài chính",
  slaTarget: {}, delayRatePerHourUsd: { finance: 42.5, hr: 0 }, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null,
};

describe("waitHours = (now − waitingSince) / 3 600 000", () => {
  it.each([
    ["90 min", NOW - 1.5 * MS_PER_HOUR, 1.5],
    ["just started", NOW, 0],
    ["start after now (clock skew) ⇒ 0", NOW + MS_PER_HOUR, 0],
    ["unknown start ⇒ null", null, null],
    ["not finite ⇒ null", Number.NaN, null],
  ] as const)("%s", (_, since, want) => {
    expect(waitHours(since, NOW)).toBe(want);
  });
});

describe("costOfDelayUsd = rate == null ? null : waitHours × rate", () => {
  it.each([
    ["2 h at $42.50/h", 2, 42.5, 85],
    ["0 h", 0, 42.5, 0],
    ["rate 0", 3, 0, 0],
    ["no rate ⇒ N/A", 2, null, null],
    ["unknown hours ⇒ N/A", null, 42.5, null],
    ["negative rate ⇒ N/A", 2, -1, null],
    ["negative hours ⇒ N/A", -1, 10, null],
    ["infinite rate ⇒ N/A", 2, Infinity, null],
  ] as const)("%s", (_, h, rate, want) => {
    expect(costOfDelayUsd(h, rate)).toBe(want);
  });
});

describe("groupDelayUsd = Σ costOfDelayUsd; an N/A item ⇒ '≥ x' with the N/A count", () => {
  it("all known", () => {
    expect(groupDelayUsd([1, 2.5], 10)).toEqual({ usd: 35, naCount: 0, count: 2, atLeast: false });
  });
  it("one unknown start ⇒ at least the known sum", () => {
    expect(groupDelayUsd([1, null, 3], 10)).toEqual({ usd: 40, naCount: 1, count: 3, atLeast: true });
  });
  it("no rate ⇒ every item N/A ⇒ null", () => {
    expect(groupDelayUsd([1, 2], null)).toEqual({ usd: null, naCount: 2, count: 2, atLeast: false });
  });
  it("nobody waits ⇒ a true 0", () => {
    expect(groupDelayUsd([], 10)).toEqual({ usd: 0, naCount: 0, count: 0, atLeast: false });
    expect(groupDelayUsd([], null)).toEqual({ usd: 0, naCount: 0, count: 0, atLeast: false });
  });
});

describe("delayRateOf: Demo scripted, Live only from the assumption table (R-32)", () => {
  it("Demo: the scripted rate, simulated, and never the table", () => {
    expect(delayRateOf({ mode: "demo", assumptions: SET }, "finance", 12)).toEqual({ ratePerHourUsd: 12, provenance: "simulated" });
    expect(delayRateOf({ mode: "demo", assumptions: null }, "finance", null)).toEqual({ ratePerHourUsd: null, provenance: "simulated" });
    expect(delayRateOf({ mode: "demo", assumptions: null }, "finance", -3).ratePerHourUsd).toBeNull();
  });
  it("Live with a cell: the table's rate, assumed (a 0 cell is a number)", () => {
    expect(delayRateOf({ mode: "live", assumptions: SET }, "finance", 99)).toEqual({ ratePerHourUsd: 42.5, provenance: "assumed" });
    expect(delayRateOf({ mode: "live", assumptions: SET }, "hr", null)).toEqual({ ratePerHourUsd: 0, provenance: "assumed" });
  });
  it("Live with an empty cell or no table: null (N/A), never the scripted rate", () => {
    expect(delayRateOf({ mode: "live", assumptions: SET }, "legal", 99)).toEqual({ ratePerHourUsd: null, provenance: "measured" });
    expect(delayRateOf({ mode: "live", assumptions: null }, "finance", 99).ratePerHourUsd).toBeNull();
    expect(costOfDelayUsd(2, delayRateOf({ mode: "live", assumptions: null }, "finance", 99).ratePerHourUsd)).toBeNull();
  });
});
