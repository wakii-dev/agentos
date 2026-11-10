/** Moving a rig's bones after its clip: world-space rotations and two-bone IK. Shared scratch only. */
import * as THREE from "three";
import type { Figure } from "./humanRig";

export const UP = new THREE.Vector3(0, 1, 0);

const _q = new THREE.Quaternion();
const _q2 = new THREE.Quaternion();
const _a = new THREE.Vector3();
const _b = new THREE.Vector3();
const _c = new THREE.Vector3();
const _d = new THREE.Vector3();
const _e = new THREE.Vector3();
const _bend = new THREE.Vector3();
const _id = new THREE.Quaternion();

/** Rotate a bone about a world axis, whatever its rest orientation. */
export function rotateWorld(bone: THREE.Bone, axis: THREE.Vector3, angle: number): void {
  if (Math.abs(angle) < 1e-4 || !bone.parent) return;
  bone.parent.getWorldQuaternion(_q2);
  _q.setFromAxisAngle(axis, angle);
  bone.quaternion.premultiply(_q2.clone().invert().multiply(_q).multiply(_q2));
}

function swing(bone: THREE.Bone, from: THREE.Vector3, to: THREE.Vector3): void {
  if (!bone.parent) return;
  bone.parent.getWorldQuaternion(_q2);
  _q.setFromUnitVectors(from, to);
  bone.quaternion.premultiply(_q2.clone().invert().multiply(_q).multiply(_q2));
}

/** Turn a bone so a world direction it carries moves `share` of the way towards another. */
export function aimBone(bone: THREE.Bone, from: THREE.Vector3, to: THREE.Vector3, share: number): void {
  if (!bone.parent) return;
  bone.parent.getWorldQuaternion(_q2);
  _q.setFromUnitVectors(from, to).slerp(_id, 1 - share);
  bone.quaternion.premultiply(_q2.clone().invert().multiply(_q).multiply(_q2));
}

/** Two-bone IK: put the wrist at a world point, the elbow bending towards `pole`. */
export function reach(upper: THREE.Bone, fore: THREE.Bone, hand: THREE.Bone, target: THREE.Vector3, pole: THREE.Vector3): void {
  upper.getWorldPosition(_a);
  fore.getWorldPosition(_b);
  hand.getWorldPosition(_c);
  const la = _a.distanceTo(_b);
  const lb = _b.distanceTo(_c);
  _d.copy(target).sub(_a);
  const dist = Math.min(_d.length(), la + lb - 0.002);
  _d.normalize();
  const cosA = THREE.MathUtils.clamp((la * la + dist * dist - lb * lb) / (2 * la * dist), -1, 1);
  const sinA = Math.sqrt(1 - cosA * cosA);
  _bend.copy(pole).addScaledVector(_d, -pole.dot(_d)).normalize();
  _e.copy(_a).addScaledVector(_d, la * cosA).addScaledVector(_bend, la * sinA);
  swing(upper, _b.clone().sub(_a).normalize(), _e.clone().sub(_a).normalize());
  upper.updateWorldMatrix(false, true);
  fore.getWorldPosition(_b);
  hand.getWorldPosition(_c);
  swing(fore, _c.clone().sub(_b).normalize(), target.clone().sub(_b).normalize());
  fore.updateWorldMatrix(false, true);
}

/** Point the fingers along a world direction, the wrist where IK put it. */
export function aimHand(hand: THREE.Bone, fingers: THREE.Bone, dir: THREE.Vector3): void {
  hand.updateWorldMatrix(false, true);
  hand.getWorldPosition(_a);
  fingers.getWorldPosition(_b);
  swing(hand, _b.clone().sub(_a).normalize(), dir.clone().normalize());
  hand.updateWorldMatrix(false, true);
}

/** Turn the hand about its own length so its palm (the side its fingers curl to) faces a world direction; the wrist and aim stay. */
export function turnPalm(hand: THREE.Bone, fingers: THREE.Bone, toward: THREE.Vector3): void {
  hand.updateWorldMatrix(false, true);
  hand.getWorldPosition(_a);
  fingers.getWorldPosition(_b);
  const tip = fingers.children[0]?.children[0] ?? fingers.children[0];
  if (!tip) return;
  tip.getWorldPosition(_c);
  _d.copy(_b).sub(_a).normalize();
  const curl = _c.sub(_b);
  curl.addScaledVector(_d, -curl.dot(_d));
  const want = toward.clone().addScaledVector(_d, -toward.dot(_d));
  if (curl.lengthSq() < 1e-8 || want.lengthSq() < 1e-8) return;
  swing(hand, curl.normalize(), want.normalize());
  hand.updateWorldMatrix(false, true);
}

/** Walking: the pelvis a little higher and the swing a little lower than the clip, for a straighter, calmer leg. */
const PELVIS_LIFT = 0.045;
const SWING_KEEP = 0.6;
const FOOT_REST_Y = 0.103;

const _footL = new THREE.Vector3();
const _footR = new THREE.Vector3();
const _qr = new THREE.Quaternion();

/** The legs on the walk clip, planted (humanRig.ts): moved here from humanRig to keep that file in its budget. */
export function walkLegs(f: Pick<Figure, "bones" | "root" | "footRest">): void {
  const { thighL, shinL, footL, toeL, thighR, shinR, footR, toeR } = f.bones;
  f.root.worldToLocal(footL.getWorldPosition(_footL));
  f.root.worldToLocal(footR.getWorldPosition(_footR));
  f.root.position.y = PELVIS_LIFT;
  f.root.updateMatrixWorld(true);
  f.root.getWorldQuaternion(_qr);
  const knee = new THREE.Vector3(0, 0, 1).applyQuaternion(_qr).addScaledVector(UP, 0.1);
  const leg = (thigh: THREE.Bone, shin: THREE.Bone, foot: THREE.Bone, toe: THREE.Bone, at: THREE.Vector3) => {
    const lifted = Math.max(0, at.y - FOOT_REST_Y);
    const target = f.root.localToWorld(new THREE.Vector3(at.x, FOOT_REST_Y + lifted * SWING_KEEP - PELVIS_LIFT / f.root.scale.x, at.z));
    reach(thigh, shin, foot, target, knee);
    // Flat while planted; heel down on landing ahead, heel up pushing off behind, toes low through the swing.
    const ahead = at.z + 0.05;
    const pitch = lifted > 0.015 ? 0.04 + lifted * 0.55 : ahead > 0.2 ? -(ahead - 0.2) * 1.3 : ahead < -0.2 ? (-0.2 - ahead) * 0.9 : 0;
    const dir = f.footRest.clone().applyAxisAngle(new THREE.Vector3(1, 0, 0), pitch).applyQuaternion(_qr);
    aimHand(foot, toe, dir);
  };
  leg(thighL, shinL, footL, toeL, _footL);
  leg(thighR, shinR, footR, toeR, _footR);
}
