/** Moving a rig's bones after its clip: world-space rotations and two-bone IK. Shared scratch only. */
import * as THREE from "three";

export const UP = new THREE.Vector3(0, 1, 0);

const _q = new THREE.Quaternion();
const _q2 = new THREE.Quaternion();
const _a = new THREE.Vector3();
const _b = new THREE.Vector3();
const _c = new THREE.Vector3();
const _d = new THREE.Vector3();
const _e = new THREE.Vector3();
const _bend = new THREE.Vector3();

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
