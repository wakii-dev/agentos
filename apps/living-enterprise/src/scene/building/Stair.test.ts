/**
 * The stair stays inside the storeys a view draws (density-2 review: on floor 1, with the floors above lifted off, the
 * stringers and the balustrade of the flight up to floor 2 stood over the ceiling line). Each flight is split at the
 * ceiling line of the floor it rises from: the part below is that floor's, the part above the next floor's, drawn only when
 * that floor is. Checked on the pure builders the renderer draws (Stair.tsx), for every camera preset, walking on each
 * floor and the intro; the browser lane (e2e/floors.spec.ts) checks the live group's tagged span the same way.
 */
import { describe, expect, it } from "vitest";
import { CEILING_CLEAR, FLOORS, floorY, type FloorIndex } from "@/engine/levels";
import { CAMERA_PRESETS, type CameraPreset } from "@/engine/presets";
import { checkFloors } from "./floorIntegrity";
import { floorView, type FloorView } from "./floorView";
import type { Place } from "./instances";
import { FLIGHTS } from "./plan";
import { flightParts, flightStoreys, splitAt, stairInView, topOf, type FlightParts } from "./Stair";

const all = (p: FlightParts): Place[] => [...p.treads, ...p.steel, ...p.glass];
/** Lowest corner of a placed box. */
const bottomOf = (p: Place) => 2 * p.y - topOf(p);
const ceilingOf = (f: number) => floorY(f) + CEILING_CLEAR;

const VIEWS: [string, FloorView][] = [
  ...CAMERA_PRESETS.map((p): [string, FloorView] => [p, floorView({ viewFloor: null, mode: "orbit", preset: p as CameraPreset, intro: false })]),
  ...FLOORS.map((f): [string, FloorView] => [`walking on floor ${f}`, floorView({ viewFloor: f, mode: "walk", preset: "executive-overview", intro: false })]),
  ["the intro", floorView({ viewFloor: null, mode: "orbit", preset: "executive-overview", intro: true })],
];

describe("cutting a tilted part at a height", () => {
  const stringer = flightParts(FLIGHTS[1]).steel[0];

  it("gives a part whose top is the cut, and a part above, end to end along the same line, as long as the whole", () => {
    const y = stringer.y + 0.5;
    const [lo, hi] = splitAt(stringer, y);
    expect(lo && hi).toBeTruthy();
    expect(topOf(lo!)).toBeCloseTo(y, 9);
    expect(lo!.s![2] + hi!.s![2]).toBeCloseTo(stringer.s![2], 9);
    // Both centres lie on the stringer's centre line.
    const slope = (q: Place) => (q.y - stringer.y) / (q.z - stringer.z);
    expect(slope(lo!)).toBeCloseTo(slope(hi!), 9);
    expect(hi!.y).toBeGreaterThan(lo!.y);
  });

  it("keeps a part that stays under the cut whole, and moves one wholly over it up", () => {
    expect(splitAt(stringer, topOf(stringer) + 0.01)).toEqual([stringer, null]);
    const tread = flightParts(FLIGHTS[0]).treads[0];
    expect(splitAt(tread, tread.y)).toEqual([null, tread]);
  });
});

describe.each(FLIGHTS.map((f) => [f.from, f] as const))("the flight from floor %i", (from, f) => {
  const { own, above } = flightStoreys(f);

  it("keeps its own part under its floor's ceiling line and the rest within the floor above", () => {
    expect(all(own).filter((p) => topOf(p) > ceilingOf(from) + 1e-9)).toEqual([]);
    expect(all(above).filter((p) => topOf(p) > ceilingOf(from + 1) + 1e-9)).toEqual([]);
    expect(all(above).length).toBeGreaterThan(0);
  });

  it("loses nothing: every tread is in one part, and every tilted part's length is the whole one's", () => {
    const whole = flightParts(f);
    expect(own.treads.length + above.treads.length).toBe(whole.treads.length);
    const length = (ps: Place[]) => ps.reduce((n, p) => n + (p.rx === undefined ? 0 : p.s![2]), 0);
    expect(length([...own.steel, ...above.steel])).toBeCloseTo(length(whole.steel), 9);
    expect(length([...own.glass, ...above.glass])).toBeCloseTo(length(whole.glass), 9);
  });
});

describe("the stair in every view", () => {
  it.each(VIEWS)("%s: nothing stands over the ceiling line of the highest floor drawn, and its tagged span holds it", (_, view) => {
    const drawn = stairInView(view);
    if (!drawn) return;
    const parts = all(drawn.parts);
    const top = Math.max(...FLOORS.filter((f) => view.show[f] !== "hidden")) as FloorIndex;
    expect(parts.filter((p) => topOf(p) > ceilingOf(top) + 1e-9).map((p) => `${p.y.toFixed(2)}`)).toEqual([]);
    const entry = { name: "stair", floor: drawn.floor, spans: drawn.spans, level: "shell", visible: true, minY: Math.min(...parts.map(bottomOf)), maxY: Math.max(...parts.map(topOf)) };
    expect(checkFloors([entry], view)).toEqual([]);
    expect(drawn.floor + drawn.spans - 1).toBeLessThanOrEqual(top);
  });

  it("floor 1 with the floors above lifted off draws its flight up to the ceiling line, and the whole flight when floor 2 is drawn", () => {
    const floor1 = stairInView(floorView({ viewFloor: null, mode: "orbit", preset: "floor-1", intro: false }))!;
    const floor2 = stairInView(floorView({ viewFloor: null, mode: "orbit", preset: "floor-2", intro: false }))!;
    expect(Math.max(...all(floor1.parts).map(topOf))).toBeCloseTo(ceilingOf(1), 6);
    expect(Math.max(...all(floor2.parts).map(topOf))).toBeGreaterThan(floorY(2) + 0.9);
    expect(floor1.spans).toBe(2);
    expect(floor2.spans).toBe(3);
  });
});
