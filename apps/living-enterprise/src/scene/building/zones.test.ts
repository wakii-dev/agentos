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
import { atriumOpening, BACK_CENTRE, FLIGHTS, fixtureRect, fixturesOn, HALF_D, HALF_W, LIFT, LIFT_DOOR, LOBBY_SOFAS, RECEPTION, STAIR_SPOT, type Fixture, type FixtureKind } from "./plan";
import { GRID_X, GRID_Z, LOBBY_WAIT_SOFAS, RUG_NEAR_STATUS_SAT, RUG_STATUS_HUE_DEG, ZONE_FINISH, ZONE_RUG, ZONES, ZONE_FIXTURES, zonesOn } from "./zones";
import * as THREE from "three";
import { LED_HEX } from "@/ui/labels";
import { mix } from "../sceneMaterials";
import { RUG_BASE, RUG_TEAM_TINT } from "../PodMarkers";

/** Pieces one sees over (intro/clearance.ts: below LOW_TOP_M), the only kinds a lobby holds. */
const LOW: ReadonlySet<FixtureKind> = new Set<FixtureKind>(["sofa", "armchair", "coffeeTable", "planter", "display", "bench", "standTable"]);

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

  // density-2 review: "bare stone round the stair". The lobby (the hall under the atrium and its two wings along the front glass)
  // is furnished from its template like every other zone: waiting lounges, product plinths, planters.
  it("furnishes the lobby: a waiting lounge, product plinths and planters in the hall and in each wing, all low pieces", () => {
    const lobby = zonesOn(0).filter((z) => z.kind === "lobby");
    expect(lobby.map((z) => z.id).sort()).toEqual(["f0-lobby", "f0-lobby-l", "f0-lobby-r"]);
    for (const z of lobby) {
      expect(z.fill, z.id).toBe(true);
      expect(ZONE_FINISH[z.kind]).toBe("stone");
      const kinds = ZONE_FIXTURES.filter((f) => f.floor === 0 && Math.abs(f.x - z.x) <= z.w / 2 && Math.abs(f.z - z.z) <= z.d / 2).map((f) => f.kind);
      expect(kinds.filter((k) => k === "sofa").length, `${z.id} sofas`).toBeGreaterThanOrEqual(1);
      expect(kinds.filter((k) => k === "display").length, `${z.id} plinths`).toBeGreaterThanOrEqual(2);
      expect(kinds.filter((k) => k === "planter").length, `${z.id} planters`).toBeGreaterThanOrEqual(1);
      // The intro camera and the eye-level view look over a lobby (intro/clearance.ts LOW_TOP_M): nothing tall in it.
      expect(kinds.filter((k) => !LOW.has(k)), z.id).toEqual([]);
    }
    // Visitors wait on the template's sofas (scene/life/LobbyVisitorsSeats.ts): sofas the lobby really has.
    expect(LOBBY_WAIT_SOFAS.length).toBeGreaterThanOrEqual(lobby.length);
    for (const s of LOBBY_WAIT_SOFAS) {
      expect(ZONE_FIXTURES).toContainEqual(s);
      expect(lobby.some((z) => Math.abs(s.x - z.x) <= z.w / 2 && Math.abs(s.z - z.z) <= z.d / 2)).toBe(true);
    }
  });

  it("keeps the stair's foot, the lift doors and the walk-in spot clear in the lobby", () => {
    const fs = fixturesOn(0).map(fixtureRect);
    const clear = (x: number, z: number, r: number, what: string) => expect(fs.filter((q) => hit(q, box(x, z, r, r))), what).toEqual([]);
    clear(STAIR_SPOT[0][0], STAIR_SPOT[0][1], 0.6, "the foot of the stair");
    clear(LIFT_DOOR[0], LIFT_DOOR[1], 0.6, "the lift doors");
    clear(0, HALF_D - 0.6, 0.8, "the entrance");
  });
});

// final-look (art director, 2026-11-09: "the orange floor sits close to the amber LED"): status lives on the digital workers'
// LEDs, so no floor covering may wear a status colour. A zone's rug or a pod's rug whose hue lies within RUG_STATUS_HUE_DEG of
// a status LED that the data shows (online, processing, approval, error) is a tinted grey, at most RUG_NEAR_STATUS_SAT saturated.
describe("the floor coverings and the status LEDs", () => {
  const hsl = (hex: string) => {
    const c = new THREE.Color(hex);
    const o = { h: 0, s: 0, l: 0 };
    c.getHSL(o, THREE.SRGBColorSpace);
    return { h: o.h * 360, s: o.s };
  };
  const statusHues = (["online", "processing", "approval", "error"] as const).map((k) => hsl(LED_HEX[k]).h);
  const near = (h: number) => Math.min(...statusHues.map((x) => { const d = Math.abs(h - x) % 360; return Math.min(d, 360 - d); }));
  const coverings: [string, string][] = [
    ...Object.entries(ZONE_RUG).map(([k, v]): [string, string] => [`zone ${k}`, v]),
    ...buildPods([...DEMO_WORKERS, ...DEMO_HUMANS], DEPARTMENTS).map((p): [string, string] => [`pod ${p.id}`, mix(RUG_BASE, p.color, RUG_TEAM_TINT)]),
  ];

  it("wears no status hue: near one, it is a grey", () => {
    const bad = coverings.filter(([, hex]) => near(hsl(hex).h) < RUG_STATUS_HUE_DEG && hsl(hex).s > RUG_NEAR_STATUS_SAT)
      .map(([id, hex]) => `${id} ${hex}: hue ${hsl(hex).h.toFixed(0)}° (${near(hsl(hex).h).toFixed(0)}° from a status), saturation ${hsl(hex).s.toFixed(3)}`);
    expect(coverings.length).toBeGreaterThan(Object.keys(ZONE_RUG).length);
    expect(bad).toEqual([]);
  });
});
