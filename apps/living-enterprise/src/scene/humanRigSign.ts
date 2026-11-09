/**
 * Reading and signing a held page. The hands take the page's own edges and the head tilts down to it, both from where the
 * page is this frame (r3-2, intro 05: the hands were placed in the figure's frame while the page turned to the viewer, so they
 * met in a fused lump over it, and the head was turned to whoever stood by, past the page).
 *
 * Signing a held page (final-fix review, intro 05 "the approval", raised twice): the pen used to be placed at the right
 * hand's fingers with its end up past the face, while that hand held the page's edge; from the tour's camera it read as a
 * thin dark stick floating beside the head ("a pencil-like artefact at the face"). Now the pen's tip is on the page's face,
 * on the signature line right of and below its centre, the pen leans back out of the page towards the signer and down to
 * their right, as a pen is held to write, and the right hand holds it near the tip. Its top never rises over the page's top.
 */
import * as THREE from "three";
import { aimBone, aimHand, reach, turnPalm, UP } from "./figureIk";
import type { Figure } from "./humanRigFigure";

const PEN_AXIS = new THREE.Vector3(0, 1, 0);
/** The pen's length (humanRigParts.ts deskProps: a 14 cm cylinder centred on its origin). */
export const PEN_LEN_M = 0.14;
/** The signature line on the page: this far right of its centre and below it (m). */
const LINE_RIGHT_M = 0.035;
const LINE_DOWN_M = 0.045;
/** The wrist sits this far up the pen from its tip: a hand's length with its fingers curled, so the fingers end at the tip and none goes through the page. */
const GRIP_M = 0.175;

/** Half the page's width (figureLook.ts paperGeometry, m), and how far under its centre the hands take its edges. */
export const PAGE_HALF_W_M = 0.105;
const HOLD_DOWN_M = 0.04;
/** The middle knuckle sits this share of the palm outside the page's edge, so only the fingers come over it. */
const KNUCKLE_OUT = 0.3;
/** The face turns this share of the way to the page (the eyes do the rest), the neck taking NECK_SHARE of it, so it bows and does not hinge. */
const READ_SHARE = 0.72;
const NECK_SHARE = 0.35;

const _c = new THREE.Vector3();
const _n = new THREE.Vector3();
const _e = new THREE.Vector3();
const _q = new THREE.Quaternion();

/**
 * One hand takes the page's edge on its own side (`side` +1 the figure's left): the back of the hand on the page's far side,
 * the palm towards the reader, so the curled fingertips come round to the page and do not stick through it at a viewer.
 */
export function holdPage(f: Figure, side: number, pole: THREE.Vector3): void {
  const [upper, fore, hand, fingers] = side > 0 ? [f.bones.upperL, f.bones.foreL, f.bones.handL, f.fingersL] : [f.bones.upperR, f.bones.foreR, f.bones.handR, f.fingersR];
  f.doc.updateWorldMatrix(true, false);
  const centre = f.doc.getWorldPosition(new THREE.Vector3());
  const q = f.doc.getWorldQuaternion(_q);
  const across = new THREE.Vector3(1, 0, 0).applyQuaternion(q);
  const down = new THREE.Vector3(0, -1, 0).applyQuaternion(q);
  const n = new THREE.Vector3(0, 0, 1).applyQuaternion(q);
  if (n.dot(f.bones.chest.getWorldPosition(_e).sub(centre)) < 0) n.negate();
  const palm = hand.getWorldPosition(_e).distanceTo(fingers.getWorldPosition(_c));
  const wrist = centre.clone().addScaledVector(across, side * (PAGE_HALF_W_M + palm * (1 + KNUCKLE_OUT))).addScaledVector(down, HOLD_DOWN_M).addScaledVector(n, -0.02);
  reach(upper, fore, hand, wrist, pole);
  aimHand(hand, fingers, across.clone().multiplyScalar(-side).addScaledVector(n, 0.1));
  turnPalm(hand, fingers, n);
}

/** The head tilts down to `target` (world): the neck a part of the way, the head most of the rest. */
export function readPage(f: Figure, target: THREE.Vector3): void {
  const { bone, boneInverse, centre } = f.headSpace;
  const toRest = () => { bone.updateWorldMatrix(true, false); return new THREE.Matrix4().multiplyMatrices(bone.matrixWorld, boneInverse); };
  const turn = (b: THREE.Bone, share: number) => {
    const m = toRest();
    const face = new THREE.Vector3(0, 0, 1).transformDirection(m);
    aimBone(b, face, target.clone().sub(centre.clone().applyMatrix4(m)).normalize(), share);
    b.updateWorldMatrix(false, true);
  };
  turn(f.bones.neck, READ_SHARE * NECK_SHARE);
  turn(bone, READ_SHARE);
}

/** Where the pen goes on a page at `centre` with face normal `normal`, for a signer at `chest` whose left is `left`. */
export function penOnPage(centre: THREE.Vector3, normal: THREE.Vector3, chest: THREE.Vector3, left: THREE.Vector3, wobble = 0): { tip: THREE.Vector3; axis: THREE.Vector3 } {
  const n = normal.clone().normalize();
  // The face the signer reads: the one towards their chest.
  if (n.dot(chest.clone().sub(centre)) < 0) n.negate();
  // Down and right along the page itself (it is leaned back): the world's up and left laid into its plane.
  const up = UP.clone().addScaledVector(n, -UP.dot(n)).normalize();
  const side = left.clone().addScaledVector(n, -left.dot(n)).normalize();
  const tip = centre.clone().addScaledVector(side, -(LINE_RIGHT_M + wobble)).addScaledVector(up, -LINE_DOWN_M).addScaledVector(n, 0.004);
  // Out of the page towards the signer, a little up and out to their right: the slant of a pen in the hand.
  const axis = n.clone().multiplyScalar(0.8).addScaledVector(UP, 0.25).addScaledVector(left, -0.45).normalize();
  return { tip, axis };
}

/** The right hand writes on the shown page (`f.doc`, placed this frame) with the pen; `left` is the figure's world left. */
export function signOnPage(f: Figure, left: THREE.Vector3, wobble: number, pole: THREE.Vector3): void {
  f.doc.updateWorldMatrix(true, false);
  const centre = f.doc.getWorldPosition(_c);
  const normal = _n.set(0, 0, 1).applyQuaternion(f.doc.getWorldQuaternion(_q));
  const { tip, axis } = penOnPage(centre, normal, f.bones.chest.getWorldPosition(_e), left, wobble);
  f.pen.visible = true;
  f.pen.position.copy(f.root.worldToLocal(tip.clone().addScaledVector(axis, PEN_LEN_M / 2)));
  f.pen.quaternion.copy(f.root.getWorldQuaternion(_q).invert().multiply(new THREE.Quaternion().setFromUnitVectors(PEN_AXIS, axis)));
  reach(f.bones.upperR, f.bones.foreR, f.bones.handR, tip.clone().addScaledVector(axis, GRIP_M), left.clone().multiplyScalar(-0.5).add(pole));
  aimHand(f.bones.handR, f.fingersR, axis.clone().negate());
  // The palm towards the signer's left, along the page: curled towards the page, the fingertips came through it at a viewer.
  turnPalm(f.bones.handR, f.fingersR, left);
}
