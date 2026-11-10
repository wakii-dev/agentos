/**
 * Two checks on a shot of one person at their desk (final-fix review, intro 05 "show the action"): pure functions of
 * the pose, used by the front shot (followCamera.ts frontShot) to prefer a spot where both hold.
 *
 *   workHidden     the person's work (the page in their hands, the keyboard) is behind their own monitor from the lens.
 *                  From in front of the desk the camera looks over the screen at the face, and the hands, the page and
 *                  the pen went behind it: the approver read as somebody typing.
 *   stripAcrossFace the status strip on the back of a monitor further off (HoloStatus.tsx) crosses the subject's face on
 *                  screen. A bright 42 cm line at mouth height behind a head reads as a stick through the face (the
 *                  "pencil" of the same review).
 */
import { WORKSTATION, toWorld, type Pose } from "./anchors";
import { screenOf, type Lens } from "./cameraShots";
import { monitorBox, type Seated } from "./floorplan";

type Vec3 = [number, number, number];

/** Where the hands do their work, seat-local: the page held over the keyboard, and the keys either side of it. */
export const WORK_POINTS: readonly Vec3[] = [[0, 0.95, 0.58], [-0.14, 0.86, 0.52], [0.14, 0.86, 0.52]];
/** The monitor's top edge over the floor (its frame is 2.5 cm round the screen; Workstation.tsx). */
const MONITOR_TOP_M = WORKSTATION.screen.y + WORKSTATION.screen.h / 2 + 0.025;
/** The status strip on the monitor's back, seat-local (HoloStatus.tsx: 0.42 m wide, low on the back). */
const STRIP_HALF_M = 0.21;
const STRIP_Y = WORKSTATION.screen.y - WORKSTATION.screen.h * 0.32;
const STRIP_Z = WORKSTATION.screen.z + 0.04;
/** A head's half size on screen relative to its distance: 0.11 m across, with a little room round it. */
const FACE_HALF_M = 0.13;

/** Is a point inside a box on the floor (plan only), grown by `pad`? */
function inBox(x: number, z: number, b: ReturnType<typeof monitorBox>, pad: number): boolean {
  const dx = x - b.x;
  const dz = z - b.z;
  const c = Math.cos(b.yaw);
  const s = Math.sin(b.yaw);
  const lx = dx * c - dz * s;
  const lz = dx * s + dz * c;
  return Math.abs(lx) <= b.hx + pad && Math.abs(lz) <= b.hz + pad;
}

/** Does the line from the lens to `p` pass through the person's own monitor (in plan inside it, below its top edge)? */
function behindMonitor(camera: readonly number[], p: Vec3, person: Seated): boolean {
  const box = monitorBox(person);
  const top = (person.workstation.position[1] ?? 0) + MONITOR_TOP_M;
  const steps = 40;
  for (let i = 1; i < steps; i++) {
    const u = i / steps;
    const x = p[0] + (camera[0] - p[0]) * u;
    const y = p[1] + (camera[1] - p[1]) * u;
    const z = p[2] + (camera[2] - p[2]) * u;
    if (y > top + 0.01) return false;
    if (inBox(x, z, box, 0.02)) return true;
  }
  return false;
}

/** The person's work is hidden by their own monitor: any of the work points is behind it from the lens. */
export function workHidden(pose: Pose, person: Seated): boolean {
  return WORK_POINTS.some((p) => behindMonitor(pose.position, toWorld(person, p), person));
}

/** Do two screen segments cross a rectangle (the strip's line against the face's box)? */
function segmentHitsRect(a: [number, number], b: [number, number], l: number, t: number, r: number, bt: number): boolean {
  const steps = 24;
  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    const x = a[0] + (b[0] - a[0]) * u;
    const y = a[1] + (b[1] - a[1]) * u;
    if (x >= l && x <= r && y >= t && y <= bt) return true;
  }
  return false;
}

/**
 * Does the status strip of anyone else's monitor (`others`, the people seated on the floor) cross the face at `head` on
 * screen, from further off than the head? Only strips behind the face count: one in front hides it, which the
 * sight-line checks already reject.
 */
export function stripAcrossFace(lens: Lens, pose: Pose, head: readonly number[], others: readonly Seated[]): boolean {
  const at = screenOf(lens, pose, head);
  if (!at) return false;
  const [cx, cy, cz] = pose.position;
  const headDist = Math.hypot(head[0] - cx, head[1] - cy, head[2] - cz);
  const tanV = Math.tan((lens.fovDeg * Math.PI) / 360);
  const half = (FACE_HALF_M * lens.height) / (2 * Math.max(0.1, headDist) * tanV);
  for (const o of others) {
    const l = toWorld(o, [-STRIP_HALF_M, STRIP_Y, STRIP_Z]);
    const r = toWorld(o, [STRIP_HALF_M, STRIP_Y, STRIP_Z]);
    const mid = [(l[0] + r[0]) / 2, (l[1] + r[1]) / 2, (l[2] + r[2]) / 2];
    if (Math.hypot(mid[0] - cx, mid[1] - cy, mid[2] - cz) <= headDist) continue;
    // A strip on a monitor facing away from the lens is hidden by the monitor itself: only backs turned to the lens count.
    const yaw = o.workstation.rotationY;
    const back: [number, number] = [Math.sin(yaw), Math.cos(yaw)];
    if ((cx - mid[0]) * back[0] + (cz - mid[2]) * back[1] <= 0) continue;
    const a = screenOf(lens, pose, l);
    const b = screenOf(lens, pose, r);
    if (!a || !b) continue;
    if (segmentHitsRect(a, b, at[0] - half, at[1] - half, at[0] + half, at[1] + half)) return true;
  }
  return false;
}
