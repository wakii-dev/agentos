/**
 * Where the ceiling's lights hang, per floor (Stage 6B, three floors), laid out from the plate and the
 * building plan instead of fixed numbers: a regular grid of linear strips over the whole floor (an
 * open-plan office lit evenly, wherever the pods of that floor stand), clear of the atrium where the
 * slab above is open, of the lift shaft, and of the meeting room's own pendant on floor 2. The four warm
 * point lights (the forward renderer's budget) sit on the column lines between the pod rows; the
 * lighting rig hangs them under the ceiling of the floor in view. Pure data, no three.js.
 */
import { MEETING_ROOM, OFFICE } from "@/engine/presets";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { POD_COLUMNS_X, POD_ROWS_Z, SEAT_PITCH_Z } from "@/demo/layout";
import type { P2 } from "./floorplan";
import { ATRIUM, LIFT, rectContains } from "./building/plan";

/** A desk's centre sits this far ahead of its chair (floorplan.floorObstacles). */
const DESK_AHEAD_M = 0.78;
/** Strips keep this far inside the walls. */
const WALL_INSET_M = 1.6;
/** Grid pitch: across (strip length + a gap) and front to back. */
const PITCH_X = 5;
const PITCH_Z = 3;

const rows = Object.values(POD_ROWS_Z).sort((a, b) => a - b);
const half = { w: OFFICE.width / 2 - WALL_INSET_M, d: OFFICE.depth / 2 - WALL_INSET_M };
const overRoom = ([x, z]: P2) => Math.abs(x - MEETING_ROOM.x) < MEETING_ROOM.w / 2 + 0.5 && Math.abs(z - MEETING_ROOM.z) < MEETING_ROOM.d / 2 + 1;

/** A strip's length, along x (OfficeBuilding draws them). */
export const CEILING_STRIP_LEN = 3.6;

const grid = (lo: number, hi: number, step: number) => { const out: number[] = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(3)); return out; };

/** Centres of the linear ceiling strips of one floor, plan view [x, z]. */
export function ceilingStrips(floor: FloorIndex): P2[] {
  // The slab above floors 0 and 1 is open over the atrium; floor 2's roof has a skylight there instead.
  return grid(-half.w + CEILING_STRIP_LEN / 2, half.w - CEILING_STRIP_LEN / 2, PITCH_X).flatMap((x) => grid(-half.d, half.d, PITCH_Z).map((z): P2 => [x, z]))
    .filter(([x, z]) => !rectContains(ATRIUM, x, z, 1.9) && !rectContains(LIFT, x, z, 1.9) && !(floor === 2 && overRoom([x, z])));
}

/** Every floor's strips (the lighting rig and the building read them per floor). */
export const CEILING_STRIPS_BY_FLOOR: Readonly<Record<FloorIndex, readonly P2[]>> = Object.fromEntries(FLOORS.map((f) => [f, ceilingStrips(f)])) as Record<FloorIndex, P2[]>;

/** Ground floor's strips (older readers). */
export const CEILING_STRIPS: readonly P2[] = CEILING_STRIPS_BY_FLOOR[0];

/** The four warm point lights: between the outer and inner pod columns, either side, between the pod rows. Same on every floor. */
export const CEILING_POINT_LIGHTS: readonly P2[] = (() => {
  const cols = [...POD_COLUMNS_X].sort((a, b) => a - b);
  const left = (cols[0] + cols[1]) / 2;
  const right = (cols[cols.length - 2] + cols[cols.length - 1]) / 2;
  const centre = (r: number) => r - SEAT_PITCH_Z + DESK_AHEAD_M;
  const zs = [(centre(rows[0]) + centre(rows[1])) / 2, (centre(rows[1]) + centre(rows[rows.length - 1])) / 2];
  return zs.flatMap((z) => [[left, z], [right, z]] as P2[]);
})();
