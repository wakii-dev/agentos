/**
 * The small vocabulary the plan's fixture lists are written in (building/plan.ts FIXTURES, building/zones.ts):
 * quarter turns, one fixture, and a lounge corner. Kept apart from plan.ts so the zone templates can use them
 * without the two files importing each other at run time (only types come back from plan.ts).
 */
import type { FloorIndex } from "@/engine/levels";
import type { Fixture, FixtureKind } from "./plan";

export const R0 = 0;
export const R90 = Math.PI / 2;
export const R180 = Math.PI;

export const fx = (floor: FloorIndex, kind: FixtureKind, x: number, z: number, ry = R0): Fixture => ({ kind, floor, x, z, ry });

/** A lounge corner: a sofa facing `ry`, two armchairs across a low table. */
export function lounge(floor: FloorIndex, x: number, z: number, ry = R0): Fixture[] {
  const c = Math.cos(ry);
  const s = Math.sin(ry);
  const at = (lx: number, lz: number): [number, number] => [x + lx * c + lz * s, z - lx * s + lz * c];
  const [tx, tz] = at(0, 1.25);
  const [ax, az] = at(-0.85, 2.35);
  const [bx, bz] = at(0.85, 2.35);
  return [fx(floor, "sofa", x, z, ry), fx(floor, "coffeeTable", tx, tz, ry), fx(floor, "armchair", ax, az, ry + R180), fx(floor, "armchair", bx, bz, ry + R180)];
}
