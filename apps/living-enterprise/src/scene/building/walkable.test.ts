import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { FLOORS, floorOf, walkable, type FloorIndex, type FloorRect, type Walkable } from "@/engine/levels";
import { fromSeat, type Seated } from "../floorplan";
import { buildWalkable, BUILDING_WALKABLE } from "./walkable";
import { atriumOpening, FIXTURES, fixtureRect, HEAD_OF_TECH_PLACE, LIFT } from "./plan";
import { FRONT_TALK_M } from "../walk/path";

const people: Seated[] = [...DEMO_WORKERS, ...DEMO_HUMANS];
const w: Walkable = buildWalkable(() => ({ people, departments: DEPARTMENTS }));
const BODY = 0.3;
const CELL = 0.25;

const inRect = (r: FloorRect, x: number, z: number, pad: number) => x > r.minX - pad && x < r.maxX + pad && z > r.minZ - pad && z < r.maxZ + pad;
function free(floor: FloorIndex, x: number, z: number): boolean {
  const b = w.bounds(floor);
  if (x < b.minX + BODY || x > b.maxX - BODY || z < b.minZ + BODY || z > b.maxZ - BODY) return false;
  return !w.obstacles(floor).some((r) => inRect(r, x, z, BODY));
}

/** Cells reachable from the floor's spawn, 4-connected, on a 0.25 m grid. */
function reach(floor: FloorIndex): (x: number, z: number) => boolean {
  const b = w.bounds(floor);
  const cols = Math.ceil((b.maxX - b.minX) / CELL) + 1;
  const rows = Math.ceil((b.maxZ - b.minZ) / CELL) + 1;
  const at = (c: number, r: number): [number, number] => [b.minX + c * CELL, b.minZ + r * CELL];
  const seen = new Uint8Array(cols * rows);
  const s = w.spawn(floor);
  const start: [number, number] = [Math.round((s.x - b.minX) / CELL), Math.round((s.z - b.minZ) / CELL)];
  const queue: number[] = [start[1] * cols + start[0]];
  seen[queue[0]] = 1;
  while (queue.length) {
    const k = queue.pop() as number;
    const c = k % cols;
    const r = Math.floor(k / cols);
    for (const [dc, dr] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nc = c + dc;
      const nr = r + dr;
      if (nc < 0 || nr < 0 || nc >= cols || nr >= rows) continue;
      const nk = nr * cols + nc;
      if (seen[nk] || !free(floor, ...at(nc, nr))) continue;
      seen[nk] = 1;
      queue.push(nk);
    }
  }
  return (x, z) => {
    const c = Math.round((x - b.minX) / CELL);
    const r = Math.round((z - b.minZ) / CELL);
    for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
      const k = (r + dr) * cols + (c + dc);
      if (k >= 0 && k < seen.length && seen[k]) return true;
    }
    return false;
  };
}

describe("the building's walkable", () => {
  it("is the one registered for walk mode", () => {
    expect(walkable()).toBe(BUILDING_WALKABLE);
  });

  it.each(FLOORS.map((f) => [f] as const))("floor %i: has obstacles, the atrium and lift among them, and a free spawn", (floor) => {
    const obstacles = w.obstacles(floor);
    expect(obstacles.length).toBeGreaterThan(20);
    const covers = (r: FloorRect) => obstacles.some((o) => o.minX <= r.minX + 1e-9 && o.maxX >= r.maxX - 1e-9 && o.minZ <= r.minZ + 1e-9 && o.maxZ >= r.maxZ - 1e-9);
    expect(covers(LIFT)).toBe(true);
    const opening = atriumOpening(floor);
    expect(opening === null).toBe(floor === 0);
    if (opening) expect(covers(opening)).toBe(true);
    for (const f of FIXTURES.filter((x) => x.floor === floor)) expect(covers(fixtureRect(f)), f.kind).toBe(true);
    const s = w.spawn(floor);
    expect(free(floor, s.x, s.z)).toBe(true);
  });

  it.each(FLOORS.map((f) => [f] as const))("floor %i: every desk can be walked up to from the spawn (flood fill, 0.25 m, body 0.3 m)", (floor) => {
    const ok = reach(floor);
    const stuck: string[] = [];
    for (const p of people.filter((q) => floorOf(q.workstation.position[1]) === floor)) {
      // Beside the chair or behind it: where one stands to talk to them.
      const spots = ([[-1.3, -0.65], [1.3, -0.65], [-0.85, -0.2], [0.85, -0.2], [0, -1.05]] as [number, number][]).map(([lx, lz]) => fromSeat(p, lx, lz));
      if (!spots.some(([x, z]) => free(floor, x, z) && ok(x, z))) stuck.push(p.id);
    }
    expect(stuck).toEqual([]);
  });

  it.each(FLOORS.map((f) => [f] as const))("floor %i: the spawn looks into the floor, at least 5 m of open floor ahead (round 2: not at a desk, the glass or a wall)", (floor) => {
    const s = w.spawn(floor);
    const b = w.bounds(floor);
    let d = 0;
    while (d < 30) {
      const x = s.x + Math.sin(s.yaw) * (d + 0.1);
      const z = s.z + Math.cos(s.yaw) * (d + 0.1);
      if (x < b.minX || x > b.maxX || z < b.minZ || z > b.maxZ || !free(floor, x, z)) break;
      d += 0.1;
    }
    expect(d).toBeGreaterThanOrEqual(5);
  });

  it("has a stair and a lift on every floor, the lift doors one above the other, each reachable", () => {
    const lifts = w.portals().filter((p) => p.kind === "lift");
    const stairs = w.portals().filter((p) => p.kind === "stairs");
    expect(lifts.map((p) => p.floor).sort()).toEqual([...FLOORS]);
    expect(stairs.map((p) => p.floor).sort()).toEqual([...FLOORS]);
    for (const p of lifts) expect([p.x, p.z]).toEqual([lifts[0].x, lifts[0].z]);
    for (const p of [...lifts, ...stairs]) {
      expect(free(p.floor, p.x, p.z), `${p.kind} ${p.floor}`).toBe(true);
      expect(reach(p.floor)(p.x, p.z), `${p.kind} ${p.floor}`).toBe(true);
    }
  });
});

describe("the head of department's place (demo/namedPeople.ts)", () => {
  const onFloor = (noNamedPlace: boolean) => buildWalkable(() => ({ people, departments: DEPARTMENTS, noNamedPlace })).obstacles(HEAD_OF_TECH_PLACE.floor);
  const covers = (rects: readonly FloorRect[]) => rects.some((r) => inRect(r, HEAD_OF_TECH_PLACE.x, HEAD_OF_TECH_PLACE.z, 0));

  it("is walked round in Demo Mode, and leaves nothing to bump into in Live Mode, where it is not drawn", () => {
    expect(covers(onFloor(false))).toBe(true);
    expect(covers(onFloor(true))).toBe(false);
  });

  it("leaves the spot in front of the desk free and reachable from the lift, and every floor still connected", () => {
    const reachable = reach(HEAD_OF_TECH_PLACE.floor);
    expect(reachable(HEAD_OF_TECH_PLACE.x, HEAD_OF_TECH_PLACE.z + FRONT_TALK_M)).toBe(true);
    // Round both sides of it and behind it, in the department's aisle.
    for (const [x, z] of [[-2.2, -6.5], [2.2, -6.5]] as const) expect(reachable(x, z)).toBe(true);
  });
});
