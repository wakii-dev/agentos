/**
 * Shots on one person, and the floor's obstacles for framing them: pure functions of the store
 * state (plus a memo of the obstacles), used by the rig (CameraRig.tsx) and the follow-workflow
 * mode (followCamera.ts). The default view no longer frames anything by itself (owner, round 2):
 * the camera moves on its own only in `follow-workflow`.
 */
import { floorOf, type FloorIndex } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import { facePose, standingFacePose, type Pose } from "./anchors";
import { poseNow, type WorkerPose } from "./encounters";
import { floorObstacles, type Box } from "./floorplan";
import { peopleOf, type Person } from "./people";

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

/** Where to look at one person right now: at the desk, or wherever they have walked to. */
export function closeupOf(w: Person, s: AppState): Pose {
  const pose = poseNow(s, w.id);
  // Anyone standing about counts as furniture here: a body in front of the lens is what we are avoiding.
  const floor = floorOf(w.workstation.position[1] ?? 0);
  const boxes = [...obstaclesOn(s, floor), ...standingBodies(s, w.id, floor)];
  if (pose && isAway(w, pose)) return raised(standingFacePose(pose.x, pose.z, pose.yaw, boxes), w.workstation.position[1] ?? 0);
  return facePose(w, boxes, pose?.look);
}

/** A pose placed over the ground floor, lifted onto the floor at height `y` (anchors' standing poses are over y 0). */
export function raised(p: Pose, y: number): Pose {
  if (!y) return p;
  return { position: [p.position[0], p.position[1] + y, p.position[2]], target: [p.target[0], p.target[1] + y, p.target[2]] };
}
