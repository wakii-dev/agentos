import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { ARM_DOWN, ARM_UP, RUN_CYCLE_MS, runProgress, stationCycle, stepSpans } from "./station";

describe("the station's loop", () => {
  it("is a pure, continuous cycle: same phase, same pose; no jump anywhere, across the wrap included", () => {
    expect(stationCycle(3.375)).toEqual(stationCycle(0.375));
    let prev = stationCycle(-0.001);
    for (let u = 0; u <= 2; u += 0.002) {
      const p = stationCycle(u);
      expect(Math.abs(p.pitch - prev.pitch), `pitch at ${u.toFixed(3)}`).toBeLessThan(0.05);
      expect(Math.abs(p.yaw - prev.yaw), `yaw at ${u.toFixed(3)}`).toBeLessThan(0.05);
      prev = p;
    }
  });

  it("stamps once per cycle, down on the page, and sorts to both sides", () => {
    const poses = Array.from({ length: 500 }, (_, i) => stationCycle(i / 500));
    expect(Math.max(...poses.map((p) => p.pitch))).toBeCloseTo(ARM_DOWN, 2);
    expect(Math.min(...poses.map((p) => p.pitch))).toBeCloseTo(ARM_UP, 2);
    expect(Math.min(...poses.map((p) => p.yaw))).toBeLessThan(-0.3);
    expect(Math.max(...poses.map((p) => p.yaw))).toBeGreaterThan(0.3);
    const presses = poses.filter((p, i) => p.press > 0 && (i === 0 || poses[i - 1].press === 0)).length;
    expect(presses).toBe(1);
  });
});

describe("the station's progress", () => {
  const m = DEMO_MISSIONS[0];
  const spans = stepSpans(m);
  const [owner, list] = [...spans.entries()][0];
  const [a, b] = list[0];

  it("follows its own step: 0 at the start, half way at the middle, and the cycle outside any step", () => {
    expect(runProgress(spans, owner, a, true)).toBe(0);
    expect(runProgress(spans, owner, (a + b) / 2, true)).toBeCloseTo(0.5, 5);
    expect(runProgress(spans, "nobody", RUN_CYCLE_MS * 2.25, true)).toBeCloseTo(0.25, 5);
    expect(runProgress(spans, "nobody", 1000, false)).toBeNull();
  });
});
