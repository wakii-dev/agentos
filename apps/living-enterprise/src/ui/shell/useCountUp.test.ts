import { describe, expect, it } from "vitest";
import { countUpAt } from "./useCountUp";

describe("countUpAt", () => {
  it("starts at zero and lands exactly on the target", () => {
    expect(countUpAt(2400, 0, 1400)).toBe(0);
    expect(countUpAt(2400, 1400, 1400)).toBe(2400);
    expect(countUpAt(2400, 9999, 1400)).toBe(2400);
  });
  it("only ever rises and never overshoots", () => {
    let last = -1;
    for (let t = 0; t <= 1400; t += 50) {
      const v = countUpAt(2400, t, 1400);
      expect(v).toBeGreaterThanOrEqual(last);
      expect(v).toBeLessThanOrEqual(2400);
      last = v;
    }
  });
  it("moves fast first and lands softly", () => {
    expect(countUpAt(100, 700, 1400)).toBeGreaterThan(80);
  });
  it("does not divide by a zero duration", () => {
    expect(countUpAt(2400, 0, 0)).toBe(2400);
  });
});
