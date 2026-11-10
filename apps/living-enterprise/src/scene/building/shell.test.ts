/**
 * The ceiling of the floor in view (polish after Gate 6B): the timber baffles hang from the soffit and
 * stop at its openings. One ran across the atrium's skylight 0.7 m over the default camera and read as
 * a dark beam through the top of the frame.
 */
import { describe, expect, it } from "vitest";
import { CEILING_CLEAR, FLOOR_COUNT, FLOORS, SLAB_T, type FloorIndex, type FloorRect } from "@/engine/levels";
import type { Geometries } from "./batch";
import { floorView } from "./floorView";
import { openingAbove, SECTION_Z } from "./plan";
import { ceilingCapped, spansAround, storeyGeometry } from "./shell";

describe("the ceiling's baffles", () => {
  it("leave out the parts of a run that cross an opening", () => {
    expect(spansAround(-10, 10, [{ minX: -2, maxX: 3, minZ: 0, maxZ: 1 }])).toEqual([[-10, -2], [3, 10]]);
    expect(spansAround(-10, 10, [])).toEqual([[-10, 10]]);
    expect(spansAround(-10, 10, [{ minX: -12, maxX: 12, minZ: 0, maxZ: 1 }])).toEqual([]);
  });

  it.each(FLOORS.map((f) => [f] as const))("never hang over the opening above floor %i", (floor) => {
    const soffit = storeyGeometry(floor, false, "full").ceiling.soffit;
    expect(soffit).toBeDefined();
    const o = openingAbove(floor);
    const pos = soffit!.getAttribute("position");
    const index = soffit!.getIndex();
    const vertex = (k: number) => (index ? index.getX(k) : k);
    const count = index ? index.count : pos.count;
    const over: string[] = [];
    for (let k = 0; k < count; k += 3) {
      const v = [vertex(k), vertex(k + 1), vertex(k + 2)];
      const xs = v.map((i) => pos.getX(i));
      const ys = v.map((i) => pos.getY(i));
      const zs = v.map((i) => pos.getZ(i));
      // A baffle's face (below the soffit; the skylight's glazing bars sit higher) reaching into the opening.
      if (Math.max(...ys) > CEILING_CLEAR - 0.1) continue;
      const z = (Math.min(...zs) + Math.max(...zs)) / 2;
      if (Math.min(...xs) < o.maxX - 0.1 && Math.max(...xs) > o.minX + 0.1 && z > o.minZ + 0.1 && z < o.maxZ - 0.1) over.push(`${xs[0].toFixed(1)}…${xs[1].toFixed(1)} @z ${z.toFixed(2)}`);
    }
    expect(over).toEqual([]);
  });
});

describe("the top floor in section", () => {
  // The floors below are closed at the cut by the slab of the floor above; the top floor has none, and its
  // ceiling used to end in nothing (polish after Gate 6B, "missing ceiling").
  it("closes its cut ceiling with a band the depth of a slab, within its own storey", () => {
    const soffit = storeyGeometry((FLOOR_COUNT - 1) as FloorIndex, true, "full").ceiling.soffit!;
    const pos = soffit.getAttribute("position");
    let low = Infinity;
    let high = -Infinity;
    for (let i = 0; i < pos.count; i++) {
      if (pos.getZ(i) < SECTION_Z - 0.45 || pos.getZ(i) > SECTION_Z + 0.01) continue;
      low = Math.min(low, pos.getY(i));
      high = Math.max(high, pos.getY(i));
    }
    expect(low).toBeLessThanOrEqual(CEILING_CLEAR - SLAB_T + 0.05);
    expect(high).toBeLessThanOrEqual(CEILING_CLEAR + 0.06);
  });
});

/** Triangles of a batch whose centre lies inside the rectangle (a margin in from its edges), every finish. */
function inside(g: Geometries, o: FloorRect, margin = 0.3): number {
  let n = 0;
  for (const geom of Object.values(g)) {
    if (!geom) continue;
    const pos = geom.getAttribute("position");
    const index = geom.getIndex();
    const count = index ? index.count : pos.count;
    const at = (k: number) => (index ? index.getX(k) : k);
    for (let k = 0; k < count; k += 3) {
      const v = [at(k), at(k + 1), at(k + 2)];
      const x = v.reduce((s, i) => s + pos.getX(i), 0) / 3;
      const z = v.reduce((s, i) => s + pos.getZ(i), 0) / 3;
      if (x > o.minX + margin && x < o.maxX - margin && z > o.minZ + margin && z < o.maxZ - margin) n++;
    }
  }
  return n;
}

// final-fix review (intro 02, the lobby): the ground floor's ceiling capped the atrium with the skylight while floors 1
// and 2 were drawn above it, a flat navy sheet with bars over nothing ("a void in the ceiling").
describe("the atrium opening in a ceiling", () => {
  it.each(FLOORS.filter((f) => f < FLOOR_COUNT - 1).map((f) => [f] as const))("under floor %i: open when the floor above is drawn, capped when it is not", (floor) => {
    const g = storeyGeometry(floor, false, "full");
    const o = openingAbove(floor);
    expect(inside(g.ceiling, o)).toBeGreaterThan(0);
    expect(g.ceilingOpen).not.toBeNull();
    expect(inside(g.ceilingOpen!, o)).toBe(0);
    expect(ceilingCapped(floor, true)).toBe(false);
    expect(ceilingCapped(floor, false)).toBe(true);
  });

  it("under the roof: always the skylight, and no open variant", () => {
    const top = (FLOOR_COUNT - 1) as FloorIndex;
    const g = storeyGeometry(top, false, "full");
    expect(inside(g.ceiling, openingAbove(top))).toBeGreaterThan(0);
    expect(g.ceilingOpen).toBeNull();
    expect(ceilingCapped(top, false)).toBe(true);
  });

  it("the intro draws the tower whole, so the lobby looks up the atrium; walking a floor, its ceiling is capped", () => {
    const intro = floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: true });
    expect(ceilingCapped(0, intro.show[1] !== "hidden")).toBe(false);
    const walk = floorView({ viewFloor: 0, mode: "walk", preset: "executive-overview", intro: false });
    expect(ceilingCapped(0, walk.show[1] !== "hidden")).toBe(true);
  });
});
