import { describe, expect, it } from "vitest";
import { chipMaxWidth } from "./StepStrip";

describe("chipMaxWidth", () => {
  it("lets names run on one line when there are few steps", () => {
    // 31 characters at 11 px is about 175 px, plus padding and a check icon.
    expect(chipMaxWidth(6)).toBeGreaterThanOrEqual(180);
  });
  it("shares the row so that every step of a long mission fits at 1280", () => {
    for (const n of [7, 8, 9, 10]) {
      const total = 270 + (n - 1) * (chipMaxWidth(n) + 6);
      expect(total).toBeLessThanOrEqual(1232);
    }
  });
  it("never shrinks a chip below readable", () => {
    expect(chipMaxWidth(40)).toBe(100);
  });
  it("does not divide by zero for a one-step mission", () => {
    expect(chipMaxWidth(1)).toBe(1232);
  });
});
