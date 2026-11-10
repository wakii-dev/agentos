/** The ceiling's lights follow the plate on every floor (Stage 5 review: laid out for the old 46×32 m floor, the back and front rows were dark). */
import { describe, expect, it } from "vitest";
import { MEETING_ROOM, OFFICE } from "@/engine/presets";
import { FLOORS, floorOf } from "@/engine/levels";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { CEILING_POINT_LIGHTS, CEILING_STRIP_LEN, CEILING_STRIPS_BY_FLOOR } from "./ceilingPlan";
import { fromSeat } from "./floorplan";
import { ATRIUM, rectContains } from "./building/plan";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS];
const near = (p: [number, number], list: readonly (readonly [number, number])[]) => Math.min(...list.map((q) => Math.hypot(q[0] - p[0], q[1] - p[1])));

describe.each(FLOORS.map((f) => [f] as const))("ceiling lights of floor %i", (floor) => {
  const strips = CEILING_STRIPS_BY_FLOOR[floor];
  const desks = people.filter((p) => floorOf(p.workstation.position[1]) === floor).map((p) => fromSeat(p, 0, 0.78));
  /** Plan distance from a point to the nearest strip (a segment along x). */
  const toStrip = (p: [number, number]) => Math.min(...strips.map(([x, z]) => Math.hypot(Math.max(0, Math.abs(p[0] - x) - CEILING_STRIP_LEN / 2), p[1] - z)));

  it("hang over every desk on the floor: no desk is more than 2 m from a strip", () => {
    expect(desks.length).toBeGreaterThan(0);
    expect(desks.filter((d) => toStrip(d) > 2).map((d) => d.map((v) => v.toFixed(1)).join(","))).toEqual([]);
  });

  it("stay inside the floor, off the atrium and off the meeting room's glass roof", () => {
    for (const [x, z] of strips) {
      expect(Math.abs(x) + CEILING_STRIP_LEN / 2).toBeLessThan(OFFICE.width / 2);
      expect(Math.abs(z)).toBeLessThan(OFFICE.depth / 2);
      expect(rectContains(ATRIUM, x, z)).toBe(false);
      if (floor === 2) expect(Math.abs(x - MEETING_ROOM.x) < MEETING_ROOM.w / 2 && Math.abs(z - MEETING_ROOM.z) < MEETING_ROOM.d / 2).toBe(false);
    }
  });

  it("light the whole floor front to back, and every desk within 11 m of a warm point light", () => {
    expect(CEILING_POINT_LIGHTS).toHaveLength(4);
    expect(desks.filter((d) => near(d, CEILING_POINT_LIGHTS) > 11)).toEqual([]);
    expect(Math.min(...strips.map((s) => s[1]))).toBeLessThanOrEqual(-OFFICE.depth / 2 + 3);
    expect(Math.max(...strips.map((s) => s[1]))).toBeGreaterThanOrEqual(OFFICE.depth / 2 - 3);
  });
});
