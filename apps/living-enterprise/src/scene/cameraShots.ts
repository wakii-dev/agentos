/**
 * Shots on one person, and the floor's obstacles for framing them: pure functions of the store
 * state (plus a memo of the obstacles), used by the rig (CameraRig.tsx) and the follow-workflow
 * mode (followCamera.ts). The default view no longer frames anything by itself (owner, round 2):
 * the camera moves on its own only in `follow-workflow`.
 */
import { floorOf, type FloorIndex } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import { DW_MID_M, facePose, midPose, standingFacePose, type Pose } from "./anchors";
import { poseNow, type WorkerPose } from "./encounters";
import { COLUMN_XY, floorObstacles, type Box } from "./floorplan";
import { personFloor } from "./liveAnchor";
import { isHuman, peopleOf, type Person } from "./people";
import { BOTTOM_INSET, MARGIN, PANEL_W, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM, WALK_DOCK_H } from "@/ui/shell/layout";

/** Obstacles for framing, kept per roster: the same array means route grids and the like stay cached. */
const obstacleMemo = new WeakMap<object, Box[]>();
export function obstaclesNow(s: Pick<AppState, "workers" | "humans" | "departments">): Box[] {
  const people = peopleOf(s);
  const hit = obstacleMemo.get(people);
  if (hit) return hit;
  const boxes = floorObstacles(people, s.departments);
  obstacleMemo.set(people, boxes);
  return boxes;
}

/**
 * Obstacles of one floor (three floors, Stage 6B): the desks and team furniture of the people who sit
 * on it. A building whose roster sits on one floor gets `obstaclesNow` itself, so its routes and
 * grids stay the same arrays (and the same cache entries) as before.
 */
const floorMemo = new WeakMap<object, Map<number, Box[]>>();
export function obstaclesOn(s: Pick<AppState, "workers" | "humans" | "departments">, floor: number): Box[] {
  const people = peopleOf(s);
  let byFloor = floorMemo.get(people);
  if (!byFloor) { byFloor = new Map(); floorMemo.set(people, byFloor); }
  const hit = byFloor.get(floor);
  if (hit) return hit;
  const here = people.filter((p) => floorOf(p.workstation.position[1] ?? 0) === floor);
  const boxes = here.length === people.length ? obstaclesNow(s) : floorObstacles(people, s.departments, floor as FloorIndex);
  byFloor.set(floor, boxes);
  return boxes;
}

export const isAway = (w: Person, pose: WorkerPose) => Math.hypot(pose.x - w.workstation.position[0], pose.z - w.workstation.position[2]) > 0.3;

export function standingBodies(s: AppState, except: string, floor: number | null = null): Box[] {
  const out: Box[] = [];
  for (const p of peopleOf(s)) {
    if (p.id === except) continue;
    if (floor !== null && floorOf(p.workstation.position[1] ?? 0) !== floor) continue;
    const pose = poseNow(s, p.id);
    if (pose && isAway(p, pose)) out.push({ x: pose.x, z: pose.z, hx: 0.3, hz: 0.3, yaw: 0 });
  }
  return out;
}

/** Where to look at one person right now: at the desk, or wherever they have walked to. A digital worker at mid distance (anchors DW_MID_M), never a face close-up. */
export function closeupOf(w: Person, s: AppState): Pose {
  const pose = poseNow(s, w.id);
  // Anyone standing about counts as furniture here: a body in front of the lens is what we are avoiding.
  const { floor, floorY: y0 } = personFloor(w);
  const boxes = [...obstaclesOn(s, floor), ...standingBodies(s, w.id, floor)];
  const digital = !isHuman(w);
  if (pose && isAway(w, pose)) return raised(standingFacePose(pose.x, pose.z, pose.yaw, boxes, digital ? DW_MID_M + 0.35 : undefined), y0);
  return digital ? midPose(w, boxes, pose?.look) : facePose(w, boxes, pose?.look);
}

/** The stage camera's vertical field of view, degrees (Office3D's Canvas). */
export const STAGE_FOV_DEG = 48;
/** With the floating panel open the view shifts this far (px) so the subject moves left, clear of it (CameraRigFraming). */
export const PANEL_SHIFT = 200;
/**
 * A name tag sits centred over its head and may be nudged up to 150 px clear of the chrome
 * (NameplateProjector): the head keeps this far inside the sides, so the widest tag (260 px) needs a
 * nudge of at most 130 - 12 = 118 px.
 */
export const TAG_SIDE_PX = 12;
/** A name tag stands over its head: the head keeps this far below the top of the safe area. */
const TAG_ABOVE_PX = 56;
/** The viewport the stage is designed at, used when there is no window (tests, SSR). */
const DESIGN_W = 1440;
const DESIGN_H = 900;

/** Screen rect in px, from the stage's top-left. */
export interface PxRect { l: number; t: number; r: number; b: number }
/** The stage camera as the viewer sees it: lens, viewport, the panel's view shift, and the area no floating UI covers. */
export interface Lens { fovDeg: number; width: number; height: number; shiftPx: number; safe: PxRect }

/**
 * The stage's lens and safe area for a viewport. The safe area leaves out the nav rail on the left,
 * the header + KPI + pods band on top, the timeline with the walk dock on it at the bottom, and the
 * floating panel on the right when it is open. Sizes come from the shell's one layout source
 * (ui/shell/layout.ts); the bottom assumes the timeline shows (the larger inset).
 */
export function stageLens(width: number, height: number, panelOpen: boolean): Lens {
  return {
    fovDeg: STAGE_FOV_DEG, width, height, shiftPx: panelOpen ? PANEL_SHIFT : 0,
    safe: { l: MARGIN + RAIL_W, t: TOP_BAND_BOTTOM + PODS_BAND_H, r: width - MARGIN - (panelOpen ? PANEL_W : 0), b: height - BOTTOM_INSET - WALK_DOCK_H },
  };
}

/** The lens right now: the window's size (the stage is full-bleed) and whether the panel is open. */
export function liveLens(s: Pick<AppState, "panelOpen">): Lens {
  const ok = typeof window !== "undefined" && window.innerWidth > 0 && window.innerHeight > 0;
  return stageLens(ok ? window.innerWidth : DESIGN_W, ok ? window.innerHeight : DESIGN_H, s.panelOpen);
}

/** Screen px of world point `p` for a camera at `pose.position` looking at `pose.target` (up +y); null behind the lens. */
export function screenOf(lens: Lens, pose: Pose, p: readonly number[]): [number, number] | null {
  const [cx, cy, cz] = pose.position;
  let fx = pose.target[0] - cx, fy = pose.target[1] - cy, fz = pose.target[2] - cz;
  const fl = Math.hypot(fx, fy, fz) || 1;
  fx /= fl; fy /= fl; fz /= fl;
  // right = forward × up(0,1,0); up' = right × forward.
  let rx = -fz, rz = fx;
  const rl = Math.hypot(rx, rz) || 1;
  rx /= rl; rz /= rl;
  const ux = -rz * fy, uy = rz * fx - rx * fz, uz = rx * fy;
  const dx = p[0] - cx, dy = p[1] - cy, dz = p[2] - cz;
  const depth = dx * fx + dy * fy + dz * fz;
  if (depth <= 0.05) return null;
  const tanV = Math.tan((lens.fovDeg * Math.PI) / 360);
  const nx = (dx * rx + dz * rz) / (depth * tanV * (lens.width / lens.height));
  const ny = (dx * ux + dy * uy + dz * uz) / (depth * tanV);
  return [(nx * 0.5 + 0.5) * lens.width - lens.shiftPx, (0.5 - ny * 0.5) * lens.height];
}

/** A head the viewer can read: on screen inside the safe area, with room for its name tag over it. */
export function framesHead(lens: Lens, pose: Pose, head: readonly number[]): boolean {
  const at = screenOf(lens, pose, head);
  if (!at) return false;
  const { l, t, r, b } = lens.safe;
  return at[0] >= l + TAG_SIDE_PX && at[0] <= r - TAG_SIDE_PX && at[1] >= t + TAG_ABOVE_PX && at[1] <= b;
}

/** A pose placed over the ground floor, lifted onto the floor at height `y` (anchors' standing poses are over y 0). */
export function raised(p: Pose, y: number): Pose {
  if (!y) return p;
  return { position: [p.position[0], p.position[1] + y, p.position[2]], target: [p.target[0], p.target[1] + y, p.target[2]] };
}

/** A column's half width (m) as the shots see it, with a little room either side. */
const COLUMN_HALF_M = 0.36;

/**
 * Does a column stand across the action: nearer the lens than the furthest of `ends` (the two people of a handoff and
 * the packet's route between them), and on the screen between the leftmost and the rightmost of them? Then the beat is
 * a pillar with two people at its sides and the work passing behind it (final-fix review, intro 04: a pillar centre
 * frame, a progress bar drawn on it). The columns stand at the same plan spots on every floor (floorplan COLUMN_XY).
 * Pure; the shots prefer a spot where this is false (followCamera pairShot).
 */
export function columnAcross(lens: Lens, pose: Pose, ends: readonly (readonly number[])[], base: number): boolean {
  const xs: number[] = [];
  let far = 0;
  const [cx, , cz] = pose.position;
  for (const e of ends) {
    const at = screenOf(lens, pose, e);
    if (!at) continue;
    xs.push(at[0]);
    far = Math.max(far, Math.hypot(e[0] - cx, e[2] - cz));
  }
  if (xs.length < 2) return false;
  const lo = Math.min(...xs);
  const hi = Math.max(...xs);
  const tanV = Math.tan((lens.fovDeg * Math.PI) / 360);
  for (const [x, z] of COLUMN_XY) {
    const d = Math.hypot(x - cx, z - cz);
    if (d >= far - 0.3) continue;
    const at = screenOf(lens, pose, [x, base + 1.4, z]);
    if (!at) continue;
    const half = (COLUMN_HALF_M * lens.height) / (2 * Math.max(0.1, d) * tanV);
    if (at[0] + half > lo && at[0] - half < hi) return true;
  }
  return false;
}
