/**
 * Procedural seated-humanoid rig: dimensions per silhouette, limb placement helpers and the
 * per-frame pose function (state → restrained, professional motion). Pure three.js, no React.
 */
import * as THREE from "three";
import type { AvatarLook, Vec3, WorkerState } from "@/domain/types";
import type { WorkerPose } from "./encounters";
import type { Reaction } from "./figureProfile";

export interface AvatarDims {
  /** Whole-avatar scale (silhouette b is slightly smaller). */
  scale: number;
  shoulderX: number;
  torsoR: number;
  torsoLen: number;
  torsoY: number;
  neckY: number;
  headR: number;
  longHair: boolean;
}

export const DIMS: Record<AvatarLook["build"], AvatarDims> = {
  a: { scale: 1, shoulderX: 0.21, torsoR: 0.165, torsoLen: 0.36, torsoY: 0.78, neckY: 1.17, headR: 0.112, longHair: false },
  b: { scale: 0.96, shoulderX: 0.185, torsoR: 0.15, torsoLen: 0.36, torsoY: 0.78, neckY: 1.17, headR: 0.108, longHair: true },
};

/** Resting joint positions (seat-local, metres) for one side; mirror x for the other. */
export function joints(d: AvatarDims) {
  return {
    shoulder: [d.shoulderX, 1.02, 0.0] as Vec3,
    elbow: [d.shoulderX + 0.05, 0.8, 0.18] as Vec3,
    hand: [d.shoulderX - 0.04, 0.78, 0.52] as Vec3,
    hip: [0.1, 0.5, 0.06] as Vec3,
    knee: [0.12, 0.5, 0.46] as Vec3,
    ankle: [0.12, 0.07, 0.42] as Vec3,
  };
}

const UP = new THREE.Vector3(0, 1, 0);
const FWD = new THREE.Vector3(0, 0, 1);

export interface LimbPose { position: Vec3; quaternion: THREE.Quaternion; length: number }

/** Capsule-along-Y placement between two points. */
export function limbPose(a: Vec3, b: Vec3): LimbPose {
  const va = new THREE.Vector3(...a);
  const vb = new THREE.Vector3(...b);
  const dir = vb.clone().sub(va);
  const length = dir.length();
  dir.normalize();
  const mid = va.add(vb).multiplyScalar(0.5);
  return { position: [mid.x, mid.y, mid.z], quaternion: new THREE.Quaternion().setFromUnitVectors(UP, dir), length };
}

/** Orientation that points local +z from `a` to `b` (forearm groups pivot at the elbow). */
export function aimPose(a: Vec3, b: Vec3): { quaternion: THREE.Quaternion; length: number } {
  const dir = new THREE.Vector3(...b).sub(new THREE.Vector3(...a));
  const length = dir.length();
  dir.normalize();
  return { quaternion: new THREE.Quaternion().setFromUnitVectors(FWD, dir), length };
}

export function mirrorX(v: Vec3): Vec3 {
  return [-v[0], v[1], v[2]];
}

/** An arm's pose, given as where the upper arm and forearm should point; solved once per silhouette. */
export interface ArmPose { shoulder: THREE.Quaternion; fore: THREE.Quaternion }
export interface ArmPoses {
  raiseR: ArmPose;
  /** Holding a document up in front, at chest height, to show it. */
  showR: ArmPose;
  downR: ArmPose;
  holdR: ArmPose;
  downL: ArmPose;
  phoneL: ArmPose;
}

function solveArm(d: AvatarDims, side: 1 | -1, upper: Vec3, fore: Vec3): ArmPose {
  const j = joints(d);
  const m = (v: Vec3): Vec3 => (side === 1 ? v : mirrorX(v));
  const rest = new THREE.Vector3(...m(j.elbow)).sub(new THREE.Vector3(...m(j.shoulder))).normalize();
  const shoulder = new THREE.Quaternion().setFromUnitVectors(rest, new THREE.Vector3(...upper).normalize());
  const aim = aimPose(m(j.elbow), m(j.hand)).quaternion;
  // The forearm's target direction, expressed in the frame it hangs from.
  const local = new THREE.Vector3(...fore).normalize()
    .applyQuaternion(shoulder.clone().invert())
    .applyQuaternion(aim.clone().invert());
  return { shoulder, fore: new THREE.Quaternion().setFromUnitVectors(FWD, local) };
}

export function armPoses(d: AvatarDims): ArmPoses {
  return {
    raiseR: solveArm(d, 1, [0.66, 0.6, 0.45], [0.1, 0.98, 0.16]),
    showR: solveArm(d, 1, [0.14, -0.74, 0.66], [-0.26, 0.42, 0.87]),
    downR: solveArm(d, 1, [0.1, -0.99, 0.03], [0.04, -0.95, 0.3]),
    holdR: solveArm(d, 1, [0.2, -0.88, 0.42], [-0.32, 0.22, 0.92]),
    downL: solveArm(d, -1, [-0.1, -0.99, 0.03], [-0.04, -0.95, 0.3]),
    phoneL: solveArm(d, -1, [-0.72, 0.05, 0.69], [0.66, 0.62, -0.41]),
  };
}

const SEATED_PELVIS = 0.5;
const STAND_RISE = 0.4;
/** Pelvis height for a stand amount. This curve keeps the feet on the floor as the knees straighten. */
export function pelvisY(stand: number): number {
  return SEATED_PELVIS + STAND_RISE * Math.sin((stand * Math.PI) / 2);
}

export interface LegRefs {
  seated: THREE.Object3D | null;
  walking: THREE.Object3D | null;
  hipL: THREE.Group | null;
  kneeL: THREE.Group | null;
  hipR: THREE.Group | null;
  kneeR: THREE.Group | null;
}

/** Pure in (stand, stride): no state, so a scrubbed walk shows exactly the same legs. */
export function poseLegs(legs: LegRefs, hipZ: number, hipX: number, stand: number, stride: number | null): number {
  const moving = stand > 0 || stride !== null;
  if (legs.seated) legs.seated.visible = !moving;
  if (legs.walking) legs.walking.visible = moving;
  if (!moving) return 0;
  const u = 1 - stand;
  let hipA = (-Math.PI / 2) * u;
  let hipB = hipA;
  let kneeA = (Math.PI / 2) * u;
  let kneeB = kneeA;
  let bob = 0;
  if (stride !== null) {
    // A leg swings forward while its hip angle falls, with the knee bending through the swing.
    hipA = 0.34 * Math.sin(stride);
    hipB = 0.34 * Math.sin(stride + Math.PI);
    kneeA = 0.75 * Math.max(0, -Math.cos(stride));
    kneeB = 0.75 * Math.max(0, Math.cos(stride));
    bob = 0.018 * Math.cos(stride * 2);
  }
  const y = pelvisY(stand) + bob;
  legs.hipL?.position.set(-hipX, y, hipZ);
  legs.hipR?.position.set(hipX, y, hipZ);
  if (legs.hipL) legs.hipL.rotation.x = hipA;
  if (legs.hipR) legs.hipR.rotation.x = hipB;
  if (legs.kneeL) legs.kneeL.rotation.x = kneeA;
  if (legs.kneeR) legs.kneeR.rotation.x = kneeB;
  return bob;
}

export interface RigRefs {
  body: THREE.Group | null;
  head: THREE.Group | null;
  typingL: THREE.Group | null;
  typingR: THREE.Group | null;
  shoulderL: THREE.Group | null;
  shoulderR: THREE.Group | null;
  arms: ArmPoses | null;
  legs: LegRefs | null;
  tablet: THREE.Object3D | null;
  headset: THREE.Object3D | null;
  badge: THREE.Group | null;
}

export interface RigState {
  headX: number;
  headY: number;
  bodyX: number;
  bodyY: number;
  armL: number;
  armR: number;
  shoulderLQ: THREE.Quaternion;
  shoulderRQ: THREE.Quaternion;
  foreLQ: THREE.Quaternion;
  foreRQ: THREE.Quaternion;
  breathe: number;
  badgeS: number;
  posedFor: WorkerState | null;
}

/** Quiet: the classification is carried on the figure itself now; this only tags it from afar. */
const BADGE_SCALE = 0.8;
const IDENTITY = new THREE.Quaternion();
const X_AXIS = new THREE.Vector3(1, 0, 0);
const _a = new THREE.Quaternion();
const _b = new THREE.Quaternion();
const _swing = new THREE.Quaternion();
const SWING = 0.34;

export function initialRigState(): RigState {
  return { headX: 0, headY: 0, bodyX: 0, bodyY: 0, armL: 0, armR: 0, shoulderLQ: new THREE.Quaternion(), shoulderRQ: new THREE.Quaternion(), foreLQ: new THREE.Quaternion(), foreRQ: new THREE.Quaternion(), breathe: 0, badgeS: BADGE_SCALE, posedFor: null };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const smoothstep = (a: number, b: number, x: number) => { const u = clamp((x - a) / (b - a), 0, 1); return u * u * (3 - 2 * u); };

/** A reaction as the fallback figure shows it: which one, seconds into it, and the yaw to whom it is aimed at. */
export interface RigReaction { kind: Reaction; s: number; yaw: number | null }

/**
 * Pose for one frame. `animate=false` snaps to the static pose of the state (reduced motion).
 * `partnerYaw` is the yaw towards whoever they should face, relative to their own facing (null ⇒
 * none). `pose` is the scheduled pose (encounters.ts): where they are and what they are doing is
 * pure and applied as is; only cosmetic upper-body joints are smoothed per frame here. `reaction`: a
 * digital worker's, already granted its slot (PersonFigure's rules), or null.
 */
export function animateRig(refs: RigRefs, st: RigState, state: WorkerState, t: number, dt: number, partnerYaw: number | null, animate: boolean, pose: WorkerPose | null = null, reaction: RigReaction | null = null): void {
  let headX = 0;
  let headY = 0;
  let bodyX = 0;
  let armL = 0;
  let armR = 0;
  let bodyY = 0;
  let badgeS = BADGE_SCALE;
  const osc = (f: number, a: number, phase = 0) => (animate ? Math.sin(t * f + phase) * a : 0);
  switch (state) {
    case "IDLE": {
      // Routine desk work in gentle bursts (staggered by the per-worker phase): look at the screen
      // and type for a few seconds, then sit back and glance around. Idle is never frozen.
      const burst = animate ? smoothstep(0.55, 0.75, Math.sin(t * 0.31) * 0.5 + 0.5) : 0;
      headY = osc(0.6, 0.08) * (1 - burst);
      headX = 0.04 + burst * 0.09;
      armL = osc(10, 0.055) * burst;
      armR = osc(10, 0.055, Math.PI) * burst;
      break;
    }
    case "WORKING":
      bodyX = 0.07;
      headX = 0.13 + osc(2.1, 0.025);
      armL = osc(11, 0.07);
      armR = osc(11, 0.07, Math.PI);
      break;
    case "COLLABORATING": {
      // Partners visibly turn towards each other: the shoulders part of the way, the head the rest,
      // hands lifted off the keyboard as if mid-conversation.
      const yaw = clamp(partnerYaw ?? 0, -2.0, 2.0);
      bodyY = clamp(yaw * 0.55, -0.85, 0.85);
      headY = clamp(yaw - bodyY, -0.75, 0.75);
      headX = -0.04;
      armL = -0.42 + osc(3.1, 0.12);
      armR = -0.3 + osc(2.7, 0.1, 1.2);
      badgeS = BADGE_SCALE * (1.05 + osc(5, 0.1));
      break;
    }
    case "WAITING_APPROVAL":
      bodyX = -0.14;
      headX = -0.08;
      break;
    case "COMPLETED":
      bodyX = -0.07;
      headX = -0.03;
      headY = osc(0.8, 0.05);
      armL = -0.22;
      armR = -0.22;
      break;
    case "FAILED":
      // Slumped, head down, hands dropped off the keyboard.
      headX = 0.62;
      bodyX = 0.13;
      armL = 0.4;
      armR = 0.4;
      break;
    case "OFFLINE":
      headX = 0.22;
      break;
    default: {
      const never: never = state;
      throw new Error(`animateRig: unknown state ${String(never)}`);
    }
  }
  // What they are doing in an encounter takes precedence over what their state alone would show.
  // The fallback figure has fewer gestures: the document scene maps onto the ones it has.
  const raw = pose?.activity ?? "desk";
  const activity = raw === "presenting" ? "approval" : raw === "reviewing" || raw === "signing" ? "listening" : raw;
  const stand = pose?.stand ?? 0;
  const stride = pose?.stride ?? null;
  const carrying = pose?.carrying ?? false;
  const yaw = clamp(partnerYaw ?? 0, -2.2, 2.2);
  if (activity === "rising") {
    // Getting up means leaning forward over the feet first.
    headX = 0.04; headY = 0; bodyX = 0.03 + 0.26 * Math.sin(stand * Math.PI); bodyY = 0; armL = 0; armR = 0;
  } else if (activity === "walking") {
    headX = 0.03; headY = 0; bodyX = 0.03; bodyY = 0; armL = 0; armR = 0;
  } else if (activity === "talking") {
    bodyX = 0; bodyY = 0; headX = -0.02 + osc(2.4, 0.05); headY = clamp(yaw, -0.7, 0.7) + osc(1.3, 0.07);
  } else if (activity === "listening") {
    bodyX = 0; bodyY = clamp(yaw * 0.55, -0.85, 0.85); headY = clamp(yaw - bodyY, -0.75, 0.75); headX = -0.05 + osc(2.0, 0.045); armL = -0.14; armR = -0.14;
  } else if (activity === "calling") {
    bodyX = 0; bodyY = 0; headX = 0.02 + osc(1.9, 0.045); headY = osc(0.9, 0.13); armR = -0.12 + osc(2.2, 0.07);
  } else if (activity === "approval") {
    bodyX = -0.01; bodyY = 0; headX = -0.04; headY = clamp(yaw, -0.8, 0.8);
  }
  const raising = pose === null && state === "WAITING_APPROVAL";
  // A digital worker's reaction (figureProfile.ts), seated only, in this figure's fewer gestures: a cheer
  // or a wave raises the right hand (a wave waves it, gently), a scratch brings the left hand to the head,
  // waiting turns to the approver with the hands still. Reduced motion: only the turn, as a pose.
  const react = reaction && stand < 0.05 && (animate || reaction.kind === "await") ? reaction : null;
  if (react?.kind === "await") {
    const ry = clamp(react.yaw ?? 0, -1.3, 1.3);
    bodyY = ry * 0.35; headY = ry * 0.6; headX = -0.06; armL = 0; armR = 0;
  }

  const breathe = state !== "OFFLINE" ? osc(1.7, 0.006) : 0;
  const k = animate ? 1 - Math.exp(-dt * 6) : 1;
  st.headX += (headX - st.headX) * k;
  st.headY += (headY - st.headY) * k;
  st.bodyX += (bodyX - st.bodyX) * k;
  st.bodyY += (bodyY - st.bodyY) * k;
  st.armL += (armL - st.armL) * (animate ? 1 - Math.exp(-dt * 14) : 1);
  st.armR += (armR - st.armR) * k;
  st.breathe = breathe;
  st.badgeS += (badgeS - st.badgeS) * k;

  const bob = refs.legs ? poseLegs(refs.legs, 0.06, 0.125, stand, stride) : 0;
  if (refs.body) { refs.body.rotation.set(st.bodyX, st.bodyY, 0); refs.body.position.y = st.breathe + bob + pelvisY(stand) - SEATED_PELVIS; }
  if (refs.head) { refs.head.rotation.x = st.headX; refs.head.rotation.y = st.headY; }
  // Arms: choose where each should be, ease to it (cosmetic), then add the walking swing (pure).
  const A = refs.arms;
  const standing = stand > 0.5;
  const armK = animate ? 1 - Math.exp(-dt * 16) : 1;
  let lS: THREE.Quaternion = standing && A ? A.downL.shoulder : IDENTITY;
  let lF: THREE.Quaternion = standing && A ? A.downL.fore : _a.setFromAxisAngle(X_AXIS, st.armL);
  let rS: THREE.Quaternion = standing && A ? A.downR.shoulder : IDENTITY;
  let rF: THREE.Quaternion = standing && A ? A.downR.fore : _b.setFromAxisAngle(X_AXIS, st.armR);
  if (A) {
    if (react?.kind === "cheer" || react?.kind === "wave") {
      rS = A.raiseR.shoulder;
      rF = react.kind === "wave" ? _b.copy(A.raiseR.fore).multiply(_swing.setFromAxisAngle(X_AXIS, 0.22 * Math.sin(react.s * Math.PI * 2 * 1.8))) : A.raiseR.fore;
    } else if (react?.kind === "scratch") { lS = A.phoneL.shoulder; lF = A.phoneL.fore; }
    else if (raising) { rS = A.raiseR.shoulder; rF = A.raiseR.fore; }
    else if (activity === "approval") { rS = A.showR.shoulder; rF = A.showR.fore; }
    else if (carrying || activity === "talking") {
      rS = A.holdR.shoulder;
      rF = A.holdR.fore;
      // Talking with the free hand: a small open-hand movement.
      if (activity === "talking" && !carrying) rF = _b.copy(A.holdR.fore).multiply(_swing.setFromAxisAngle(X_AXIS, osc(3.1, 0.24)));
    }
    if (activity === "calling") { lS = A.phoneL.shoulder; lF = A.phoneL.fore; }
  }
  st.shoulderLQ.slerp(lS, armK);
  st.foreLQ.slerp(lF, armK);
  st.shoulderRQ.slerp(rS, armK);
  st.foreRQ.slerp(rF, armK);
  if (refs.shoulderL) {
    refs.shoulderL.quaternion.copy(st.shoulderLQ);
    if (stride !== null) refs.shoulderL.quaternion.premultiply(_swing.setFromAxisAngle(X_AXIS, SWING * Math.sin(stride + Math.PI)));
  }
  if (refs.shoulderR) {
    refs.shoulderR.quaternion.copy(st.shoulderRQ);
    if (stride !== null && !carrying) refs.shoulderR.quaternion.premultiply(_swing.setFromAxisAngle(X_AXIS, SWING * Math.sin(stride)));
  }
  if (refs.typingL) refs.typingL.quaternion.copy(st.foreLQ);
  if (refs.typingR) refs.typingR.quaternion.copy(st.foreRQ);
  if (refs.tablet) refs.tablet.visible = carrying;
  if (refs.headset) refs.headset.visible = activity === "calling";
  if (refs.badge) refs.badge.scale.setScalar(st.badgeS);
  st.posedFor = state;
}
