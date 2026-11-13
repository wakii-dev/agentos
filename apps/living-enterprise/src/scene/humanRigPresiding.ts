/**
 * Seated at the head of a department, hands folded on a large desk, facing the room (demo/namedPeople.ts; owner 2026-11-09: "không
 * thể hiện được sự cao quý và lãnh đạo"). What reviews found weakest on this rig is what this pose gives away: the desk's front hides
 * the legs, the arms stay close to the body with the forearms lying on the desk, and each hand lies over the other, palm down, so little
 * of the fingers shows. Numbers measured on the real rig (humanRigPresiding.test.ts). Split from humanRig.ts for its size budget.
 */
import * as THREE from "three";
import { aimHand, reach, rotateWorld, turnPalm, UP } from "./figureIk";
import type { Figure } from "./humanRigFigure";

export const PRESIDING = {
  /** Upright and square to the room: the chest a little back from the seated clip's, and turned out of its slight twist. */
  chestPitch: -0.03,
  chestYaw: 0.09,
  /** The collarbones up a little: with the arms brought down from the rig's rest pose the shoulders slope and the neck reads long. */
  shoulderLift: 0.08,
} as const;

/** The wrists, seat-local metres over the seat's floor. The right hand lies over the left; each points to the other's wrist. */
export const FOLD = {
  y: 0.815, z: 0.47,
  wristX: 0.082,
  overY: 0.024,
  /** Fingers across the body and a little away from it, turned palm down. */
  aimAhead: 0.3,
} as const;

/** How far the elbows are steered outwards, against down (1) and back (0.3): just clear of the waist, still by the ribs. */
const ELBOW_OUT = 0.55;

const _pole = new THREE.Vector3();
const _aim = new THREE.Vector3();
const _down = new THREE.Vector3(0, -1, 0);

/** `at`: seat-local metres to world, as humanRig's other hand targets. `left`, `fwd`: the figure's axes, world. */
export function foldHandsOnDesk(f: Pick<Figure, "bones" | "fingersL" | "fingersR">, at: (x: number, y: number, z: number) => THREE.Vector3, left: THREE.Vector3, fwd: THREE.Vector3): void {
  const { upperL, foreL, handL, upperR, foreR, handR, shoulderL, shoulderR } = f.bones;
  rotateWorld(shoulderL, fwd, PRESIDING.shoulderLift);
  shoulderL.updateWorldMatrix(false, true);
  rotateWorld(shoulderR, fwd, -PRESIDING.shoulderLift);
  shoulderR.updateWorldMatrix(false, true);
  // Elbows down and back, only a little out: the upper arms hang by the ribs instead of flaring.
  reach(upperL, foreL, handL, at(FOLD.wristX, FOLD.y, FOLD.z).clone(), _pole.copy(UP).negate().addScaledVector(left, ELBOW_OUT).addScaledVector(fwd, -0.3).clone());
  aimHand(handL, f.fingersL, _aim.copy(left).negate().addScaledVector(fwd, FOLD.aimAhead));
  turnPalm(handL, f.fingersL, _down);
  reach(upperR, foreR, handR, at(-FOLD.wristX, FOLD.y + FOLD.overY, FOLD.z + 0.01).clone(), _pole.copy(UP).negate().addScaledVector(left, -ELBOW_OUT).addScaledVector(fwd, -0.3).clone());
  aimHand(handR, f.fingersR, _aim.copy(left).addScaledVector(fwd, FOLD.aimAhead));
  turnPalm(handR, f.fingersR, _down);
}
