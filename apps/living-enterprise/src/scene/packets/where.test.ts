import { describe, expect, it } from "vitest";
import { floorY, FLOORS } from "@/engine/levels";
import { floorView } from "../building/floorView";
import { SECTION_Z } from "../building/plan";
import { packetShownAt } from "./where";

/** Travelling height over a floor: what `packetPoint` returns on that floor's aisles. */
const over = (f: number) => floorY(f) + 1.3;

describe("packets follow the building's floor view", () => {
  it("the default view (floor 2 in full, the shell below) shows no packet on floors 0 and 1", () => {
    const v = floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: false });
    expect(v.show).toEqual({ 0: "shell", 1: "shell", 2: "full" });
    expect(packetShownAt(v, over(0), 0)).toBe(false);
    expect(packetShownAt(v, over(1), 0)).toBe(false);
    expect(packetShownAt(v, over(2), 0)).toBe(true);
  });

  it("a floor preset in orbit shows only that floor's packets", () => {
    const v = floorView({ viewFloor: null, mode: "orbit", preset: "floor-1", intro: false });
    expect(FLOORS.map((f) => packetShownAt(v, over(f), 0))).toEqual([false, true, false]);
  });

  it("walking, only the walker's floor shows packets", () => {
    const v = floorView({ viewFloor: 1, mode: "walk", preset: "executive-overview", intro: false });
    expect(FLOORS.map((f) => packetShownAt(v, over(f), 0))).toEqual([false, true, false]);
  });

  it("the tower in section and the intro show every floor's packets", () => {
    const section = floorView({ viewFloor: null, mode: "orbit", preset: "tower-section", intro: false });
    const intro = floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: true });
    for (const v of [section, intro]) expect(FLOORS.map((f) => packetShownAt(v, over(f), 0))).toEqual([true, true, true]);
  });

  it("in section, the cut-away front of the upper floors shows no packet (no slab under it)", () => {
    const section = floorView({ viewFloor: null, mode: "orbit", preset: "tower-section", intro: false });
    const front = SECTION_Z + 2;
    expect(FLOORS.map((f) => packetShownAt(section, over(f), front))).toEqual([true, false, false]);
  });
});
