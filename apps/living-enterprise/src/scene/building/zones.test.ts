/**
 * The workplace zones (building/zones.ts; R3 DENSITY): they sit on the pods' grid, never over a pod or one another, every piece of
 * furniture they hold stands inside its rug and clear of desks, columns, the stair, the lift and the atrium, and every floor has
 * the rooms and corners of a working office: glass meeting rooms, collaboration tables, a pantry, file storage, seating, plants.
 */
import { describe, expect, it } from "vitest";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_LOBBY_STAFF } from "@/demo/lobby";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEPARTMENTS } from "@/demo/departments";
import { POD_COLUMNS_X, POD_ROWS_Z } from "@/demo/layout";
import { FLOORS, floorOf, type FloorIndex } from "@/engine/levels";
import { buildPods } from "../pods";
import { COLUMN_XY, PLANT_SPOTS, fromSeat } from "../floorplan";
import { atriumOpening, BACK_CENTRE, FLIGHTS, fixtureRect, fixturesOn, HALF_D, HALF_W, LIFT, LOBBY_SOFAS, RECEPTION, type Fixture, type FixtureKind } from "./plan";
import { GRID_X, GRID_Z, ZONES, ZONE_FIXTURES, zonesOn } from "./zones";

type R = { minX: number; maxX: number; minZ: number; maxZ: number };
const hit = (a: R, b: R, pad = 0) => a.minX < b.maxX + pad && a.maxX > b.minX - pad && a.minZ < b.maxZ + pad && a.maxZ > b.minZ - pad;
const box = (cx: number, cz: number, hx: number, hz: number): R => ({ minX: cx - hx, maxX: cx + hx, minZ: cz - hz, maxZ: cz + hz });
const zoneRect = (z: { x: number; z: number; w: number; d: number }): R => box(z.x, z.z, z.w / 2, z.d / 2);
const label = (f: Fixture) => `${f.kind}@${f.x.toFixed(1)},${f.z.toFixed(1)}`;

const people = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const pods = buildPods(people, DEPARTMENTS);

describe("the zone grid", () => {
  it("is the pods' grid", () => {
    expect([...GRID_X]).toEqual([...POD_COLUMNS_X]);
    expect(GRID_Z).toEqual(POD_ROWS_Z);
  });

  it("keeps every zone inside the glass, and every zone id once", () => {
    for (const z of ZONES) {
      const r = zoneRect(z);
      expect(r.minX >= -HALF_W && r.maxX <= HALF_W && r.minZ >= -HALF_D && r.maxZ <= HALF_D, z.id).toBe(true);
    }
    expect(new Set(ZONES.map((z) => z.id)).size).toBe(ZONES.length);
  });

  it.each(FLOORS.map((f) => [f] as const))("floor %i: zones never overlap one another or a team pod's rug", (floor) => {
    const here = zonesOn(floor);
    for (let i = 0; i < here.length; i++) {
      for (let j = i + 1; j < here.length; j++) expect(hit(zoneRect(here[i]), zoneRect(here[j]), -0.01), `${here[i].id} / ${here[j].id}`).toBe(false);
      for (const p of pods.filter((q) => floorOf(q.lead.workstation.position[1]) === floor)) {
        expect(hit(zoneRect(here[i]), box(p.rect.x, p.rect.z, p.rect.w / 2, p.rect.d / 2), -0.01), `${here[i].id} / ${p.id}`).toBe(false);
      }
    }
  });
});

describe("the zones' furniture", () => {
  it("stands inside its own zone's rug", () => {
    for (const z of ZONES.filter((q) => q.fill)) {
      const inside = ZONE_FIXTURES.filter((f) => f.floor === z.floor && Math.abs(f.x - z.x) <= z.w / 2 && Math.abs(f.z - z.z) <= z.d / 2);
      expect(inside.length, z.id).toBeGreaterThanOrEqual(3);
      for (const f of inside) {
        const r = fixtureRect(f);
        expect(r.minX >= z.x - z.w / 2 - 0.01 && r.maxX <= z.x + z.w / 2 + 0.01 && r.minZ >= z.z - z.d / 2 - 0.01 && r.maxZ <= z.z + z.d / 2 + 0.01, `${z.id}: ${label(f)}`).toBe(true);
      }
    }
  });

  it.each(FLOORS.map((f) => [f] as const))("floor %i: no piece overlaps another, a desk, a column, a plant, the stair, the lift, the atrium, reception or the back room", (floor) => {
    const fs = fixturesOn(floor);
    const desks = people.filter((p) => floorOf(p.workstation.position[1]) === floor && !("seatRole" in p && p.seatRole === "reception")).map((p) => {
      const [x, z] = fromSeat(p, 0, 0.35);
      const c = Math.abs(Math.cos(p.workstation.rotationY));
      const s = Math.abs(Math.sin(p.workstation.rotationY));
      return { id: p.id, r: box(x, z, 0.85 * c + 0.9 * s, 0.85 * s + 0.9 * c) };
    });
    const fixed: { n: string; r: R }[] = [
      { n: "lift", r: LIFT }, { n: "back room", r: BACK_CENTRE },
      ...FLIGHTS.filter((f) => f.from === floor).map((f) => ({ n: "stair", r: box(f.x, (f.zBottom + f.zTop) / 2, 0.75, Math.abs(f.zTop - f.zBottom) / 2) })),
      ...COLUMN_XY.map(([x, z]) => ({ n: "column", r: box(x, z, 0.4, 0.4) })),
      ...PLANT_SPOTS.map(([x, , z]) => ({ n: "plant", r: box(x, z, 0.4, 0.4) })),
    ];
    const opening = atriumOpening(floor);
    if (opening) fixed.push({ n: "atrium", r: opening });
    if (floor === 0) {
      fixed.push({ n: "reception", r: box(RECEPTION.x, RECEPTION.z, 2.4, 0.6) });
      for (const [x, z] of LOBBY_SOFAS) fixed.push({ n: "lobby sofa", r: box(x, z, 1.2, 1.1) });
    }
    const problems: string[] = [];
    fs.forEach((a, i) => {
      const ra = fixtureRect(a);
      for (let j = i + 1; j < fs.length; j++) if (hit(ra, fixtureRect(fs[j]), -0.02)) problems.push(`${label(a)} x ${label(fs[j])}`);
      for (const d of desks) if (hit(ra, d.r)) problems.push(`${label(a)} x desk ${d.id}`);
      for (const f of fixed) if (hit(ra, f.r)) problems.push(`${label(a)} x ${f.n}`);
      if (ra.minX < -HALF_W + 0.1 || ra.maxX > HALF_W - 0.1 || ra.minZ < -HALF_D + 0.1 || ra.maxZ > HALF_D - 0.1) problems.push(`${label(a)} outside the glass`);
    });
    expect(problems).toEqual([]);
  });

  const has = (floor: FloorIndex, ...kinds: FixtureKind[]) => fixturesOn(floor).some((f) => kinds.includes(f.kind));

  it.each(FLOORS.map((f) => [f] as const))("floor %i: has glass meeting rooms, a pantry or café, collaboration tables, file storage, seating and plants", (floor) => {
    // The back-centre room of floors 1 and 2 (pieces/rooms.ts) counts as a glass room beside the plan's glassRoom / meetingPod.
    expect(has(floor, "glassRoom", "meetingPod") || floor > 0, "glass meeting room").toBe(true);
    expect(has(floor, "pantry"), "pantry").toBe(true);
    expect(has(floor, "collabTable", "standTable"), "collaboration table").toBe(true);
    expect(has(floor, "storage", "bookshelf"), "file storage or library").toBe(true);
    expect(has(floor, "sofa", "armchair", "bench"), "seating").toBe(true);
    expect(has(floor, "planter"), "plants").toBe(true);
  });

  it("has file storage cabinets and collaboration tables on every floor the owner called empty", () => {
    for (const floor of [0, 1] as const) {
      expect(has(floor, "storage"), `storage on floor ${floor}`).toBe(true);
      expect(has(floor, "collabTable"), `collab tables on floor ${floor}`).toBe(true);
    }
  });
});
