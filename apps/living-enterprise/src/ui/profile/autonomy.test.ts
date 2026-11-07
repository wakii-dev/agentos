import { describe, expect, it } from "vitest";
import { autonomyOf } from "./autonomy";

describe("autonomyOf", () => {
  it("requires a human from L3 up, as the platform does", () => {
    expect([0, 1, 2, 3, 4, 5].map((l) => autonomyOf(l).requiresApproval)).toEqual([false, false, false, true, true, true]);
  });
  it("gives every level its own code and plain-language label, in both languages", () => {
    const all = [0, 1, 2, 3, 4, 5].map(autonomyOf);
    expect(all.map((a) => a.code)).toEqual(["L0", "L1", "L2", "L3", "L4", "L5"]);
    expect(new Set(all.map((a) => a.label.vi)).size).toBe(6);
    expect(new Set(all.map((a) => a.label.en)).size).toBe(6);
  });
  it("fails safe on a level it cannot read", () => {
    for (const bad of [-1, 6, 2.5, Number.NaN, null as unknown as number, undefined as unknown as number]) {
      const a = autonomyOf(bad);
      expect(a.code).toBe("L?");
      expect(a.requiresApproval).toBe(true);
    }
  });
});
