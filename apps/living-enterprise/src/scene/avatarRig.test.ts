import * as THREE from "three";
import { describe, expect, it } from "vitest";
import type { AvatarLook, WorkerState } from "@/domain/types";
import { DIMS, aimPose, animateRig, armPoses, initialRigState, joints, pelvisY, poseLegs, type LegRefs, type RigRefs } from "./avatarRig";
import type { WorkerPose } from "./encounters";

const NO_REFS: RigRefs = { body: null, head: null, typingL: null, typingR: null, shoulderL: null, shoulderR: null, arms: null, legs: null, tablet: null, headset: null, badge: null, pulse: null };
const posed = (over: Partial<WorkerPose>): WorkerPose => ({ x: 0, z: 0, yaw: 0, stand: 0, stride: null, activity: "desk", look: null, carrying: false, speech: null, callPartner: null, ...over });

/** Builds the real right-arm hierarchy, poses it and returns the seat-local position of the hand. */
function rightHand(build: AvatarLook["build"], state: WorkerState, pose: WorkerPose | null = null): THREE.Vector3 {
  const d = DIMS[build];
  const j = joints(d);
  const fore = aimPose(j.elbow, j.hand);
  const shoulderR = new THREE.Group();
  shoulderR.position.set(...j.shoulder);
  const elbow = new THREE.Group();
  elbow.position.set(j.elbow[0] - j.shoulder[0], j.elbow[1] - j.shoulder[1], j.elbow[2] - j.shoulder[2]);
  elbow.quaternion.copy(fore.quaternion);
  const typingR = new THREE.Group();
  shoulderR.add(elbow);
  elbow.add(typingR);
  animateRig({ ...NO_REFS, typingR, shoulderR, arms: armPoses(d) }, initialRigState(), state, 0, 0, null, false, pose);
  shoulderR.updateMatrixWorld(true);
  return new THREE.Vector3(0, 0, fore.length).applyMatrix4(typingR.matrixWorld);
}

describe("avatar poses", () => {
  it.each<AvatarLook["build"]>(["a", "b"])("awaiting approval (build %s) raises the hand above the head and clear of it", (build) => {
    const d = DIMS[build];
    const hand = rightHand(build, "WAITING_APPROVAL");
    // Regression: with a fixed upper arm the hand could never pass shoulder height, and read as a shrug.
    expect(hand.y).toBeGreaterThan(d.neckY + d.headR * 2 + 0.02);
    expect(hand.x).toBeGreaterThan(d.headR + 0.2);
  });

  it.each<AvatarLook["build"]>(["a", "b"])("the rest pose (build %s) keeps the hand at the keyboard", (build) => {
    const j = joints(DIMS[build]);
    expect(rightHand(build, "IDLE").distanceTo(new THREE.Vector3(...j.hand))).toBeLessThan(0.01);
  });

  it("standing, the arm hangs at the side", () => {
    const j = joints(DIMS.a);
    const hand = rightHand("a", "IDLE", posed({ stand: 1, activity: "walking", stride: 0 }));
    expect(hand.y).toBeLessThan(j.shoulder[1] - 0.45);
  });

  it("collaborating partners turn their shoulders towards each other, and only then", () => {
    const yawOf = (state: WorkerState, yaw: number) => {
      const body = new THREE.Group();
      animateRig({ ...NO_REFS, body }, initialRigState(), state, 0, 0, yaw, false);
      return body.rotation.y;
    };
    expect(yawOf("COLLABORATING", 1.2)).toBeGreaterThan(0.4);
    expect(yawOf("COLLABORATING", -1.2)).toBeLessThan(-0.4);
    expect(yawOf("WORKING", 1.2)).toBe(0);
  });

  it("a colleague being visited turns to face them, whatever their state", () => {
    const body = new THREE.Group();
    animateRig({ ...NO_REFS, body }, initialRigState(), "WORKING", 0, 0, 1.2, false, posed({ activity: "listening" }));
    expect(body.rotation.y).toBeGreaterThan(0.4);
  });

  it("the headset and the tablet appear only while in use", () => {
    const headset = new THREE.Object3D();
    const tablet = new THREE.Object3D();
    const run = (p: Partial<WorkerPose>) => animateRig({ ...NO_REFS, headset, tablet }, initialRigState(), "IDLE", 0, 0, null, false, posed(p));
    run({ activity: "calling" });
    expect([headset.visible, tablet.visible]).toEqual([true, false]);
    run({ activity: "walking", stand: 1, stride: 0, carrying: true });
    expect([headset.visible, tablet.visible]).toEqual([false, true]);
    run({});
    expect([headset.visible, tablet.visible]).toEqual([false, false]);
  });
});

describe("legs", () => {
  const legs = (): LegRefs => {
    const seated = new THREE.Object3D();
    const walking = new THREE.Object3D();
    return { seated, walking, hipL: new THREE.Group(), kneeL: new THREE.Group(), hipR: new THREE.Group(), kneeR: new THREE.Group() };
  };

  it("uses the cheap merged legs while seated, the jointed ones otherwise", () => {
    const l = legs();
    poseLegs(l, 0.06, 0.1, 0, null);
    expect([l.seated?.visible, l.walking?.visible]).toEqual([true, false]);
    poseLegs(l, 0.06, 0.1, 1, 0.4);
    expect([l.seated?.visible, l.walking?.visible]).toEqual([false, true]);
  });

  it("swings them in opposition, as a pure function of the gait phase", () => {
    const a = legs();
    const b = legs();
    poseLegs(a, 0.06, 0.1, 1, 1.3);
    poseLegs(b, 0.06, 0.1, 1, 4);
    poseLegs(b, 0.06, 0.1, 1, 1.3);
    expect(a.hipL?.rotation.x).toBeCloseTo(-(a.hipR?.rotation.x ?? 0));
    expect(b.hipL?.rotation.x).toBe(a.hipL?.rotation.x);
    expect(b.kneeR?.rotation.x).toBe(a.kneeR?.rotation.x);
  });

  it("rises from seated to standing height", () => {
    expect(pelvisY(0)).toBeCloseTo(0.5);
    expect(pelvisY(1)).toBeCloseTo(0.9);
  });
});
