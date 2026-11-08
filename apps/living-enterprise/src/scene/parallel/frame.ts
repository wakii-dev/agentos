/**
 * The camera of "Hai tương lai" (spec R-26: each camera frames the department being tried). Both halves use
 * one pose, so the two worlds read side by side: the department's people and the extra desks of the simulated
 * team, from above and behind, at the distance where the whole group fits a half-width
 * frame, under the split HUD. Fitted on the box's corners in the camera's own axes (tighter than a
 * bounding sphere). Pure.
 */
import * as THREE from "three";
import type { FloorRect } from "@/engine/levels";
import type { Pose } from "../anchors";
import type { SplitTeam } from "./team";

/**
 * The view of both halves: from the back of the department's floor, high (polar 0.7 rad), turned 0.45 rad off
 * the axis like a department focus (CameraRig ZONE_VIEW). Looking towards the front of the floor, the other pods
 * (behind the department from the entrance's side) stay out of the frame, so each half draws its own team and
 * little else: 233 draw calls for both halves on Finance, against 315 from the entrance's side (R-30, 300).
 */
export const SPLIT_VIEW = { azimuth: Math.PI + 0.45, polar: 0.7 } as const;
/**
 * Where the group may sit in each half, in normalised device y (−1 bottom … 1 top): under the split HUD (each
 * half's card at the top, ui/forecast/SplitHalf.tsx) and above the command pill.
 */
export const SPLIT_BAND = { lo: -0.8, hi: 0.3 } as const;
/** Breathing room round the group, as a share of the fitted distance. */
const PAD = 1.12;
/** Never closer than this: one desk alone is still seen in its room. */
const MIN_DISTANCE_M = 7;
/** A seat's workstation: chair behind, desk in front, a seated head's height. */
const SEAT_BOX = { x: 0.9, back: 0.6, front: 1.3, top: 1.6 };

const _corner = new THREE.Vector3();

/** World box round every member's and every extra desk's workstation. */
export function splitBox(team: Pick<SplitTeam, "members" | "seats" | "y">): THREE.Box3 | null {
  const all = [...team.members, ...team.seats];
  if (all.length === 0) return null;
  const box = new THREE.Box3();
  for (const p of all) {
    box.expandByPoint(_corner.set(p.x - SEAT_BOX.x, team.y, p.z - SEAT_BOX.back));
    box.expandByPoint(_corner.set(p.x + SEAT_BOX.x, team.y + SEAT_BOX.top, p.z + SEAT_BOX.front));
  }
  return box;
}

/** The pose that fits `box` in a frame of `aspect` (width / height) at vertical field of view `fovDeg`. */
export function fitPose(box: THREE.Box3, aspect: number, fovDeg: number, azimuth: number = SPLIT_VIEW.azimuth): Pose {
  const target = box.getCenter(new THREE.Vector3());
  const a = azimuth;
  const p = SPLIT_VIEW.polar;
  const back = new THREE.Vector3(Math.sin(p) * Math.sin(a), Math.cos(p), Math.sin(p) * Math.cos(a));
  const right = new THREE.Vector3(0, 1, 0).cross(back).normalize();
  const up = back.clone().cross(right).normalize();
  const tanFull = Math.tan(THREE.MathUtils.degToRad(fovDeg) / 2);
  const tanH = tanFull * aspect;
  // Fit the band's height, then lift the camera so the group sits in the band (its centre at the band's middle).
  const tanV = tanFull * ((SPLIT_BAND.hi - SPLIT_BAND.lo) / 2);
  const mid = (SPLIT_BAND.hi + SPLIT_BAND.lo) / 2;
  let d = MIN_DISTANCE_M;
  for (let i = 0; i < 8; i++) {
    _corner.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(target);
    const along = _corner.dot(back);
    // The corner is in frame when |x| ≤ tanH · depth and |y| ≤ tanV · depth, depth = d − along.
    d = Math.max(d, Math.abs(_corner.dot(right)) / tanH + along, Math.abs(_corner.dot(up)) / tanV + along);
  }
  d *= PAD;
  target.addScaledVector(up, -mid * d * tanFull);
  const pos = target.clone().addScaledVector(back, d);
  return { position: [pos.x, pos.y, pos.z], target: [target.x, target.y, target.z] };
}

/**
 * The split pose for the team, or null when there is nobody to frame. From the back of the floor while the camera
 * stays over it (`inside`, the floor's walls in plan); a team at the back wall is seen from the entrance's side.
 */
export function splitPose(team: Pick<SplitTeam, "members" | "seats" | "y">, aspect: number, fovDeg: number, inside?: FloorRect): Pose | null {
  const box = splitBox(team);
  if (!box) return null;
  const pose = fitPose(box, aspect, fovDeg);
  const [x, , z] = pose.position;
  if (!inside || (x >= inside.minX && x <= inside.maxX && z >= inside.minZ && z <= inside.maxZ)) return pose;
  return fitPose(box, aspect, fovDeg, SPLIT_VIEW.azimuth - Math.PI);
}
