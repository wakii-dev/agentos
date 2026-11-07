/**
 * Can the camera see a person's head? The floor's tall things, columns and plants, hide what stands
 * behind them, and a marker drawn for a hidden person (emblem, halo, name tag, speech bubble) is a
 * sprite with no owner. Plan view plus a height: a column reaches the ceiling, a plant's foliage
 * stops at about 2.4 m, so a camera looking down from above it still sees the head. Glass and
 * furniture are see-through or low and are not counted. Pure; the camera rig uses the same test to
 * refuse a two-shot that would put a column in front of either end.
 */
import { OFFICE } from "@/engine/presets";
import { COLUMN_XY, PLANT_SPOTS, type Box } from "./floorplan";

export interface TallBox extends Box { h: number }

/** Columns (0.55 m square, to the ceiling) and plants (foliage to 2.4 m), as axis-aligned plan boxes. */
export const TALL_BOXES: TallBox[] = [
  ...COLUMN_XY.map(([x, z]): TallBox => ({ x, z, hx: 0.3, hz: 0.3, yaw: 0, h: OFFICE.wallHeight })),
  ...PLANT_SPOTS.map(([x, , z]): TallBox => ({ x, z, hx: 0.4, hz: 0.4, yaw: 0, h: 2.4 })),
];

/** The last stretch of the line is the person themself: a column they sit against does not hide them. */
const UNTIL = 0.96;

export type P3 = readonly [number, number, number];

/** Where (0..until) the segment a→b enters an axis-aligned box in plan, or null when it misses (slab method). */
function entry(a: P3, b: P3, box: Box, until: number): number | null {
  let t0 = 0;
  let t1 = until;
  for (const axis of [0, 2] as const) {
    const o = a[axis];
    const d = b[axis] - a[axis];
    const lo = axis === 0 ? box.x - box.hx : box.z - box.hz;
    const hi = axis === 0 ? box.x + box.hx : box.z + box.hz;
    if (Math.abs(d) < 1e-9) {
      if (o < lo || o > hi) return null;
      continue;
    }
    const tA = (lo - o) / d;
    const tB = (hi - o) / d;
    t0 = Math.max(t0, Math.min(tA, tB));
    t1 = Math.min(t1, Math.max(tA, tB));
    if (t0 > t1) return null;
  }
  return t0;
}

/** True when a column or a plant stands on the line from the camera to the head, at the height the line passes it. */
export function headHidden(camera: P3, head: P3, boxes: TallBox[] = TALL_BOXES): boolean {
  for (const b of boxes) {
    const t = entry(camera, head, b, UNTIL);
    if (t === null) continue;
    const yAt = camera[1] + (head[1] - camera[1]) * t;
    if (yAt < b.h) return true;
  }
  return false;
}
