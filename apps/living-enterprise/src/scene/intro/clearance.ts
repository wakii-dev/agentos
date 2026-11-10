/**
 * Where the intro camera may be (owner 2026-11-08: no collisions through walls or people). Built from
 * the data the building and the people are drawn from: the slabs and their atrium openings, the outer
 * walls, the stair flights, the lift shaft, the back-centre room, the columns and plants, every fixture
 * of plan.ts, the desks and chairs of whoever sits on the floor (floorplan.fromSeat, the same boxes the
 * routes steer round), and the people where they are at a given moment (liveAnchor: seated, walking or
 * standing). Tall things block at any height; desks, sofas and low furniture only below the height a
 * camera clears them at. The front wall steps aside for a camera outside the front of the building
 * (building/Storey.tsx), so the camera may cross it, but only through the middle pane (between two
 * mullions on every floor, inside the ground floor's entrance gap) and clear of the head and sill rails.
 * Pure.
 */
import type { Department, Vec3 } from "@/domain/types";
import { BUILDING_HEIGHT, CEILING_CLEAR, FLOOR_COUNT, FLOOR_HEIGHT, SLAB_T, floorOf, floorY, type FloorIndex, type FloorRect } from "@/engine/levels";
import { BACK_CENTRE, FLIGHTS, FLIGHT_W, HALF_D, HALF_W, LIFT, LOBBY_SOFAS, RECEPTION, atriumOpening, fixtureRect, fixturesOn, rectContains, rectDistance, type FixtureKind } from "../building/plan";
import { COLUMN_XY, PLANT_SPOTS, blockedAt, credenzaAt, floorOfDepartment, floorOfSeat, fromSeat, loungeSpot, type Box, type Seated } from "../floorplan";
import { gateHalf, gateX } from "../introPath";
import { TOWER_D, TOWER_W } from "../WorldBackdrop";

/** The camera's near plane (Office3D: 0.25 m) plus a little: nothing may come closer than this. */
export const NEAR_M = 0.32;
/** Through the front wall only in the middle of a pane, clear of the sill and head rails (introPath.ts gateX). */
const inGate = (f: FloorIndex, x: number, h: number) => Math.abs(x - gateX(f, x)) < gateHalf(f, x) && h > 0.6 && h < CEILING_CLEAR - 0.85;
/** A desk's screen tops out at 1.265 m (anchors WORKSTATION.screen), a sofa back or a counter lower: the camera clears them above this. */
const LOW_TOP_M = 1.32;
/** Plants' foliage stops here (sightline.ts). */
const PLANT_TOP_M = 2.4;
/** Fixtures that reach (nearly) the ceiling or a tall person's head: never flown through. */
const TALL: ReadonlySet<FixtureKind> = new Set<FixtureKind>(["bookshelf", "mediaWall", "greenWall", "partition", "glassRoom", "meetingPod", "booth", "pantry", "storage", "whiteboard"]);
/** A head, and the body under it, keep this far from the lens. */
const HEAD_CLEAR_M = 0.55;
const BODY_CLEAR_M = 0.42;

export interface PersonAt { head: Vec3; feet: readonly [number, number]; floor: FloorIndex }

/** What stands on each floor, plus where the people are at the moment being checked. */
export interface ClearanceWorld {
  low(floor: FloorIndex): Box[];
  tall(floor: FloorIndex): Box[];
  people(floor: FloorIndex): readonly PersonAt[];
}

/** A route above the desks keeps this much further from a tall thing than the walking grid does (the track rounds its corners). */
export const ROUTE_SPARE_M = 0.3;

/** What still stands in the way of a camera passing over the desks (introPath PASS_M): the tall things, as plan rects, grown by `spare`. */
export function tallRects(world: Pick<ClearanceWorld, "tall">, floor: FloorIndex, spare = ROUTE_SPARE_M): FloorRect[] {
  const g = spare;
  const out = world.tall(floor).map((b): FloorRect => {
    const c = Math.abs(Math.cos(b.yaw));
    const s = Math.abs(Math.sin(b.yaw));
    const ex = b.hx * c + b.hz * s + g;
    const ez = b.hx * s + b.hz * c + g;
    return { minX: b.x - ex, maxX: b.x + ex, minZ: b.z - ez, maxZ: b.z + ez };
  });
  for (const fl of FLIGHTS) if (fl.from === floor || fl.from + 1 === floor) out.push({ minX: fl.x - FLIGHT_W / 2 - g, maxX: fl.x + FLIGHT_W / 2 + g, minZ: Math.min(fl.zBottom, fl.zTop) - g, maxZ: Math.max(fl.zBottom, fl.zTop) + g });
  for (const [x, , z] of PLANT_SPOTS) out.push({ minX: x - 0.4 - g, maxX: x + 0.4 + g, minZ: z - 0.4 - g, maxZ: z + 0.4 + g });
  return out;
}

const axis = (r: FloorRect): Box => ({ x: (r.minX + r.maxX) / 2, z: (r.minZ + r.maxZ) / 2, hx: (r.maxX - r.minX) / 2, hz: (r.maxZ - r.minZ) / 2, yaw: 0 });

/** The tall things on a floor, as plan boxes: its TALL fixtures, the columns, the lift and the back-centre room (they reach the ceiling or a standing head). */
const tallMemo = new Map<FloorIndex, Box[]>();
export function tallBoxesOn(floor: FloorIndex): Box[] {
  let t = tallMemo.get(floor);
  if (!t) {
    t = fixturesOn(floor).filter((fx) => TALL.has(fx.kind)).map((fx) => axis(fixtureRect(fx)));
    for (const [x, z] of COLUMN_XY) t.push({ x, z, hx: 0.28, hz: 0.28, yaw: 0 });
    t.push(axis(LIFT), axis(BACK_CENTRE));
    tallMemo.set(floor, t);
  }
  return t;
}

/** The furniture of every floor, from the roster and the plan (the people's positions are added per moment). */
export function furnitureOf(seated: readonly Seated[], departments: readonly Department[]): Pick<ClearanceWorld, "low" | "tall"> {
  const low = new Map<FloorIndex, Box[]>();
  const tall = new Map<FloorIndex, Box[]>();
  for (const f of [0, 1, 2] as FloorIndex[]) {
    const here = seated.filter((w) => floorOfSeat(w) === f);
    const l: Box[] = [];
    const t: Box[] = [];
    for (const w of here) {
      const r = w.workstation.rotationY;
      const [dx, dz] = fromSeat(w, 0, 0.78);
      l.push({ x: dx, z: dz, hx: 0.75, hz: 0.36, yaw: r });
      const [sx, sz] = fromSeat(w, 0, 0);
      l.push({ x: sx, z: sz, hx: 0.3, hz: 0.35, yaw: r });
    }
    for (const d of departments) {
      if (floorOfDepartment(d) !== f) continue;
      const c = credenzaAt(d, here);
      if (c) l.push({ x: c[0], z: c[1], hx: 1.75, hz: 0.28, yaw: 0 });
      const s = loungeSpot(d, here);
      if (s) l.push({ x: s[0], z: s[1], hx: 1.45, hz: 0.45, yaw: 0 });
    }
    for (const fx of fixturesOn(f)) if (!TALL.has(fx.kind)) l.push(axis(fixtureRect(fx)));
    if (f === 0) {
      l.push({ x: RECEPTION.x, z: RECEPTION.z, hx: RECEPTION.w / 2 + 0.1, hz: RECEPTION.d / 2 + 0.1, yaw: 0 });
      for (const [x, z] of LOBBY_SOFAS) { l.push({ x, z, hx: 1.2, hz: 0.5, yaw: 0 }); l.push({ x, z: z - 1.6, hx: 0.55, hz: 0.55, yaw: 0 }); }
    }
    t.push(...tallBoxesOn(f));
    low.set(f, l);
    tall.set(f, t);
  }
  return { low: (f) => low.get(f) ?? [], tall: (f) => tall.get(f) ?? [] };
}

/** Within `pad` of a plan box (its corners rounded, as the walking grid keeps its distance). */
const nearBox = (x: number, z: number, b: Box, pad: number) => {
  const dx = x - b.x;
  const dz = z - b.z;
  const c = Math.cos(b.yaw);
  const s = Math.sin(b.yaw);
  return Math.hypot(Math.max(0, Math.abs(dx * c - dz * s) - b.hx), Math.max(0, Math.abs(dx * s + dz * c) - b.hz)) < pad;
};

/**
 * Why a camera at `p` would be inside something, or null when it is clear; `margin` keeps it that much further still
 * (planning), and `peopleMargin` that much further from people (planning keeps a wider corridor round them).
 */
export function cameraBlocked(p: Vec3, world: ClearanceWorld, margin = 0, peopleMargin = margin): string | null {
  const NEAR = NEAR_M + margin;
  const [x, y, z] = p;
  const inTower = Math.abs(x) < TOWER_W / 2 && Math.abs(z) < TOWER_D / 2;
  if (!inTower) return null;
  // The tower's own body above the office floors and below the ground floor.
  if (y > BUILDING_HEIGHT - NEAR) return "tower above the office floors";
  if (y < -SLAB_T - NEAR) return "tower below the ground floor";
  const inPlate = Math.abs(x) < HALF_W && Math.abs(z) < HALF_D;
  const f = floorOf(y);
  const h = y - floorY(f);
  // Between the glass and the outside shell (the fins, the exterior band): only through the gate.
  if (!inPlate) {
    if (Math.abs(x) >= HALF_W || z <= -HALF_D) return "outside the side or back wall, inside the tower";
    return inGate(f, x, h) ? null : "front wall outside a gate";
  }
  for (let k = 0; k <= FLOOR_COUNT; k++) {
    const top = floorY(k);
    if (y <= top - SLAB_T - NEAR || y >= top + NEAR) continue;
    const open = k > 0 && k < FLOOR_COUNT ? atriumOpening(k as FloorIndex) : null;
    if (!open || !rectContains(open, x, z, -NEAR)) return `slab ${k}`;
  }
  if (Math.abs(x) > HALF_W - NEAR || z < -HALF_D + NEAR) return "outer wall";
  if (z > HALF_D - NEAR && !inGate(f, x, h)) return "front wall";
  for (const fl of FLIGHTS) {
    const r = { minX: fl.x - FLIGHT_W / 2, maxX: fl.x + FLIGHT_W / 2, minZ: Math.min(fl.zBottom, fl.zTop), maxZ: Math.max(fl.zBottom, fl.zTop) };
    if (rectDistance(r, x, z) < NEAR && y > floorY(fl.from) - 0.1 && y < floorY(fl.from) + FLOOR_HEIGHT + 1.2) return `stair from floor ${fl.from}`;
  }
  for (const b of world.tall(f)) if (nearBox(x, z, b, NEAR)) return `tall furniture on floor ${f}`;
  if (h < PLANT_TOP_M + NEAR) for (const [px, , pz] of PLANT_SPOTS) if (Math.hypot(x - px, z - pz) < 0.4 + NEAR) return `plant on floor ${f}`;
  if (h < LOW_TOP_M + NEAR && blockedAt(x, z, world.low(f), NEAR)) return `furniture on floor ${f}`;
  for (const q of world.people(f)) {
    if (Math.hypot(x - q.head[0], y - q.head[1], z - q.head[2]) < HEAD_CLEAR_M + peopleMargin) return "a person's head";
    if (y < q.head[1] + 0.2 && Math.hypot(x - q.feet[0], z - q.feet[1]) < BODY_CLEAR_M + peopleMargin) return "a person";
  }
  return null;
}
