/**
 * The fixed parts of the intro tour's camera (src/scene/intro/tour.ts plans the rest from the mission):
 * the opening on the tower over the city at dusk, the approach until the office band and its signs fill
 * the frame, and the dive through the ground floor's entrance; the atrium column the camera rises
 * through; the gates in the front wall it leaves and re-enters by; the section of all floors it pulls
 * back to; and the overview it settles on (the orbit rig's default pose, so the rig takes over at rest).
 *
 * Owner bar (2026-11-08): the first frame is already the tower in warm light over the city, small title;
 * the sweep from outside to the lobby has no cut. The look lane holds the intro at 9.2 s (outside, the
 * ground floor still in its curtain wall) and at 12.4 s (inside): e2e/look.spec.ts.
 */
import type { Vec3 } from "@/domain/types";
import { CEILING_CLEAR, floorY, type FloorIndex } from "@/engine/levels";
import { PRESET_POSE } from "@/engine/presets";
import { STAGE_FOV_DEG } from "./cameraShots";
import { ATRIUM, FLIGHTS, FLIGHT_W, HALF_D, HALF_W, LIFT, atriumOpening } from "./building/plan";

/** Half-width of the gap in the front facade's fins the camera flies through (IntroExterior leaves it free). */
export const ENTRY_CLEAR = 4;

/** One camera key: where it is, what it looks at, the lens (vertical FOV, degrees). */
export interface CamKey {
  t: number;
  pos: Vec3;
  tgt: Vec3;
  fov: number;
  /** Arrive and leave at rest. */
  rest?: boolean;
  /** The camera's velocity through the key (a shot's steady push); its aim and lens are then still. */
  vel?: Vec3;
}

/** The camera is inside the ground floor from here on (tour seconds). */
export const ENTRANCE_T = 11.3;

/** The lobby's frame (see below): where the camera stands, a point on its aim, and the lens. */
export const LOBBY_EYE: Vec3 = [-1.6, 2.2, 11];
export const LOBBY_AIM: Vec3 = [-1.96, 0.72, 3.01];
export const LOBBY_FOV = 38;

export const EXTERIOR_KEYS: readonly CamKey[] = [
  // The HQ over the river and the city at dusk, the whole tower in frame: held while the scene warms up.
  // The whole tower, ground to spire (125 m), inside the picture between the letterbox bars.
  // Turned further to the front than it was (from -33° to -22° off the facade), so the sign band faces the viewer from the first frame.
  { t: 0, pos: [-100, 64, 248], tgt: [2, 60, 0], fov: 40, rest: true },
  { t: 4.2, pos: [-66, 46, 176], tgt: [0, 21, 0], fov: 36 },
  // The office band and its signs fill the frame before the camera dives to the entrance: the logos at the middle of the picture
  // at 70-90 m, about 400 px wide each (review, intro 01: "the logos clearly visible").
  { t: 7.4, pos: [-20, 19, 84], tgt: [0, 15, 0], fov: 38 },
  { t: 9.0, pos: [3, 7.2, 50], tgt: [0, 5.6, 0], fov: 44 },
  // Low and level through the entrance gap (under floor 1's curtain wall, between the fins), then inside, the "step into the
  // office" shot (review, intro 02: a sofa, a table and a plant filled the centre, the top third was ceiling, the right quarter the
  // lift). Past the display tables, left of the lounge island under the atrium and right of the stair, a little over a standing eye,
  // looking 10.5° down along the gap to the showroom and the company's name on the back wall, on a long lens: grid search of position
  // x aim x lens, scored on the track itself (tour.ts LOOK_BACK), with the name's sight line clear, little ceiling and the stair
  // and the lift bands at the edges (intro/tour.test "the lobby beat", intro/framing.test "the lobby's frame").
  { t: 10.3, pos: [-0.8, 2.6, 27], tgt: [-0.4, 1.4, -2], fov: 46 },
  { t: ENTRANCE_T, pos: [LOBBY_EYE[0], LOBBY_EYE[1], LOBBY_EYE[2]], tgt: [LOBBY_AIM[0], LOBBY_AIM[1], LOBBY_AIM[2]], fov: LOBBY_FOV },
];

/**
 * The column the camera rises through: inside the atrium (open through floors 1 and 2), between the
 * stair's upper flight and the atrium's far edge (the glass lift stands beside it).
 */
const STAIR_EDGE = Math.max(...FLIGHTS.map((f) => f.x + FLIGHT_W / 2));
export const RISE_X = (STAIR_EDGE + Math.min(ATRIUM.maxX, LIFT.minX)) / 2;
export const RISE_Z = (ATRIUM.minZ + ATRIUM.maxZ) / 2;

/** Eye height of the glide through a working floor (a standing person's eyes). */
export const EYE_M = 1.7;
/** Height over the floor at which the camera passes over things: desks, sofas, plants (foliage to 2.4 m), a balustrade. */
export const PASS_M = 2.8;

/** In the atrium column at height `y`. */
export const shaftAt = (y: number): Vec3 => [RISE_X, y, RISE_Z];

/** Where one leaves the atrium column onto a floor: just behind the opening's back edge (floor 0 has none). */
export function shaftExit(floor: FloorIndex): Vec3 {
  const o = atriumOpening(floor);
  return [RISE_X, floorY(floor) + PASS_M, (o ? o.minZ : ATRIUM.minZ) - 1.25];
}

/**
 * The front wall's panes (building/shell.ts `glassRun`: a mullion every 48/21 m on the upper floors; on the
 * ground floor the entrance gap, |x| < 2.4, and a mullion every 2.4 m either side of it). The camera crosses
 * the front only through the middle of a pane: the one nearest `x`.
 */
export const ENTRANCE_HALF = 2.4;
const UPPER_PANE = (2 * HALF_W) / Math.round((2 * HALF_W) / 2.3);
const GROUND_PANE = (HALF_W - ENTRANCE_HALF) / Math.round((HALF_W - ENTRANCE_HALF) / 2.3);
export function gateX(floor: FloorIndex, x: number): number {
  if (floor > 0) {
    const i = Math.max(0, Math.min(Math.round((2 * HALF_W) / UPPER_PANE) - 1, Math.round((x + HALF_W) / UPPER_PANE - 0.5)));
    return -HALF_W + (i + 0.5) * UPPER_PANE;
  }
  if (Math.abs(x) < ENTRANCE_HALF + GROUND_PANE / 2) return 0;
  const n = Math.round((HALF_W - ENTRANCE_HALF) / GROUND_PANE);
  const i = Math.max(0, Math.min(n - 1, Math.round((Math.abs(x) - ENTRANCE_HALF) / GROUND_PANE - 0.5)));
  return Math.sign(x) * (ENTRANCE_HALF + (i + 0.5) * GROUND_PANE);
}
/** Half-width of the strip of a pane the camera may cross (the entrance gap is wider). */
export function gateHalf(floor: FloorIndex, x: number): number {
  return floor === 0 && gateX(0, x) === 0 ? ENTRANCE_HALF - 0.45 : 0.5;
}
const GATE_H = Math.min(PASS_M, CEILING_CLEAR - 1.1);
/** Inside and outside the front wall at the pane nearest `x` on a floor. */
export function gateInside(floor: FloorIndex, x = 0): Vec3 {
  return [gateX(floor, x), floorY(floor) + GATE_H, HALF_D - 1.6];
}
export function gateOutside(floor: FloorIndex, x = 0): Vec3 {
  return [gateX(floor, x), floorY(floor) + GATE_H, HALF_D + 3.2];
}

/**
 * All three floors at work, from in front of the building: the front wall steps aside for a camera
 * outside it (building/Storey.tsx), so every floor reads like a cut-away. At the top floor's eye height
 * and well back, looking down a little with a long lens: the picture runs from under the roof's front edge
 * (film review: above it, a dark band of nothing under the letterbox bar) to the ground floor's front; the top
 * floor is seen to its back wall, the one below nearly so, the ground floor's front. Within the distance
 * at which the intro's outside-only band stays hidden once the camera has been inside (IntroExterior
 * REARM_M).
 */
export const SECTION_KEY = { pos: [0, floorY(2) + 1.6, 46] as Vec3, tgt: [0, 4.1, -2] as Vec3, fov: 33 };

/** The overview the tour settles on: the orbit rig's default pose and lens. */
const OVERVIEW = PRESET_POSE["executive-overview"];
export const OVERVIEW_KEY = { pos: OVERVIEW.position, tgt: OVERVIEW.target, fov: STAGE_FOV_DEG };
