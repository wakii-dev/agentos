import { describe, expect, it } from "vitest";
import { craneWaypoints, crossesSlab } from "./crane";
import { pickTarget, REACH_M, type Candidate } from "./interact";
import { BUILDING_HEIGHT, floorY, SLAB_T } from "@/engine/levels";
import { buildingFlight, flightDone, flyVia, stepFlight, storeyOf, type Pose3 } from "./flight";

const EYE: [number, number, number] = [0, 1.65, 0];
const head = (id: string, x: number, z: number, floor = 0, y = 1.3): Candidate => ({ id, head: [x, floorY(floor) + y, z], floor });

describe("reticle target", () => {
  // Facing +z (yaw 0).
  it("picks the person in front within reach", () => {
    expect(pickTarget(EYE, 0, -0.08, 0, [head("a", 0.2, 2.5)])).toBe("a");
  });
  it("nobody beyond reach, nobody off to the side, nobody behind", () => {
    expect(pickTarget(EYE, 0, -0.08, 0, [head("far", 0, REACH_M + 0.3)])).toBeNull();
    expect(pickTarget(EYE, 0, -0.08, 0, [head("side", 2.5, 2)])).toBeNull();
    expect(pickTarget(EYE, 0, -0.08, 0, [head("back", 0, -2)])).toBeNull();
  });
  it("nobody on another floor, even right above", () => {
    expect(pickTarget(EYE, 0, -0.08, 0, [head("up", 0, 2.5, 1)])).toBeNull();
  });
  it("the one nearest the reticle wins; at the same bearing the nearer one", () => {
    expect(pickTarget(EYE, 0, -0.08, 0, [head("edge", 0.7, 2.6), head("centre", 0.05, 3.2)])).toBe("centre");
    expect(pickTarget(EYE, 0, -0.08, 0, [head("behind", 0, 3.6), head("front", 0, 1.8)])).toBe("front");
  });
  it("prefers the colleague one has just walked up to over a neighbour about as central", () => {
    const people = [head("neighbour", 0.1, 2.4), head("target", 0.45, 2.6)];
    expect(pickTarget(EYE, 0, -0.08, 0, people)).toBe("neighbour");
    expect(pickTarget(EYE, 0, -0.08, 0, people, "target")).toBe("target");
    // Not when they are out of the cone.
    expect(pickTarget(EYE, 0, -0.08, 0, [head("neighbour", 0.1, 2.4), head("target", 3, 1)], "target")).toBe("neighbour");
  });
  it("looking far up over a head picks nobody", () => {
    expect(pickTarget(EYE, 0, 0.9, 0, [head("a", 0, 2)])).toBeNull();
  });
});

const FOOT = { minX: -24, maxX: 24, minZ: -20, maxZ: 20 };

describe("crane between floors", () => {
  const onFloor = (f: number, x: number, z: number): Pose3 => ({ position: [x, floorY(f) + 2.2, z], target: [x + 1, floorY(f) + 1.2, z - 3] });

  it("goes straight on one floor", () => {
    expect(craneWaypoints(onFloor(0, -8, 4), onFloor(0, 8, -6), FOOT, [0, 0])).toEqual([]);
  });

  it("between floors: across to the shaft, through it, and no leg crosses a slab", () => {
    const a = onFloor(0, -8, 4);
    const b = onFloor(2, 9, -6);
    const via = craneWaypoints(a, b, FOOT, [0, 0]);
    expect(via.length).toBe(2);
    const legs = [a, ...via, b];
    for (let i = 1; i < legs.length; i++) expect(crossesSlab(legs[i - 1].position, legs[i].position, FOOT, [0, 0])).toBe(false);
  });

  it("out to the wide shot: horizontally out through the glazing first", () => {
    const a = onFloor(0, -4, 2);
    const wide: Pose3 = { position: [0, 23, 34], target: [0, 0.4, -4] };
    const via = craneWaypoints(a, wide, FOOT, [0, 0]);
    expect(via.length).toBe(1);
    expect(via[0].position[2]).toBeGreaterThan(FOOT.maxZ);
    expect(crossesSlab(a.position, via[0].position, FOOT, [0, 0])).toBe(false);
    expect(crossesSlab(via[0].position, wide.position, FOOT, [0, 0])).toBe(false);
  });
});

describe("fly in", () => {
  const PLATE = { minX: -24, maxX: 24, minZ: -20, maxZ: 20 };
  const sample = (from: Pose3, to: Pose3) => {
    const f = buildingFlight(from, to, PLATE, false);
    const out: Pose3 = { position: [0, 0, 0], target: [0, 0, 0] };
    const at: [number, number, number][] = [];
    for (let i = 0; i < 200 && !flightDone(f); i++) at.push([...stepFlight(f, 1 / 60, out).position] as [number, number, number]);
    return at;
  };

  it("comes in level through the front glazing of the target floor and ends exactly at the eye pose", () => {
    const from: Pose3 = { position: [0, 19, 30.5], target: [0, 0, 7] };
    const to: Pose3 = { position: [0, floorY(1) + 1.65, 15], target: [0, floorY(1) + 1.6, 10] };
    const at = sample(from, to);
    for (const p of at) if (p[2] < PLATE.maxZ) { expect(p[1]).toBeGreaterThan(floorY(1)); expect(p[1]).toBeLessThan(floorY(2)); }
    expect(at[at.length - 1]).toEqual(to.position);
  });

  it("between two floors inside the building (the default view is inside floor 2), no step crosses a slab", () => {
    const from: Pose3 = { position: [0, floorY(2) + 3, 11.5], target: [0, floorY(2) + 1.4, -2] };
    const to: Pose3 = { position: [0, 1.65, 18.8], target: [0, 1.6, 10] };
    for (const [a, b] of [[from, to], [to, from]]) {
      const at = sample(a, b);
      for (let i = 1; i < at.length; i++) expect(crossesSlab(at[i - 1], at[i], PLATE, null)).toBe(false);
      expect(at[at.length - 1]).toEqual(b.position);
    }
  });

  it("from behind the building it goes over the roof, not through it", () => {
    const from: Pose3 = { position: [10, 8, -40], target: [0, 4, 0] };
    const to: Pose3 = { position: [0, 1.65, 18.8], target: [0, 1.6, 10] };
    const at = sample(from, to);
    for (let i = 1; i < at.length; i++) expect(crossesSlab(at[i - 1], at[i], PLATE, null)).toBe(false);
    expect(Math.max(...at.map((p) => p[1]))).toBeGreaterThan(BUILDING_HEIGHT);
  });

  it("the floor in view while flying is the storey the camera is in", () => {
    expect([1.65, floorY(1) - SLAB_T + 0.01, floorY(1) + 1.65, floorY(2) + 3, 40].map(storeyOf)).toEqual([0, 1, 1, 2, 2]);
    expect(flyVia([0, 1.65, 0], [3, 1.9, 4], PLATE)).toEqual([]);
  });
});
