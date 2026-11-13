// @vitest-environment node
import { describe, expect, it } from "vitest";
import { IRREGULAR_PATTERN, beatPeriodS } from "@/engine/pulse";
import { PX_PER_S, REST_PX_PER_S, ecgOf } from "./ecg";

const base = { status: "healthy", bpm: 60, amplitude: 1, rhythm: "regular" } as const;
const ys = (d: string) => [...d.matchAll(/[ML]\s*([-\d.]+) ([-\d.]+)/g)].map((m) => Number(m[2]));
const xs = (d: string) => [...d.matchAll(/[ML]\s*([-\d.]+) ([-\d.]+)/g)].map((m) => Number(m[1]));

describe("ecgOf: the heartbeat line (spec R-23)", () => {
  it("is pure: the same pulse and size give the same line", () => {
    expect(ecgOf(base, 200, 28)).toEqual(ecgOf(base, 200, 28));
  });
  it("moves at the pace of the work: one beat takes one period to pass", () => {
    for (const bpm of [48, 60, 90, 132]) {
      const e = ecgOf({ ...base, bpm }, 200, 28);
      const period = beatPeriodS(bpm);
      // the cycle holds a whole number of beats, and scrolls at PX_PER_S
      expect(e.cycleS / period).toBeCloseTo(Math.round(e.cycleS / period), 1);
      expect(e.cycleWidth / e.cycleS).toBeCloseTo(PX_PER_S, 0);
      expect(e.cycleWidth).toBeGreaterThanOrEqual(200 - 1e-6);
    }
  });
  it("a faster rhythm packs more beats into the same width", () => {
    const peaks = (bpm: number) => { const y = ys(ecgOf({ ...base, bpm }, 200, 28).d); const top = Math.min(...y); return y.filter((v) => v === top).length; };
    expect(peaks(132)).toBeGreaterThan(peaks(48));
  });
  it("two cycles long, every point inside the box vertically, x never going back", () => {
    for (const p of [base, { ...base, rhythm: "irregular" }, { ...base, bpm: 0, status: "resting" }] as const) {
      const e = ecgOf(p, 200, 28);
      const x = xs(e.d);
      for (let i = 1; i < x.length; i++) expect(x[i]).toBeGreaterThanOrEqual(x[i - 1]);
      expect(x[x.length - 1]).toBeCloseTo(2 * e.cycleWidth, 0);
      for (const y of ys(e.d)) { expect(y).toBeGreaterThanOrEqual(0); expect(y).toBeLessThanOrEqual(28); }
    }
  });
  it("the spike is taller with a fuller office (amplitude)", () => {
    const top = (amplitude: number) => Math.min(...ys(ecgOf({ ...base, amplitude }, 200, 28).d));
    expect(top(1)).toBeLessThan(top(0.3));
  });
  it("an abnormal line uses the same five-beat pattern as the light, so the beats are unevenly spaced", () => {
    const e = ecgOf({ ...base, status: "abnormal", rhythm: "irregular" }, 200, 28);
    expect(e.cycleS).toBeCloseTo(IRREGULAR_PATTERN.reduce((a, k) => a + k, 0) * beatPeriodS(60), 1);
    const regular = ecgOf(base, 200, 28);
    expect(e.d).not.toEqual(regular.d);
  });
  it("resting is a nearly flat line with one small beat, moving slowly", () => {
    const e = ecgOf({ status: "resting", bpm: 0, amplitude: 0.3, rhythm: "regular" }, 200, 28);
    expect(e.cycleWidth / e.cycleS).toBeCloseTo(REST_PX_PER_S, 0);
    const active = Math.min(...ys(ecgOf(base, 200, 28).d));
    expect(Math.min(...ys(e.d))).toBeGreaterThan(active);
  });
  it("unknown is flat, still and marked flat: nothing is drawn that was not measured", () => {
    const e = ecgOf({ status: "unknown", bpm: 0, amplitude: 0.3, rhythm: "regular" }, 200, 28);
    expect(e).toMatchObject({ flat: true, cycleS: 0 });
    expect(new Set(ys(e.d)).size).toBe(1);
  });
});
