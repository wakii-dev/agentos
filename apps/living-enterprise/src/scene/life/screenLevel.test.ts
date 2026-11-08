// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { WorkerState } from "@/domain/types";
import { BRIGHT_FROM, SCREEN_LEVEL, screenGain, screenLevel } from "./screenLevel";

const ALL: WorkerState[] = ["IDLE", "WORKING", "COLLABORATING", "WAITING_APPROVAL", "COMPLETED", "FAILED", "OFFLINE"];

describe("screenLevel: bright while working, dark when idle (spec R-22)", () => {
  it.each(["WORKING", "COLLABORATING", "WAITING_APPROVAL"] as const)("%s is bright", (s) => expect(screenLevel(s)).toBeGreaterThanOrEqual(BRIGHT_FROM));
  it.each(["IDLE", "OFFLINE"] as const)("%s is dark", (s) => expect(screenLevel(s)).toBeLessThan(0.3));
  it("every state has a level in 0..1, and a working screen is brighter than an idle one which is brighter than an offline one", () => {
    for (const s of ALL) { expect(screenLevel(s)).toBeGreaterThanOrEqual(0); expect(screenLevel(s)).toBeLessThanOrEqual(1); }
    expect(Object.keys(SCREEN_LEVEL).sort()).toEqual([...ALL].sort());
    expect(screenLevel("WORKING")).toBeGreaterThan(screenLevel("IDLE"));
    expect(screenLevel("IDLE")).toBeGreaterThan(screenLevel("OFFLINE"));
  });
  it("is pure: the same state, the same level", () => {
    for (const s of ALL) expect(screenLevel(s)).toBe(screenLevel(s));
  });
});

describe("screenGain", () => {
  it("leaves a bright screen exactly as it was and dims a dark one by about half", () => {
    expect(screenGain(1)).toBe(1);
    expect(screenGain(screenLevel("IDLE"))).toBeCloseTo(0.52, 9);
    expect(screenGain(0)).toBe(0.4);
  });
  it("clamps outside 0..1 and rises with the level", () => {
    expect(screenGain(-3)).toBe(0.4);
    expect(screenGain(7)).toBe(1);
    expect(screenGain(0.6)).toBeGreaterThan(screenGain(0.3));
  });
});
