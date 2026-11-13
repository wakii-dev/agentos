import { describe, expect, it } from "vitest";
import { COLUMN_XY, PLANT_SPOTS } from "./floorplan";
import { headHidden, TALL_BOXES } from "./sightline";
import { subjectOf } from "./followFocus";

describe("sight lines past columns and plants", () => {
  const [cx, cz] = COLUMN_XY[0];
  const [px, , pz] = PLANT_SPOTS[0];
  const EYE = 2;
  const HEAD = 1.3;

  it("a head straight behind a column is hidden, one beside it is not", () => {
    expect(headHidden([cx - 10, EYE, cz], [cx + 3, HEAD, cz])).toBe(true);
    expect(headHidden([cx - 10, EYE, cz], [cx + 3, HEAD, cz + 1.2])).toBe(false);
  });

  it("does not miss a column on a long line (exact test, not sampled)", () => {
    // 40 m line, the column a 0.6 m sliver in the middle of it.
    expect(headHidden([cx - 20, EYE, cz + 0.1], [cx + 20, HEAD, cz - 0.1])).toBe(true);
  });

  it("a column hides from any height; a plant only below its foliage", () => {
    expect(headHidden([cx - 10, 5.5, cz], [cx + 3, HEAD, cz])).toBe(true);
    // Camera 4 m above the foliage, head 6 m behind the plant: the line is 2.9 m up as it passes the plant.
    expect(headHidden([px - 10, 5.5, pz], [px + 6, HEAD, pz])).toBe(false);
    // Eye level: the foliage is in the way.
    expect(headHidden([px - 10, EYE, pz], [px + 3, HEAD, pz])).toBe(true);
  });

  it("someone sitting against a column is not hidden by it", () => {
    expect(headHidden([cx - 10, EYE, cz], [cx - 0.35, HEAD, cz])).toBe(false);
  });

  it("a line that ends before the column is clear", () => {
    expect(headHidden([cx - 10, EYE, cz], [cx - 2, HEAD, cz])).toBe(false);
  });

  it("knows every column and plant", () => {
    expect(TALL_BOXES.length).toBe(COLUMN_XY.length + PLANT_SPOTS.length);
  });
});

describe("the follow beat's subject", () => {
  it("is the worker, the receiver of a handoff, the approver at a gate", () => {
    expect(subjectOf("worker|w_a")).toBe("w_a");
    expect(subjectOf("mobilize|w_b")).toBe("w_b");
    expect(subjectOf("handoff|w_a|w_b")).toBe("w_b");
    expect(subjectOf("approval|w_a|h_x")).toBe("h_x");
    expect(subjectOf("approval|w_a|")).toBe("w_a");
    expect(subjectOf("done")).toBeNull();
    expect(subjectOf(null)).toBeNull();
  });
});
