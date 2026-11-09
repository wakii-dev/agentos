/**
 * A digital worker's character on the rig (owner 2026-11-08): a subtle expression on its own face (a smile for a
 * step just finished, brows lifted for work just arrived, a natural blink) and its reactions (figureProfile.ts
 * `cueAt`: cheer, wave, await, and "scratch", drawn as a chin rest), laid over the pose humanRig.ts has already given the figure. People
 * blink too; they have no cue. Split from humanRig.ts to keep that file in its budget.
 *
 * Calm limits: every gesture is small, eased in and out and about a second long; a prominent one plays
 * only on a figure granted a slot (at most three on screen, PersonFigure); a slot taken away mid-gesture
 * eases it out rather than cutting it. Reduced motion: no gesture and no blink; a figure that waits still
 * faces its approver, as a pose. Nothing here changes where anyone is.
 */
import * as THREE from "three";
import { aimHand, reach, UP } from "./figureIk";
import { blinkAt, NO_CUE, PROMINENT, type Cue, type Reaction } from "./figureProfile";

/** What a figure carries from frame to frame for its character: cosmetic easing only. */
export interface CharacterState {
  /** The reaction being shown, its gate (0..1: eased in when granted, out when it ends or loses its slot), its last cue and the yaw to whom it is aimed at. */
  kind: Reaction | null;
  gate: number;
  cue: Cue;
  yaw: number | null;
  smile: number;
  attentive: number;
}
export const initialCharacter = (): CharacterState => ({ kind: null, gate: 0, cue: NO_CUE, yaw: null, smile: 0, attentive: 0 });

export interface FaceInput {
  id: string;
  cue: Cue;
  clock: number;
  dt: number;
  animate: boolean;
  offline: boolean;
}

/** The face, every frame the figure is on screen (held poses included: it is only uniforms). x blink, y smile, z brows. */
export function driveFace(face: THREE.Vector3, c: CharacterState, o: FaceInput): void {
  const k = o.animate ? 1 - Math.exp(-o.dt * 6) : 1;
  c.smile += ((o.cue.face === "smile" ? 1 : 0) - c.smile) * k;
  c.attentive += ((o.cue.face === "attentive" ? 1 : 0) - c.attentive) * k;
  // Offline: eyes half closed, at rest. A smile narrows the eyes already, so a blink on top of it is a lighter one.
  const shut = o.offline ? 0.55 : o.animate ? blinkAt(o.id, o.clock) * (1 - 0.4 * c.smile) : 0;
  face.set(shut, c.smile, c.attentive);
}

const smooth = (a: number, b: number, v: number) => { const u = THREE.MathUtils.clamp((v - a) / (b - a), 0, 1); return u * u * (3 - 2 * u); };
/** A one-off gesture's shape over its run: up quickly, held, down gently. */
const envelope = (u: number) => smooth(0, 0.28, u) * smooth(1, 0.62, u);

/**
 * How much of the current reaction to show now, after easing its gate (once per driven frame). A new
 * reaction waits for the shown one to ease out; the shown one keeps its last cue and aim meanwhile.
 */
export function reactionWeight(c: CharacterState, cue: Cue, granted: boolean, towardsYaw: number | null, dt: number, animate: boolean): number {
  const want = cue.reaction !== null && (granted || !PROMINENT.has(cue.reaction)) && (animate || cue.reaction === "await");
  const k = animate ? 1 - Math.exp(-dt * 8) : 1;
  if (c.kind !== null && c.kind !== cue.reaction) {
    c.gate += (0 - c.gate) * k;
    if (c.gate < 0.02) { c.gate = 0; c.kind = null; }
  } else {
    if (want) { c.kind = cue.reaction; c.cue = cue; c.yaw = towardsYaw; }
    c.gate += ((want ? 1 : 0) - c.gate) * k;
    if (c.gate < 0.02 && !want) { c.gate = 0; c.kind = null; }
  }
  if (c.kind === null) return 0;
  return c.gate * (c.kind === "await" ? 1 : envelope(c.cue.u));
}

export interface PostureDelta { chestYaw: number; headYaw: number; chestPitch: number; headPitch: number }

/** The upper body's part of the reaction: turned to the receiver or the approver, a lift of the chin for a cheer. */
export function reactionPosture(kind: Reaction | null, w: number, towardsYaw: number | null): PostureDelta {
  const yaw = THREE.MathUtils.clamp(towardsYaw ?? 0, -1.3, 1.3);
  switch (kind) {
    case "await": return { chestYaw: yaw * 0.35 * w, headYaw: yaw * 0.6 * w, chestPitch: -0.04 * w, headPitch: -0.12 * w };
    case "wave": return { chestYaw: yaw * 0.3 * w, headYaw: yaw * 0.55 * w, chestPitch: -0.03 * w, headPitch: -0.1 * w };
    case "cheer": return { chestYaw: 0, headYaw: 0, chestPitch: -0.05 * w, headPitch: -0.14 * w };
    // Leaning in a little more over the chin rest; the head's pitch stays soft (led-2: 0.46 rad stretched the neck).
    case "scratch": return { chestYaw: 0, headYaw: 0, chestPitch: 0.04 * w, headPitch: 0.03 * w };
    default: return { chestYaw: 0, headYaw: 0, chestPitch: 0, headPitch: 0 };
  }
}

/**
 * How far a hand keeps from the skin of the head (m): the fullest hair (figureLook.ts, volume 1.35, under 3 cm off
 * the scalp) and a little more. Review 2026-11-08: a hand raised to the head went into the hair.
 */
export const HEAD_CLEARANCE_M = 0.034;

/** The head as an ellipsoid in the model's rest space (figureLook.ts `BaseMesh.head`), and the bone that carries it. */
export interface HeadSpace { bone: THREE.Bone; boneInverse: THREE.Matrix4; centre: THREE.Vector3; radii: THREE.Vector3 }

const _m = new THREE.Matrix4();
const _mi = new THREE.Matrix4();
const _r = new THREE.Vector3();
const _c0 = new THREE.Vector3();

/**
 * How far a world point would have to move straight out from the head's centre to clear the head grown by
 * HEAD_CLEARANCE_M (world, m; written into `out`), and that distance (0: clear already). The head's own pose, its
 * pitch and turn included, from its bone this frame.
 */
export function outOfHead(hs: HeadSpace, world: THREE.Vector3, out: THREE.Vector3): number {
  _m.multiplyMatrices(hs.bone.matrixWorld, hs.boneInverse);
  _mi.copy(_m).invert();
  _c0.copy(hs.centre).applyMatrix4(_m);
  _r.copy(world).applyMatrix4(_mi).sub(hs.centre);
  const k = HEAD_CLEARANCE_M;
  const q = Math.hypot(_r.x / (hs.radii.x + k), _r.y / (hs.radii.y + k), _r.z / (hs.radii.z + k));
  out.copy(world).sub(_c0);
  const d = out.length();
  if (q >= 1 || d < 1e-6) { out.set(0, 0, 0); return 0; }
  // Along that line the grown head's surface is d / q from its centre.
  const push = d / Math.max(q, 0.2) - d;
  out.multiplyScalar(push / d);
  return push;
}

/**
 * An arm that may be raised to the head: its bones, where its fingers begin, and a few of its hand's own vertices (the
 * fingertips, the knuckles, the edge of the palm: `handProbes`), skinned as drawn, to tell where the hand really is.
 */
export interface RaisedArm { upper: THREE.Bone; fore: THREE.Bone; hand: THREE.Bone; fingers: THREE.Bone; body: THREE.SkinnedMesh; probes: readonly number[] }

/** What a figure's arms are made of (a Figure, an ArmRig). */
interface Arms {
  bones: { upperL: THREE.Bone; foreL: THREE.Bone; handL: THREE.Bone; upperR: THREE.Bone; foreR: THREE.Bone; handR: THREE.Bone };
  fingersL: THREE.Bone; fingersR: THREE.Bone; body: THREE.SkinnedMesh; probesL: readonly number[]; probesR: readonly number[];
}

/** One of a figure's arms as a `RaisedArm`: `side` +1 its left, -1 its right. */
export function armOf(a: Arms, side: number): RaisedArm {
  const b = a.bones;
  return side > 0
    ? { upper: b.upperL, fore: b.foreL, hand: b.handL, fingers: a.fingersL, body: a.body, probes: a.probesL }
    : { upper: b.upperR, fore: b.foreR, hand: b.handR, fingers: a.fingersR, body: a.body, probes: a.probesR };
}

/**
 * PURE over the mesh: the vertices of one hand (side "L" or "R") that stick out furthest from its wrist, per finger
 * joint: about forty, so a hand can be checked against the head every frame at the cost of forty skinned points.
 */
export function handProbes(g: THREE.BufferGeometry, skeleton: THREE.Skeleton, side: "L" | "R"): number[] {
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  const pos = g.getAttribute("position");
  const names = skeleton.bones.map((b) => b.name);
  const wrist = new THREE.Vector3().setFromMatrixPosition(skeleton.boneInverses[names.indexOf(`DEF-hand${side}`)].clone().invert());
  const byBone = new Map<string, { i: number; d: number }[]>();
  for (let i = 0; i < pos.count; i++) {
    let best = 0;
    let bw = -1;
    for (let k = 0; k < 4; k++) { const w = wgt.getComponent(i, k); if (w > bw) { bw = w; best = idx.getComponent(i, k); } }
    const name = names[best] ?? "";
    if (!name.endsWith(side) || !/hand|f_|thumb/.test(name)) continue;
    const list = byBone.get(name) ?? [];
    list.push({ i, d: wrist.distanceTo(new THREE.Vector3().fromBufferAttribute(pos, i)) });
    byBone.set(name, list);
  }
  const out: number[] = [];
  for (const [name, list] of byBone) {
    list.sort((a, b) => b.d - a.d);
    out.push(...list.slice(0, /03/.test(name) ? 4 : 2).map((v) => v.i));
  }
  return out;
}

/**
 * Under the chin, in the head's own frame (it follows a bowed or turned head): the point the resting hand meets, a
 * little to the hand's own `side` of the centre line (+1 the head's left), and the way that hand points from wrist to
 * knuckles (up and a little back). The jaw is the bottom of the head's box (figureLook.ts `head`), its tip about
 * 4–7 cm forward of the centre.
 */
export function chinOf(hs: HeadSpace, side: number, outChin: THREE.Vector3, outAlong: THREE.Vector3): void {
  _m.multiplyMatrices(hs.bone.matrixWorld, hs.boneInverse);
  outChin.set(hs.centre.x + side * CHIN.across, hs.centre.y - hs.radii.y - CHIN.below, hs.centre.z + CHIN.forward).applyMatrix4(_m);
  outAlong.set(-side * CHIN.along[0], CHIN.along[1], CHIN.along[2]).transformDirection(_m);
}

/**
 * The chin rest's numbers (m and directions; side +1). `below`: where the hand's top meets the jaw, under the head box's
 * bottom; `forward`: the chin's tip ahead of the head's centre; `along`: wrist to knuckles, head frame; `pole`: the
 * elbow's bend (down, forward, out to its own side), as low and as far onto the desk as the arm reaches (seated, the
 * elbow ends about 9 cm over the desk top at its front edge).
 */
export const CHIN = { across: 0.006, below: 0, forward: 0.05, along: [0.12, 0.8, -0.35], pole: [1, 0.75, 0.4] } as const;

const _cn = new THREE.Vector3();
const _al = new THREE.Vector3();
const _nk = new THREE.Vector3();

/** The highest of a hand's vertices (`handProbes`, skinned as drawn) over the jaw, in the head's rest frame (m from its centre); -Infinity if none is under the jaw. */
function topUnderJaw(hs: HeadSpace, a: RaisedArm): number {
  a.upper.updateWorldMatrix(true, true);
  a.body.updateWorldMatrix(true, false);
  _m.multiplyMatrices(hs.bone.matrixWorld, hs.boneInverse);
  _mi.copy(_m).invert();
  let top = -Infinity;
  for (const i of a.probes) {
    a.body.getVertexPosition(i, _pt).applyMatrix4(a.body.matrixWorld).applyMatrix4(_mi).sub(hs.centre);
    if (Math.abs(_pt.x) < hs.radii.x && _pt.z > -0.02) top = Math.max(top, _pt.y);
  }
  return top;
}

/**
 * A thoughtful chin rest (the FAILED gesture, led-2: a hand to the temple read as a head-scratch or as a hand through
 * the skull in two reviews): the arm on `side`'s own side, so it never crosses the face and is seen down to the elbow,
 * the elbow down towards the desk (`pole`), the curled hand under the chin. `w` 0..1 eases it in from where the pose left
 * the hand. The hand's own vertices are walked down until its top just meets the jaw (the bottom of the head's box):
 * a hand's size differs per person, and its curled fingers would otherwise go up into the jaw.
 */
export function chinRest(hs: HeadSpace, a: RaisedArm, side: number, pole: THREE.Vector3, w = 1): void {
  if (w < 1e-3) return;
  chinOf(hs, side, _cn, _al);
  const palm = a.hand.getWorldPosition(_wr).distanceTo(a.fingers.getWorldPosition(_nk));
  const goal = _cn.clone().addScaledVector(_al, -palm);
  lift(a.upper, a.fore, a.hand, a.fingers, goal, w, pole, _al);
  if (w < 0.5) return;
  const jaw = -hs.radii.y - CHIN.below;
  for (let i = 0; i < 3; i++) {
    const over = topUnderJaw(hs, a) - jaw;
    if (Math.abs(over) < 0.002 || !Number.isFinite(over)) return;
    // Down (or up) along the head's own up.
    _push.set(0, 1, 0).transformDirection(_m).multiplyScalar(-over);
    goal.add(_push);
    reach(a.upper, a.fore, a.hand, goal, pole);
    aimHand(a.hand, a.fingers, _al);
  }
}

const _push = new THREE.Vector3();
const _best = new THREE.Vector3();
const _wr = new THREE.Vector3();
const _pt = new THREE.Vector3();

/** The deepest a raised hand goes into the head grown by its clearance (m), and the push that takes it out (world). */
export function handInHead(hs: HeadSpace, a: RaisedArm, out: THREE.Vector3): number {
  a.body.updateWorldMatrix(true, false);
  let worst = 0;
  _best.set(0, 0, 0);
  for (const i of a.probes) {
    a.body.getVertexPosition(i, _pt).applyMatrix4(a.body.matrixWorld);
    const d = outOfHead(hs, _pt, _push);
    if (d > worst) { worst = d; _best.copy(_push); }
  }
  out.copy(_best);
  return worst;
}

/** After an arm has been posed near the head: move its wrist out until hand and fingers clear the hair, re-aiming the fingers. */
export function clearHead(hs: HeadSpace, a: RaisedArm, pole: THREE.Vector3, aim: THREE.Vector3 | null): void {
  for (let i = 0; i < 3; i++) {
    a.upper.updateWorldMatrix(true, true);
    const d = handInHead(hs, a, _push);
    if (d < 1e-4) return;
    a.hand.getWorldPosition(_wr);
    reach(a.upper, a.fore, a.hand, _wr.addScaledVector(_push, 1.1).clone(), pole);
    if (aim) aimHand(a.hand, a.fingers, aim);
  }
}

/** The arms as the rig needs them: the bones, and the figure's own axes this frame (world). */
export interface ArmRig {
  bones: { head: THREE.Bone; upperL: THREE.Bone; foreL: THREE.Bone; handL: THREE.Bone; upperR: THREE.Bone; foreR: THREE.Bone; handR: THREE.Bone };
  fingersL: THREE.Bone;
  fingersR: THREE.Bone;
  /** The body, and the vertices of each hand that tell where it is (`handProbes`): a raised hand keeps them clear of the head. */
  body: THREE.SkinnedMesh;
  probesL: readonly number[];
  probesR: readonly number[];
  headSpace: HeadSpace;
  /** The figure's left (+x of its root) and forward, world. */
  left: THREE.Vector3;
  fwd: THREE.Vector3;
  /** Where the hands rest still on the desk, world. */
  restL: THREE.Vector3;
  restR: THREE.Vector3;
}

const _h = new THREE.Vector3();
const _s = new THREE.Vector3();
const _t = new THREE.Vector3();
const _p = new THREE.Vector3();
const _d = new THREE.Vector3();

/** One arm from where the pose put its hand towards `target`, by `w` (0 leaves it where it is). */
function lift(upper: THREE.Bone, fore: THREE.Bone, hand: THREE.Bone, fingers: THREE.Bone, target: THREE.Vector3, w: number, pole: THREE.Vector3, aim: THREE.Vector3 | null): void {
  if (w < 1e-3) return;
  hand.getWorldPosition(_h);
  reach(upper, fore, hand, _t.copy(_h).lerp(target, w), pole);
  if (aim) aimHand(hand, fingers, aim);
}

/**
 * The hands' part, after the pose has placed them: a cheer raises the right hand a little above the
 * shoulder; a wave lifts the hand on the receiver's side beside the head and waves it twice, gently; a
 * scratch (a step just failed) is a chin rest on the viewer's side (`chinRest`); waiting rests both hands still.
 * A raised hand then keeps clear of the head and its hair (`clearHead`).
 */
export function reactionHands(a: ArmRig, kind: Reaction | null, w: number, cue: Cue, towardsYaw: number | null, viewerLeft: boolean): void {
  if (kind === null || w < 1e-3) return;
  const { bones: b, left, fwd } = a;
  const armL = armOf(a, 1);
  const armR = armOf(a, -1);
  const raise = (arm: RaisedArm, target: THREE.Vector3, pole: THREE.Vector3, aim: THREE.Vector3 | null) => {
    lift(arm.upper, arm.fore, arm.hand, arm.fingers, target, w, pole, aim);
    clearHead(a.headSpace, arm, pole, aim);
  };
  if (kind === "await") {
    lift(b.upperR, b.foreR, b.handR, a.fingersR, a.restR, w, _p.copy(left).multiplyScalar(-0.5).addScaledVector(UP, -1), null);
    lift(b.upperL, b.foreL, b.handL, a.fingersL, a.restL, w, _p.copy(left).multiplyScalar(0.5).addScaledVector(UP, -1), null);
    return;
  }
  if (kind === "cheer") {
    b.upperR.getWorldPosition(_s);
    _t.copy(_s).addScaledVector(UP, 0.28).addScaledVector(fwd, 0.14).addScaledVector(left, -0.1);
    raise(armR, _t.clone(), _p.copy(left).multiplyScalar(-0.9).addScaledVector(UP, -0.3).clone(), UP);
    return;
  }
  if (kind === "wave") {
    // The hand nearer the receiver: a positive yaw is to the figure's left.
    const onLeft = (towardsYaw ?? 0) >= 0;
    const side = onLeft ? 1 : -1;
    const arm = onLeft ? armL : armR;
    arm.upper.getWorldPosition(_s);
    const sway = 0.04 * Math.sin(cue.s * Math.PI * 2 * 1.8);
    _t.copy(_s).addScaledVector(UP, 0.24).addScaledVector(fwd, 0.12).addScaledVector(left, side * (0.16 + sway));
    _d.copy(UP).addScaledVector(left, side * 0.25);
    raise(arm, _t.clone(), _p.copy(left).multiplyScalar(side * 0.9).addScaledVector(UP, -0.4).clone(), _d.clone());
    return;
  }
  // "scratch" (figureProfile.ts, a step just failed): the chin rest on the viewer's side, eased in and out with the
  // reaction. It replaced a hand to the temple after two reviews (led-2): that read as a hand through the skull.
  const side = viewerLeft ? 1 : -1;
  chinRest(a.headSpace, side < 0 ? armR : armL, side, chinPole(left, fwd, side, _p), w);
}

/** The pole of a chin-resting arm: the elbow down, forward onto the desk and a little out to its own side. */
export function chinPole(left: THREE.Vector3, fwd: THREE.Vector3, side: number, out: THREE.Vector3): THREE.Vector3 {
  const [down, ahead, aside] = CHIN.pole;
  return out.copy(UP).multiplyScalar(-down).addScaledVector(fwd, ahead).addScaledVector(left, side * aside);
}
