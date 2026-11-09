/**
 * Geometry anchors shared by the scene, the camera rig, the nameplates and the links — ONE place
 * that knows where a seated worker's head / screen / seat sit relative to `workstation.position`
 * and the direction the chair faces (`rotationY`; local +z = forward, the desk is in front).
 */
import * as THREE from "three";
import type { AvatarLook, Department, Vec3, Worker } from "@/domain/types";

/** Anyone with a desk and a silhouette: digital worker or human colleague. */
type Placed = Pick<Worker, "workstation" | "look">;
type AtDesk = Pick<Worker, "workstation">;
import { floorOf, floorY } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { seatedHeadZ } from "./figureProfile";
import { blockedAt, closeupSpot, floorOfDepartment, fromSeat, MEETING_ROOM_BOX, monitorBox, sightClear, type Box, type P2, type Seated } from "./floorplan";

/** Local workstation layout (metres): the worker sits at the origin facing +z. */
export const WORKSTATION = {
  seatY: 0.5,
  desk: { z: 0.78, w: 1.5, d: 0.72, topY: 0.735, thickness: 0.05 },
  // final-look (polish Request 2, look-2 Request 4): 6 cm lower than 1.12, so from the default camera every hero face is
  // clear of its monitor down to the mouth; the frame's lower edge stands 9.5 cm over the desk (monitorStand follows).
  screen: { z: 0.965, y: 1.06, w: 0.62, h: 0.36 },
  keyboard: { z: 0.55, y: 0.765 },
  /** Close-up from the side, level with the desk: the face in profile AND the lit screen in one
   *  shot. (From in front of the desk the monitor's back filled the frame and hid the state colour.)
   *  On the left, so the arm raised for approval goes behind the head, not in front of it. */
  closeup: [-2.95, 1.5, 0.12] as Vec3,
  closeupTarget: [0, 1.12, 0.28] as Vec3,
} as const;

/** Seated head centre height by silhouette (matches avatarRig DIMS × scale). */
export const HEAD_Y: Record<AvatarLook["build"], number> = { a: 1.31, b: 1.26 };

/** Seated, the head leans this far forward of the chair's centre on the rigged model. Markers use `seatedHeadZ()` (figureProfile.ts), which knows which figure is drawn. */
export const SEATED_HEAD_Z = 0.29;

/** Local (seat-relative) → world, honouring the chair's yaw. */
export function toWorld(worker: AtDesk, local: Vec3): Vec3 {
  const [px, py, pz] = worker.workstation.position;
  const r = worker.workstation.rotationY;
  const c = Math.cos(r);
  const s = Math.sin(r);
  const [x, y, z] = local;
  return [px + x * c + z * s, py + y, pz - x * s + z * c];
}

export interface WorkerAnchor {
  head: Vec3;
  screen: Vec3;
  seat: Vec3;
  closeup: { position: Vec3; target: Vec3 };
}

export function workerAnchor(worker: Placed): WorkerAnchor {
  const head = toWorld(worker, [0, HEAD_Y[worker.look.build], seatedHeadZ()]);
  return {
    head,
    screen: toWorld(worker, [0, WORKSTATION.screen.y, WORKSTATION.screen.z]),
    seat: toWorld(worker, [0, WORKSTATION.seatY, 0]),
    closeup: { position: toWorld(worker, WORKSTATION.closeup), target: toWorld(worker, WORKSTATION.closeupTarget) },
  };
}

const INSET = 0.9;
const insideOffice = (p: Vec3) => Math.abs(p[0]) < OFFICE.width / 2 - INSET && Math.abs(p[2]) < OFFICE.depth / 2 - INSET;
const clampToOffice = (p: Vec3): Vec3 => [
  Math.max(-OFFICE.width / 2 + INSET, Math.min(OFFICE.width / 2 - INSET, p[0])),
  p[1],
  Math.max(-OFFICE.depth / 2 + INSET, Math.min(OFFICE.depth / 2 - INSET, p[2])),
];

export interface Pose { position: Vec3; target: Vec3 }

/** Over the shoulder onto the screen: for a video call, where the face on the monitor is the story. */
export function followPose(worker: AtDesk): Pose {
  const a = toWorld(worker, [-3.7, 2.25, -0.55]);
  const b = toWorld(worker, [3.7, 2.25, -0.55]);
  return { position: insideOffice(a) ? a : insideOffice(b) ? b : clampToOffice(a), target: toWorld(worker, [0, 1.12, 0.3]) };
}

/**
 * The walking surface of the floor a desk is on (levels.ts: a desk's height is its floor's; the same
 * rule as liveAnchor.personFloor). A shot's camera height is lifted by it as `toWorld` lifts its
 * target, so a shot on someone upstairs never stands at the ground floor's height, inside a slab.
 */
function deskFloorY(worker: AtDesk): number {
  return floorY(floorOf(worker.workstation.position[1] ?? 0));
}

/** Someone at work: their face and hands from a little further back than a close-up. */
export function workPose(worker: Seated & AtDesk, boxes: Box[], look?: readonly [number, number] | null): Pose {
  const [x, z] = closeupSpot(worker, boxes, 1.35, turnedTo(worker, look));
  return { position: [x, deskFloorY(worker) + 2.0, z], target: toWorld(worker, [0, 1.08, 0.28]) };
}

/** Which side of their chair someone is looking towards: the camera wants to be there. */
function turnedTo(worker: AtDesk, look: readonly [number, number] | null | undefined): 1 | -1 {
  if (!look) return 1;
  return localYawTo(worker, [look[0], 0, look[1]]) >= 0 ? 1 : -1;
}

/** A mid shot of one person at their desk: three-quarter from the front, on the side they are turned to. */
export function facePose(worker: Seated & AtDesk, boxes: Box[], look?: readonly [number, number] | null): Pose {
  const [x, z] = closeupSpot(worker, boxes, 1, turnedTo(worker, look));
  return { position: [x, deskFloorY(worker) + 1.46, z], target: toWorld(worker, [0, 1.12, 0.28]) };
}

/**
 * The nearest a camera that dwells on a digital worker stands to their head (m): a mid shot, never a face close-up (owner
 * 2026-11-09, final-look: no higher-quality model for now, so the cameras keep from dwelling on the procedural face; the
 * led-2 review's "mid" distance, where the uniform, its LEDs and the badge read and the face is a few pixels).
 */
export const DW_MID_M = 4.5;
/** closeupSpot's distance (floorplan FACE_DISTANCE_M 3 m, its nearest try 0.85 of it) scaled so that its nearest try clears DW_MID_M (with room for the drawn head's lean, liveAnchor). */
const DW_MID_SCALE = (DW_MID_M + 0.25) / (3 * 0.85);

/** A digital worker at their desk at mid distance (DW_MID_M): three-quarter from the front, from a standing eye, the uniform and the desk in shot. */
export function midPose(worker: Seated & AtDesk, boxes: Box[], look?: readonly [number, number] | null): Pose {
  const [x, z] = closeupSpot(worker, boxes, DW_MID_SCALE, turnedTo(worker, look));
  return { position: [x, deskFloorY(worker) + 2.1, z], target: toWorld(worker, [0, 1.0, 0.28]) };
}

/** A mid shot of someone standing away from their desk: from in front of them and to one side, `dist` away (a digital worker: DW_MID_M). */
export function standingFacePose(x: number, z: number, yaw: number, boxes: Box[], dist = 2.3): Pose {
  // The first four as ever; further round when a wall is too near for them at this distance (a mid shot near a side wall).
  const options = [0.85, -0.85, 1.25, -1.25, 0.45, -0.45, 0, 1.7, -1.7].map((a): P2 => [x + Math.sin(yaw + a) * dist, z + Math.cos(yaw + a) * dist]);
  const p = options.find((o) => insideOffice([o[0], 0, o[1]]) && !blockedAt(o[0], o[1], boxes, 0.35)) ?? options[0];
  const [cx, , cz] = clampToOffice([p[0], 0, p[1]]);
  return { position: [cx, dist > 3 ? 2.1 : 1.62, cz], target: [x, dist > 3 ? 1.25 : 1.42, z] };
}

/** Two people some way apart, both in frame: side-on to the line between them, far enough to hold both. */
export function linkPose(from: Placed, to: Placed): Pose {
  const a = workerAnchor(from).head;
  const b = workerAnchor(to).head;
  const mid: Vec3 = [(a[0] + b[0]) / 2, 1.5, (a[2] + b[2]) / 2];
  const dx = b[0] - a[0];
  const dz = b[2] - a[2];
  const len = Math.hypot(dx, dz) || 1;
  // Room to spare: someone may be standing beside either desk.
  const dist = Math.max(6.5, len * 1.2);
  const side = (s: 1 | -1): Vec3 => [mid[0] - (dz / len) * dist * s, 2.6, mid[2] + (dx / len) * dist * s];
  const p = side(1);
  const q = side(-1);
  // Prefer the side with room; otherwise whichever loses less to the walls.
  const position = insideOffice(p) ? p : insideOffice(q) ? q : (p[2] > q[2] ? clampToOffice(p) : clampToOffice(q));
  return { position, target: mid };
}

const TWO_SHOT_M = [3.9, 4.7, 3.3];
/** How far off side-on a two-shot may swing to find a clear view, in radians. */
const TWO_SHOT_SWING = [0, 0.35, -0.35, 0.7, -0.7];

/**
 * Two people, side-on to the line between them so both faces show: first from the side of `prefer`,
 * then the other, nearer or further back, whichever has a clear view of both.
 */
function twoShot(a: P2, b: P2, boxes: Box[], prefer: P2, height: number, looking: number, also: Box[] = [], accept: (p: P2) => boolean = () => true): Pose {
  const mid: P2 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const nx = -(b[1] - a[1]) / len;
  const nz = (b[0] - a[0]) / len;
  const first = nx * (prefer[0] - mid[0]) + nz * (prefer[1] - mid[1]) >= 0 ? 1 : -1;
  const options = TWO_SHOT_M.flatMap((d) => [first, -first].flatMap((side) => TWO_SHOT_SWING.map((w): P2 => {
    const x = nx * side;
    const z = nz * side;
    return [mid[0] + (x * Math.cos(w) - z * Math.sin(w)) * d, mid[1] + (x * Math.sin(w) + z * Math.cos(w)) * d];
  })));
  const usable = (p: P2) => insideOffice([p[0], 0, p[1]]) && !blockedAt(p[0], p[1], boxes, 0.35)
    && sightClear(p, a, also, 0.03, 1) && sightClear(p, b, also, 0.03, 1)
    && sightClear(p, a, boxes, 0.05, 0.6) && sightClear(p, b, boxes, 0.05, 0.6);
  const p = options.find((o) => usable(o) && accept(o)) ?? options.find(accept) ?? options.find(usable)
    ?? options.find((o) => insideOffice([o[0], 0, o[1]]) && !blockedAt(o[0], o[1], boxes, 0.1)) ?? options[0];
  const [x, , z] = clampToOffice([p[0], 0, p[1]]);
  return { position: [x, height, z], target: [mid[0], looking, mid[1]] };
}

/** How far a seated person can turn towards someone: chest and neck together, in radians. */
const HEAD_TURN = 1.55;

/** A visitor and the seated colleague: from where the colleague's turned head shows its face. */
export function talkPose(spot: readonly [number, number], host: Seated & Placed, boxes: Box[]): Pose {
  const front = fromSeat(host, 0, 3);
  const head = fromSeat(host, 0, SEATED_HEAD_Z);
  const turn = Math.max(-HEAD_TURN, Math.min(HEAD_TURN, localYawTo(host, [spot[0], 0, spot[1]])));
  const seesFace = (p: P2) => {
    const bearing = localYawTo(host, [p[0], 0, p[1]]);
    return Math.abs(Math.atan2(Math.sin(bearing - turn), Math.cos(bearing - turn))) < 1.45;
  };
  return twoShot([spot[0], spot[1]], head, boxes, front, 1.72, 1.24, [monitorBox(host)], seesFace);
}

/** Two people meeting in an aisle, side-on, from whichever side has the room. */
export function meetPose(a: readonly [number, number], b: readonly [number, number], boxes: Box[]): Pose {
  return twoShot([a[0], a[1]], [b[0], b[1]], boxes, [0, 0], 1.75, 1.3, [MEETING_ROOM_BOX]);
}

/** Following someone across the floor: ahead of them and to one side, so one sees them coming. */
export function trackPose(x: number, z: number, heading: number, side: 1 | -1): Pose {
  const fx = Math.sin(heading);
  const fz = Math.cos(heading);
  const position = clampToOffice([x + fx * 2.2 + fz * side * 5.2, 1.95, z + fz * 2.2 - fx * side * 5.2]);
  return { position, target: [x + fx * 0.5, 1.12, z + fz * 0.5] };
}

/** Whether a tracking camera there would be in, or looking through, the one tall room on the floor. */
export function trackBlocked(p: Pose, x: number, z: number): boolean {
  const cam: P2 = [p.position[0], p.position[2]];
  return blockedAt(cam[0], cam[1], [MEETING_ROOM_BOX], 0.5) || !sightClear(cam, [x, z], [MEETING_ROOM_BOX], 0.1, 1);
}

/** Someone asking for sign-off, seen from the front: their face, the document, what they look towards. */
export function approvalPose(side: readonly [number, number], look: readonly [number, number]): Pose {
  const dx = look[0] - side[0];
  const dz = look[1] - side[1];
  const len = Math.hypot(dx, dz) || 1;
  const a = Math.atan2(dx / len, dz / len) + 0.42;
  const position = clampToOffice([side[0] + Math.sin(a) * 3.6, 1.75, side[1] + Math.cos(a) * 3.6]);
  return { position, target: [side[0], 1.3, side[1]] };
}

/** Yaw in the worker's local frame (0 = forward/+z, positive towards +x) that faces a world point. */
export function localYawTo(worker: AtDesk, target: Vec3): number {
  const [px, , pz] = worker.workstation.position;
  const r = worker.workstation.rotationY;
  const dx = target[0] - px;
  const dz = target[2] - pz;
  // Inverse yaw rotation into the local frame.
  const lx = dx * Math.cos(r) - dz * Math.sin(r);
  const lz = dx * Math.sin(r) + dz * Math.cos(r);
  return Math.atan2(lx, lz);
}

/**
 * Zone bounds for `CameraControls.fitToBox`, on the department's floor (floorplan.floorOfDepartment,
 * the layout's one floor per department): from its walking surface to above the seated heads. The box
 * once stood on the ground floor for every department, so focusing Finance (floor 2) framed an empty
 * patch downstairs (ASK handoff R3-2; departmentFrame.test.ts).
 */
export function departmentBox(dept: Department): THREE.Box3 {
  const { x, z, w, d } = dept.zone;
  const y0 = floorY(floorOfDepartment(dept));
  return new THREE.Box3(
    new THREE.Vector3(x - w / 2, y0, z - d / 2),
    new THREE.Vector3(x + w / 2, y0 + 3.2, z + d / 2),
  );
}

/** Rigid transform of a workstation (seat origin, chair yaw) — for instanced furniture. */
export function workstationMatrix(worker: AtDesk): THREE.Matrix4 {
  const [x, y, z] = worker.workstation.position;
  const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), worker.workstation.rotationY);
  return new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), q, new THREE.Vector3(1, 1, 1));
}
