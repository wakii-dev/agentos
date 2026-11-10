/**
 * Office life's walking routes (plan.ts): the floor's own aisle routes (floorplan.ts bestRoute over floorObstacles: desks,
 * chairs, walls, fixtures, the atrium), from a person's desk to a spot or to beside a colleague's desk, kept only when they
 * stay on the walker's side of the section line and are neither too short nor too long. Cached per floor's obstacle array,
 * so they are found once per roster across missions. Pure.
 */
import type { Department } from "@/domain/types";
import type { FloorIndex } from "@/engine/levels";
import { OFFICE_LIFE } from "@/demo/officeLife";
import { bestRoute, BODY_RADIUS, EXIT_SPOTS, floorObstacles, freeSpots, sightClear, VISIT_SPOTS, type Box, type P2, type Route } from "../floorplan";
import type { Person } from "../people";
import { routeOf } from "./outing";
import { sideOf, type Side, type Spot } from "./spots";

const crow = (a: P2, b: P2) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/** Aisle routes per floor's obstacles, kept across missions (the roster's desks do not move). */
const ways = new WeakMap<Box[], Map<string, { route: Route; spot: P2 } | null>>();

function wayOf(boxes: Box[], key: string, find: () => { route: Route; spot: P2 } | null) {
  let m = ways.get(boxes);
  if (!m) { m = new Map(); ways.set(boxes, m); }
  if (!m.has(key)) m.set(key, find());
  return m.get(key) ?? null;
}

/** On one side of the section line all the way, and neither too short nor too long. */
const routeFits = (floor: FloorIndex, side: Side, r: Route) => r.length >= OFFICE_LIFE.minWalkM && r.length <= OFFICE_LIFE.maxWalkM && r.points.every((p) => sideOf(floor, p[1]) === side);

/** A leg this short at either end of a route, turned back on the one before, is a corner of the route grid, not of the aisle. */
const HOOK_M = 0.4;

/**
 * The route without the route grid's end hooks (floorplan.findRoute ends on a grid cell, then steps back to the point asked
 * for: a few centimetres walked backwards). The hook's corner moves to where the end projects onto the leg before it,
 * which is on that clear leg, so the walk ends with at most a short side step instead of a step back.
 */
function unhooked(route: Route, boxes: Box[]): Route {
  const pts = [...route.points];
  const fix = (end: number, corner: number, before: number) => {
    const e = pts[end];
    const c = pts[corner];
    const b = pts[before];
    if (crow(c, e) >= HOOK_M) return;
    const dx = c[0] - b[0];
    const dz = c[1] - b[1];
    const len = Math.hypot(dx, dz);
    // Turned back on itself: the end lies behind the corner along the leg before it.
    const along = ((e[0] - b[0]) * dx + (e[1] - b[1]) * dz) / (len * len);
    if (len < 1e-6 || along >= 1 || along <= 0) return;
    const p: P2 = [b[0] + dx * along, b[1] + dz * along];
    if (sightClear(p, e, boxes, BODY_RADIUS - 0.05, 1)) pts[corner] = p;
  };
  if (pts.length >= 3) {
    fix(pts.length - 1, pts.length - 2, pts.length - 3);
    fix(0, 1, 2);
  }
  return pts.every((p, i) => p === route.points[i]) ? route : routeOf(pts);
}

/** The way from `p`'s desk to a spot, if it keeps to the floor's side and is not too long. */
export function toSpot(boxes: Box[], floor: FloorIndex, p: Person, spot: Spot): Route | null {
  const way = wayOf(boxes, `${p.id}>${spot.id}`, () => {
    const w = bestRoute(freeSpots(p, EXIT_SPOTS, boxes), [spot.approach], boxes);
    return w ? { route: unhooked(w.route, boxes), spot: w.spot } : null;
  });
  return way && routeFits(floor, spot.side, way.route) ? way.route : null;
}

/** The way from `p`'s desk to beside a colleague's desk, and where they stand there. */
export function toDesk(boxes: Box[], floor: FloorIndex, p: Person, host: Person): { route: Route; spot: P2 } | null {
  const way = wayOf(boxes, `${p.id}>desk:${host.id}`, () => {
    const w = bestRoute(freeSpots(p, EXIT_SPOTS, boxes), freeSpots(host, VISIT_SPOTS, boxes), boxes);
    return w ? { route: unhooked(w.route, boxes), spot: w.spot } : null;
  });
  const side = sideOf(floor, p.workstation.position[2]);
  return way && side && routeFits(floor, side, way.route) ? way : null;
}

/** One obstacle array per floor per roster: the route grid, the routes and the spots are cached on it. */
const boxMemo = new WeakMap<readonly Person[], Map<FloorIndex, Box[]>>();
export function floorBoxes(people: readonly Person[], departments: Department[], floor: FloorIndex): Box[] {
  let m = boxMemo.get(people);
  if (!m) { m = new Map(); boxMemo.set(people, m); }
  let b = m.get(floor);
  if (!b) { b = floorObstacles([...people], departments, floor); m.set(floor, b); }
  return b;
}
