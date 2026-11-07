import { describe, expect, it } from "vitest";
import { columnsFor } from "./useColumns";

describe("columnsFor", () => {
  it("fits as many whole columns of at least the minimum as the width allows, and stretches them to fill", () => {
    // 1072 px: four columns of 262 (3 gaps of 8) — not four of 224 with a cut fifth.
    expect(columnsFor(1072, 224, 8)).toEqual({ count: 4, width: 262 });
    expect(4 * 262 + 3 * 8).toBeLessThanOrEqual(1072);
    expect(columnsFor(920, 224, 8)).toEqual({ count: 4, width: 224 });
    expect(columnsFor(900, 224, 8)).toEqual({ count: 3, width: 294 });
  });
  it("never goes below one column, and never below the minimum width", () => {
    expect(columnsFor(100, 224, 8)).toEqual({ count: 1, width: 100 });
    expect(columnsFor(0, 224, 8)).toEqual({ count: 1, width: 224 });
    for (const w of [300, 450, 700, 1200, 1900]) expect(columnsFor(w, 224, 8).width).toBeGreaterThanOrEqual(224);
  });
});
