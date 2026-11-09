/**
 * Office life on the rig (office-life request 2): sitting on a seat higher than a desk chair, and standing at ease.
 *
 *   seatLift       a stool's cushion is higher than a desk chair's: the whole person is raised by the difference, scaled by
 *                  how far they are seated, so the hips sit ON a 0.53 m stool, not 8 cm into it (the clips are made for the
 *                  desk chair's height);
 *   plantFeet      raised like that, the seated clip's feet would hang in the air: they are put back on the floor;
 *   standAtEase    standing still (a stay at a table or a counter, a word in the aisle): the arms hang relaxed at the sides,
 *                  elbows a little bent, hands soft, instead of the idle clip's stiff A-pose; a coffee in one hand at a
 *                  pantry counter, brought to the lips now and then.
 *
 * Split from humanRig.ts to keep that file in its budget. Nothing here changes where anyone is.
 */
import * as THREE from "three";
import type { WorkerPose } from "./encounterPose";
import { aimHand, reach, UP } from "./figureIk";
import type { Figure } from "./humanRig";
import { sipHold } from "./humanRigReactions";

/** The desk chair's cushion top (Workstation.tsx "seat": 0.09 m thick at 0.4 m): the height the seated clips are made for. */
export const CHAIR_SEAT_Y = 0.445;

/** How far the seated person is raised this frame (m): a seat's height over the desk chair's, by how far they sit. */
export function seatLift(pose: Pick<WorkerPose, "seatY" | "stand"> | null): number {
  if (!pose?.seatY) return 0;
  return Math.max(0, pose.seatY - CHAIR_SEAT_Y) * (1 - pose.stand);
}

const _foot = new THREE.Vector3();
const _knee = new THREE.Vector3();
const _q = new THREE.Quaternion();
const _sole = new THREE.Quaternion();
const _parent = new THREE.Quaternion();

/**
 * After the root is raised by `lift` (world m): each ankle back down by `lift`, the knee forward, and the foot turned
 * back to exactly the clip's world orientation, so the sole lies on the floor as it did on a desk chair (re-aiming only
 * heel to toe let the foot roll, and its heel sank 5 mm through the floor).
 */
export function plantFeet(f: Pick<Figure, "bones" | "root">, lift: number): void {
  if (lift < 1e-4) return;
  f.root.getWorldQuaternion(_q);
  _knee.set(0, 0, 1).applyQuaternion(_q).addScaledVector(UP, 0.3);
  const { thighL, shinL, footL, thighR, shinR, footR } = f.bones;
  for (const [thigh, shin, foot] of [[thighL, shinL, footL], [thighR, shinR, footR]] as const) {
    foot.getWorldPosition(_foot);
    foot.getWorldQuaternion(_sole);
    reach(thigh, shin, foot, _foot.clone().addScaledVector(UP, -lift), _knee);
    // World orientation back to the clip's: local = parent⁻¹ · world.
    foot.parent!.getWorldQuaternion(_parent);
    foot.quaternion.copy(_parent.invert().multiply(_sole));
    foot.updateWorldMatrix(false, true);
  }
}

/** The arms' part of standing at ease, in the figure's frame this frame (world axes). */
export interface AtEase {
  /** The figure's left (+x of its root) and forward, world. */
  left: THREE.Vector3;
  fwd: THREE.Vector3;
  /** Which arms are free to hang (the other may be talking or holding something already). */
  armL: boolean;
  armR: boolean;
  /** A coffee in the right hand; `sipping` brings it to the lips. */
  mug: boolean;
  sipping: boolean;
  /** Breathing sway, a small number of metres (0 with reduced motion). */
  sway: number;
}

/** Hanging relaxed: the wrist this share of the arm's length below the shoulder, a little forward and clear of the thigh. */
const HANG = { drop: 0.93, ahead: 0.1, out: 0.04 } as const;
/** The coffee held at the waist: the wrist below and ahead of the shoulder (m), the forearm level. */
const HOLD = { drop: 0.3, ahead: 0.26, in: 0.06 } as const;

const _s = new THREE.Vector3();
const _t = new THREE.Vector3();
const _p = new THREE.Vector3();
const _a = new THREE.Vector3();
const _h = new THREE.Vector3();

export function standAtEase(f: Figure, o: AtEase): void {
  const hang = (upper: THREE.Bone, fore: THREE.Bone, hand: THREE.Bone, fingers: THREE.Bone, side: number) => {
    upper.getWorldPosition(_s);
    const len = _s.distanceTo(fore.getWorldPosition(_t)) + _t.distanceTo(hand.getWorldPosition(_h));
    _t.copy(_s).addScaledVector(UP, -len * HANG.drop + o.sway).addScaledVector(o.fwd, HANG.ahead).addScaledVector(o.left, side * HANG.out);
    // The elbow bends back and a little out; the fingers fall down and slightly in, as a hand at rest does.
    reach(upper, fore, hand, _t.clone(), _p.copy(o.fwd).multiplyScalar(-1).addScaledVector(o.left, side * 0.3));
    aimHand(hand, fingers, _a.copy(UP).multiplyScalar(-1).addScaledVector(o.fwd, 0.25).addScaledVector(o.left, -side * 0.15));
  };
  if (o.armL) hang(f.bones.upperL, f.bones.foreL, f.bones.handL, f.fingersL, 1);
  if (o.mug) {
    const { upperR, foreR, handR } = f.bones;
    f.mug.visible = true;
    if (o.sipping) {
      const sip = sipHold(f.headSpace, o.left, o.fwd);
      reach(upperR, foreR, handR, sip.wrist, _p.copy(o.left).multiplyScalar(-0.9).addScaledVector(UP, -0.4));
      aimHand(handR, f.fingersR, _a.copy(o.fwd).addScaledVector(o.left, 0.7));
      f.mug.position.copy(f.root.worldToLocal(sip.mug));
    } else {
      upperR.getWorldPosition(_s);
      _t.copy(_s).addScaledVector(UP, -HOLD.drop + o.sway).addScaledVector(o.fwd, HOLD.ahead).addScaledVector(o.left, HOLD.in);
      reach(upperR, foreR, handR, _t.clone(), _p.copy(UP).multiplyScalar(-1).addScaledVector(o.left, -0.4));
      aimHand(handR, f.fingersR, _a.copy(o.fwd).addScaledVector(o.left, 0.5));
      handR.getWorldPosition(_h);
      f.mug.position.copy(f.root.worldToLocal(_h.addScaledVector(UP, 0.03).addScaledVector(o.fwd, 0.04)));
    }
    f.mug.rotation.set(o.sipping ? -0.5 : 0, 0, 0);
  } else if (o.armR) hang(f.bones.upperR, f.bones.foreR, f.bones.handR, f.fingersR, -1);
}
