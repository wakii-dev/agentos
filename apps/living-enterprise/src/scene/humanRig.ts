/**
 * Everyone on the floor, digital or human, on one licensed rig: public/models/worker.glb (Quaternius
 * Universal Animation Library, CC0 1.0; see public/models/LICENSE). figureLook.ts dresses them.
 *
 * Where someone is and what they are doing comes from encounters.ts and is a pure function of
 * (mission, tMs): the walk clip's time comes from distance walked, sit/stand from the stand amount.
 * Only idle breathing and desk fidgets follow the clock, and they hold no state either.
 */
import * as THREE from "three";
import { clone as cloneSkinned } from "three/addons/utils/SkeletonUtils.js";
import type { WorkerState } from "@/domain/types";
import type { WorkerPose } from "./encounters";
import { DETAIL_MAT, detailsOf, dressOf, paperGeometry, PAPER_MAT, PHONE_MAT, prepareBase } from "./figureLook";
import { aimHand, reach, rotateWorld, UP, walkLegs } from "./figureIk";
import { deskHabit, TYPING, type DeskHabit } from "./figureProfile";
import { bodyMaterial } from "./figureShader";
import type { Person } from "./people";
import { geo } from "./sceneMaterials";

export const FIGURE_URL = `${import.meta.env.BASE_URL}models/worker.glb`;

const CLIPS = ["Walk_Loop", "Idle_Loop", "Idle_Talking_Loop", "Sitting_Exit", "Sitting_Idle_Loop", "Sitting_Talking_Loop"] as const;
type ClipName = (typeof CLIPS)[number];

/** Seated, the clips put the hips this far behind the feet: the person is moved forward to sit on the chair. */
const SEAT_Z = 0.46;

interface Bones {
  spine: THREE.Bone; chest: THREE.Bone; neck: THREE.Bone; head: THREE.Bone;
  thighL: THREE.Bone; shinL: THREE.Bone; footL: THREE.Bone; toeL: THREE.Bone;
  thighR: THREE.Bone; shinR: THREE.Bone; footR: THREE.Bone; toeR: THREE.Bone;
  upperL: THREE.Bone; foreL: THREE.Bone; handL: THREE.Bone;
  upperR: THREE.Bone; foreR: THREE.Bone; handR: THREE.Bone;
}

export interface Figure {
  root: THREE.Group;
  body: THREE.SkinnedMesh;
  mixer: THREE.AnimationMixer;
  actions: Record<ClipName, THREE.AnimationAction>;
  weights: Record<ClipName, number>;
  bones: Bones;
  /** Heel to toe in the rest pose, with the sole flat on the floor. */
  footRest: THREE.Vector3;
  /** Where the fingers begin: aiming the hand needs a point along it. */
  fingersR: THREE.Bone;
  fingersL: THREE.Bone;
  doc: THREE.Mesh;
  pen: THREE.Mesh;
  phone: THREE.Mesh;
  /** A person's coffee, in hand for the coffee habit (KINDS: people only). */
  mug: THREE.Mesh;
  headset: THREE.Mesh;
  /** The bones posed after the mixer, and what the mixer last gave them. */
  posed: THREE.Bone[];
  clipPose: THREE.Quaternion[];
  material: THREE.MeshStandardMaterial;
  /** Stable per person: nobody moves in unison. */
  phase: number;
  tick: number;
  frozen: boolean; // this frame left the pose as it was (far, seated): nothing to recompute (viewCull.ts)
  /** Posed at least once: its world matrices hang under its desk (until then they are the model's, at the origin). */
  driven: boolean;
}

/** Attach to a bone with the child authored in the model's rest space. */
function attach(bone: THREE.Bone, skeleton: THREE.Skeleton, child: THREE.Object3D): void {
  const holder = new THREE.Group();
  holder.matrixAutoUpdate = false;
  holder.matrix.copy(skeleton.boneInverses[skeleton.bones.indexOf(bone)]);
  holder.add(child);
  bone.add(holder);
}

const CURL = [0.28, 0.5, 0.34];

const trimmed = new WeakMap<THREE.AnimationClip[], Map<string, THREE.AnimationClip>>();
/**
 * Only what the office shows: bone rotations, plus the hips' travel. The rig's position and scale
 * tracks are constant, and three in every four tracks on a person would otherwise be evaluated for nothing.
 */
function trimmedClip(animations: THREE.AnimationClip[], name: ClipName): THREE.AnimationClip {
  const byName = trimmed.get(animations) ?? new Map<string, THREE.AnimationClip>();
  trimmed.set(animations, byName);
  const hit = byName.get(name);
  if (hit) return hit;
  const clip = THREE.AnimationClip.findByName(animations, name);
  if (!clip) throw new Error(`humanRig: the model has no clip "${name}"`);
  const keep = clip.tracks.filter((t) => !/f_|thumb/.test(t.name) && (t.name.endsWith(".quaternion") || /^(DEF-hips|root)\.position$/.test(t.name)));
  const out = new THREE.AnimationClip(name, clip.duration, keep);
  byName.set(name, out);
  return out;
}

export function buildFigure(scene: THREE.Object3D, animations: THREE.AnimationClip[], person: Person, offline: boolean): Figure {
  const base = prepareBase(scene);
  const dress = dressOf(person, offline);
  const root = cloneSkinned(scene) as THREE.Group;
  const originals: THREE.SkinnedMesh[] = [];
  root.traverse((o) => { if ((o as THREE.SkinnedMesh).isSkinnedMesh) originals.push(o as THREE.SkinnedMesh); });
  const skeleton = originals[0].skeleton;

  // Everyone shares the one geometry; who they are is in their material.
  const material = bodyMaterial(dress, base.head);
  const body = new THREE.SkinnedMesh(base.geometry, material);
  body.bind(skeleton, originals[0].bindMatrix);
  // People cast nothing into the sun's shadow map (Stage 6B r2, LOOK): it converges once and freezes,
  // and a moving caster would keep it re-rendering. A foot shadow grounds whoever stands (PersonFigure).
  body.castShadow = false;
  body.frustumCulled = false;
  // The hit test is a simple proxy (see PersonFigure): testing a skinned mesh per pointer move is far too slow.
  body.raycast = () => {};
  originals[0].parent?.add(body);
  for (const m of originals) m.parent?.remove(m);

  const find = (name: string) => {
    const b = skeleton.getBoneByName(name);
    if (!b) throw new Error(`humanRig: the rig has no bone "${name}"`);
    return b;
  };
  const bones: Bones = {
    // The loader strips dots from bone names: DEF-spine.002 arrives as DEF-spine002.
    spine: find("DEF-spine002"), chest: find("DEF-spine003"), neck: find("DEF-neck"), head: find("DEF-head"),
    thighL: find("DEF-thighL"), shinL: find("DEF-shinL"), footL: find("DEF-footL"), toeL: find("DEF-toeL"),
    thighR: find("DEF-thighR"), shinR: find("DEF-shinR"), footR: find("DEF-footR"), toeR: find("DEF-toeR"),
    upperL: find("DEF-upper_armL"), foreL: find("DEF-forearmL"), handL: find("DEF-handL"),
    upperR: find("DEF-upper_armR"), foreR: find("DEF-forearmR"), handR: find("DEF-handR"),
  };

  const details = detailsOf(base, person, dress, offline);
  const noHit = () => {};
  const add = (bone: THREE.Bone, g: THREE.BufferGeometry, mat: THREE.Material) => {
    const m = new THREE.Mesh(g, mat);
    m.raycast = noHit;
    attach(bone, skeleton, m);
    return m;
  };
  add(bones.head, details.head, DETAIL_MAT);
  const headset = add(bones.head, details.headset, DETAIL_MAT);
  headset.visible = false;

  const doc = new THREE.Mesh(paperGeometry(), PAPER_MAT);
  doc.visible = false;
  doc.raycast = noHit;
  root.add(doc);
  const pen = new THREE.Mesh(geo.cylinder(0.004, 0.004, 0.14, 6), PHONE_MAT);
  pen.visible = false;
  pen.raycast = noHit;
  root.add(pen);
  const phone = new THREE.Mesh(geo.box(0.07, 0.145, 0.012), PHONE_MAT);
  phone.visible = false;
  phone.raycast = noHit;
  root.add(phone);
  const mug = new THREE.Mesh(geo.cylinder(0.04, 0.034, 0.09, 12), PAPER_MAT);
  mug.visible = false;
  mug.raycast = noHit;
  root.add(mug);

  // Fingers keep one relaxed curl and leave the clips: hands read better, and the mixer has a third of the work.
  for (const b of skeleton.bones) {
    const m = /(f_\w+|thumb)0([123])/.exec(b.name);
    if (m) b.rotateX(CURL[Number(m[2]) - 1] * (m[1].startsWith("thumb") ? 0.35 : 1));
  }

  const mixer = new THREE.AnimationMixer(root);
  const actions = {} as Record<ClipName, THREE.AnimationAction>;
  const weights = {} as Record<ClipName, number>;
  for (const name of CLIPS) {
    const clip = trimmedClip(animations, name);
    const a = mixer.clipAction(clip);
    a.setEffectiveTimeScale(0);
    a.setEffectiveWeight(0);
    actions[name] = a;
    weights[name] = 0;
  }
  root.scale.setScalar(person.look.build === "a" ? 1 : 0.97);
  const phase = (person.id.split("").reduce((s, c) => s + c.charCodeAt(0), 0) % 97) / 7;
  const posed = Object.values(bones);
  const restOf = (b: THREE.Bone) => new THREE.Vector3().setFromMatrixPosition(skeleton.boneInverses[skeleton.bones.indexOf(b)].clone().invert());
  const footRest = restOf(bones.toeL).sub(restOf(bones.footL)).setX(0).normalize();
  const fingersR = find("DEF-f_middle01R");
  const fingersL = find("DEF-f_middle01L");
  return { root, body, mixer, actions, weights, bones, posed, clipPose: posed.map((b) => b.quaternion.clone()), doc, phone, mug, pen, headset, material, footRest, fingersR, fingersL, phase, tick: phase | 0, frozen: false, driven: false };
}

/**
 * Does this frame hold the figure's last pose (skeleton and world matrices frozen, viewCull.ts)? Only
 * at the desk, on a held drive, between updates, and never before its first update: a figure just
 * mounted (a floor coming into view) still has the model's own matrices, at the origin, so holding it
 * would draw a floor-1 person at ground-floor height until its first update (Gate 6B e2e, floors.spec).
 */
export function holdsPose(f: Pick<Figure, "tick" | "driven">, atDesk: boolean, hold: number): boolean {
  return f.driven && atDesk && hold > 1 && f.tick % hold !== 0;
}

const _q = new THREE.Quaternion();
const _c = new THREE.Vector3();
const _t = new THREE.Vector3();
const _e = new THREE.Vector3();
const _pole = new THREE.Vector3();
const _right = new THREE.Vector3();
const _fwd = new THREE.Vector3();

/** Small desk behaviours by kind (typing, reading, a call, a coffee): figureProfile.ts. */
export type { DeskHabit } from "./figureProfile";

export interface DriveInput {
  pose: WorkerPose | null;
  state: WorkerState;
  human: boolean;
  /** Wall-clock seconds; used only for breathing and fidgets. */
  clock: number;
  dt: number;
  animate: boolean;
  /** Who to face, relative to their own facing; null for nobody. */
  lookYaw: number | null;
  /** Far away and at the desk: skip the posture and arm work. */
  far: boolean;
  /** At the desk, the pose is recomputed one frame in `hold` and held in between (1: every frame; default 4 when `far`). */
  hold?: number;
  /** Where the viewer is: a carried page turns a little towards them. */
  viewer: THREE.Vector3;
}

const wrap = (t: number, d: number) => ((t % d) + d) % d;

/** Root space, seated (the root is moved SEAT_Z forward of the chair). Keyboard: top y 0.773, seat-local z 0.48..0.62. */
const DESK_TOP = 0.76;
const KEYS_Y = 0.795;
const HANDS_Z = 0.4 - SEAT_Z;
/** The seated clip hunches forward over the lap: sit people up, or their heads hang in front of them. */
const SIT_UP_SPINE = 0.2;
const SIT_UP_NECK = 0.2;
const SIT_UP_HEAD = 0.14;

export function driveFigure(f: Figure, o: DriveInput): void {
  const pose = o.pose;
  const activity = pose?.activity ?? "desk";
  const stand = pose?.stand ?? 0;
  const atDesk = activity === "desk";
  f.tick++;
  const hold = o.hold ?? (o.far ? 4 : 1);
  if ((f.frozen = holdsPose(f, atDesk, hold))) return;
  f.driven = true;

  // ── Clip: walking and rising are pure functions of the pose ─────────────────────────────
  const clock = o.animate ? o.clock + f.phase : 0;
  let clip: ClipName;
  let time: number;
  let instant = false;
  if (activity === "walking" && pose?.stride != null) {
    clip = "Walk_Loop";
    time = wrap(pose.stride / (Math.PI * 2), 1) * f.actions[clip].getClip().duration;
    instant = true;
  } else if (activity === "rising") {
    clip = "Sitting_Exit";
    time = stand * f.actions[clip].getClip().duration;
    instant = true;
  } else if (stand > 0.5) {
    clip = activity === "talking" ? "Idle_Talking_Loop" : "Idle_Loop";
    time = wrap(clock, f.actions[clip].getClip().duration);
  } else {
    clip = activity === "calling" ? "Sitting_Talking_Loop" : "Sitting_Idle_Loop";
    time = wrap(clock, f.actions[clip].getClip().duration);
  }
  const k = o.animate && !instant ? 1 - Math.exp(-o.dt * 8) : 1;
  for (const name of CLIPS) {
    const goal = name === clip ? 1 : 0;
    const w = Math.abs(goal - f.weights[name]) < 0.01 ? goal : f.weights[name] + (goal - f.weights[name]) * k;
    f.weights[name] = w;
    const a = f.actions[name];
    a.enabled = w > 0;
    a.setEffectiveWeight(w);
    if (name === clip) a.time = time;
  }
  // The mixer writes a bone only when the clip's value for it changed, so whatever we did to a bone
  // last frame has to be undone first: otherwise a held pose folds further forward on every frame.
  for (let i = 0; i < f.posed.length; i++) f.posed[i].quaternion.copy(f.clipPose[i]);
  f.mixer.update(0);
  for (let i = 0; i < f.posed.length; i++) f.clipPose[i].copy(f.posed[i].quaternion);

  // Seated, the rig's hips sit well behind its feet: bring the whole person forward onto the chair.
  f.root.position.set(0, 0, SEAT_Z * (1 - stand));
  f.root.updateMatrixWorld(true);
  if (activity === "walking") walkLegs(f);
  f.doc.visible = false;
  f.phone.visible = false;
  f.mug.visible = false;
  f.pen.visible = false;
  f.headset.visible = activity === "calling";
  if (o.far && atDesk) return;

  // ── Posture ─────────────────────────────────────────────────────────────────────────────
  f.root.getWorldQuaternion(_q);
  _right.set(1, 0, 0).applyQuaternion(_q);
  _fwd.set(0, 0, 1).applyQuaternion(_q);
  const yaw = THREE.MathUtils.clamp(o.lookYaw ?? 0, -2.2, 2.2);
  const toViewer = f.root.worldToLocal(_t.copy(o.viewer));
  const pageYaw = THREE.MathUtils.clamp(Math.atan2(toViewer.x, toViewer.z), -1.05, 1.05);
  const viewerLeft = toViewer.x >= 0;
  const osc = (rate: number, amp: number, ph = 0) => (o.animate ? Math.sin(o.clock * rate + f.phase + ph) * amp : 0);
  const habit: DeskHabit = atDesk && o.state !== "FAILED" && o.state !== "OFFLINE"
    ? (o.state === "WORKING" || o.state === "COLLABORATING" ? "typing" : o.animate ? deskHabit(o.human, f.phase, o.clock) : "still")
    : "still";
  // KINDS: an AI types quicker, smaller and steadier than a person; a person's coffee comes up to the lips now and then.
  const cadence = TYPING[o.human ? "human" : "ai"];
  const sipping = habit === "coffee" && o.animate && ((o.clock * 0.3 + f.phase) % 1) < 0.28;
  let chestYaw = 0;
  let headYaw = 0;
  let chestPitch = 0;
  let headPitch = 0;
  if (activity === "listening" || activity === "reviewing" || activity === "signing" || activity === "handing" || activity === "receiving") {
    chestYaw = THREE.MathUtils.clamp(yaw * 0.5, -0.8, 0.8);
    headYaw = THREE.MathUtils.clamp(yaw - chestYaw, -0.75, 0.75);
    headPitch = activity === "signing" ? 0.26 + osc(5, 0.14) : activity === "reviewing" ? 0.12 + osc(0.9, 0.04) : activity === "handing" || activity === "receiving" ? osc(4.2, 0.11) : osc(2, 0.05);
    chestPitch = activity === "reviewing" ? 0.06 : 0;
  } else if (activity === "talking" || activity === "presenting" || activity === "approval") {
    headYaw = THREE.MathUtils.clamp(yaw, -0.7, 0.7) + osc(1.3, 0.06);
    // A visitor waiting holds still; once the decision lands, a nod.
    headPitch = activity === "presenting" ? (pose?.carrying ? 0.12 : 0.05 + osc(4.2, 0.11)) : osc(2.4, 0.05);
  } else if (activity === "calling") {
    headYaw = osc(0.9, 0.12);
    headPitch = 0.04 + osc(1.9, 0.04);
  } else if (atDesk) {
    if (o.state === "FAILED") {
      // Leaning in over the problem, head shaking slowly, a hand to the forehead (see Hands).
      chestPitch = 0.24;
      headPitch = 0.46;
      headYaw = osc(1.5, 0.16);
    } else if (o.state === "COMPLETED") {
      chestPitch = -0.08;
      headPitch = -0.05;
    } else if (o.state === "COLLABORATING" && o.lookYaw !== null) {
      chestYaw = THREE.MathUtils.clamp(yaw * 0.5, -0.8, 0.8);
      headYaw = THREE.MathUtils.clamp(yaw - chestYaw, -0.75, 0.75);
    } else if (habit === "typing") {
      chestPitch = 0.09;
      headPitch = 0.16 + osc(2.1, cadence.head);
    } else if (habit === "reading") {
      chestPitch = 0.05;
      headYaw = -0.28;
      headPitch = 0.42 + osc(0.7, 0.03);
    } else if (habit === "coffee") {
      headPitch = sipping ? -0.12 : 0.05;
      headYaw = sipping ? 0 : osc(0.5, 0.18);
    } else {
      headYaw = osc(0.45, 0.14);
    }
  }
  const seated = 1 - stand;
  rotateWorld(f.bones.chest, UP, chestYaw);
  rotateWorld(f.bones.spine, _right, chestPitch - SIT_UP_SPINE * seated);
  f.bones.spine.updateWorldMatrix(false, true);
  rotateWorld(f.bones.neck, _right, -SIT_UP_NECK * seated);
  f.bones.neck.updateWorldMatrix(false, true);
  headPitch -= SIT_UP_HEAD * seated;
  rotateWorld(f.bones.head, UP, headYaw);
  f.bones.head.updateWorldMatrix(false, false);
  rotateWorld(f.bones.head, _right, headPitch);
  f.bones.head.updateWorldMatrix(false, true);

  // ── Hands ───────────────────────────────────────────────────────────────────────────────
  // Targets are the furniture's, in metres: a shorter person's hands still go to the same keyboard.
  const size = f.root.scale.x;
  const toWorld = (x: number, y: number, z: number) => f.root.localToWorld(_t.set(x / size, y / size, z / size));
  const poleDown = _pole.set(0, -1, 0).addScaledVector(_fwd, -0.25);
  const seatedChest = stand < 0.5;
  const reachR = (x: number, y: number, z: number) => { const out = _right.clone().multiplyScalar(-0.5).add(poleDown); reach(f.bones.upperR, f.bones.foreR, f.bones.handR, toWorld(x, y, z).clone(), out); };
  const reachL = (x: number, y: number, z: number) => { const out = _right.clone().multiplyScalar(0.5).add(poleDown); reach(f.bones.upperL, f.bones.foreL, f.bones.handL, toWorld(x, y, z).clone(), out); };
  // Fingers forward and a little down: on the keys, or on the page.
  const onDesk = _fwd.clone().addScaledVector(UP, -0.34);
  const showDoc = (x: number, y: number, z: number, tilt: number) => {
    f.doc.visible = true;
    f.doc.position.set(x / size, y / size, z / size);
    // Held pages turn towards whoever is watching, so they read as a page and not as an edge.
    f.doc.rotation.set(tilt, Math.abs(tilt) < 1 ? pageYaw : 0, 0);
  };
  /** A page lying flat on the desk beside the keyboard, in root space. */
  const pageOnDesk = (x: number) => showDoc(x, DESK_TOP + 0.006, HANDS_Z + 0.18, -Math.PI / 2);
  const carrying = pose?.carrying ?? false;
  /** Reach for the page across the gap: `towards` the other person, chest high. */
  const across = (look: readonly [number, number]) => {
    f.bones.chest.getWorldPosition(_c);
    const toward = _e.set(look[0] - _c.x, 0, look[1] - _c.z).normalize().clone();
    const out = _c.clone().addScaledVector(toward, 0.46);
    out.y = 1.02;
    reach(f.bones.upperR, f.bones.foreR, f.bones.handR, out, _right.clone().multiplyScalar(-0.5).add(poleDown));
    aimHand(f.bones.handR, f.fingersR, toward);
    return { out, toward };
  };
  const typing = (kx: number, phase: number) => {
    const y = KEYS_Y + osc(cadence.rate, cadence.lift, phase);
    const z = HANDS_Z + osc(cadence.rate * 0.67, cadence.travel, phase * 1.7);
    return [kx, y, z] as const;
  };

  if (activity === "calling") {
    // Hand to the headset: the left hand up beside the ear; the other hand talks.
    f.bones.head.getWorldPosition(_c);
    const ear = _c.clone().addScaledVector(_right, 0.13).addScaledVector(UP, 0.03).addScaledVector(_fwd, 0.08);
    reach(f.bones.upperL, f.bones.foreL, f.bones.handL, ear, _right.clone().multiplyScalar(0.9).addScaledVector(UP, -0.4));
    if (seatedChest) { reachR(-0.22, KEYS_Y + 0.05 + osc(2.3, 0.03), HANDS_Z + osc(1.7, 0.03)); aimHand(f.bones.handR, f.fingersR, onDesk); }
  } else if (carrying) {
    if (seatedChest) {
      // Received: down on the desk in front of them, one hand on it.
      pageOnDesk(-0.3);
      reachR(-0.28, KEYS_Y, HANDS_Z + 0.02);
      aimHand(f.bones.handR, f.fingersR, onDesk);
      reachL(0.13, KEYS_Y, HANDS_Z);
      aimHand(f.bones.handL, f.fingersL, onDesk);
    } else if (activity === "walking" || activity === "rising") {
      // Carried at the side of the chest, as anyone carries a page: the other arm swings free.
      reachR(-0.2, 1.08, 0.16);
      showDoc(-0.16, 1.16, 0.2, -0.28);
    } else {
      // Standing with it: held out at chest height, turned towards whoever is reading it.
      reachR(-0.13, 1.14, 0.24);
      showDoc(-0.08, 1.22, 0.3, -0.42);
    }
  } else if (activity === "receiving" && pose?.look) {
    across(pose.look);
  } else if (activity === "handing" && pose?.look) {
    // The signed page held out across the desk, towards whoever is waiting for it.
    const { out, toward } = across(pose.look);
    f.doc.visible = true;
    f.doc.position.copy(f.root.worldToLocal(out.clone().addScaledVector(toward, 0.16)));
    f.doc.rotation.set(-1.1, Math.atan2(toward.x, toward.z), 0);
    reachL(0.17, KEYS_Y, HANDS_Z);
    aimHand(f.bones.handL, f.fingersL, onDesk);
  } else if (atDesk && o.state === "FAILED" && seatedChest) {
    // A hand to the temple on the side away from the viewer, so the arm does not cross the face;
    // the other hand stays on the desk.
    f.bones.head.getWorldPosition(_c);
    const away = viewerLeft ? -1 : 1;
    const temple = _c.clone().addScaledVector(UP, 0.13).addScaledVector(_fwd, 0.08).addScaledVector(_right, away * 0.11);
    const elbow = _right.clone().multiplyScalar(away * 0.9).addScaledVector(UP, -0.4);
    if (viewerLeft) {
      reach(f.bones.upperR, f.bones.foreR, f.bones.handR, temple, elbow);
      reachL(0.14, KEYS_Y, HANDS_Z);
      aimHand(f.bones.handL, f.fingersL, onDesk);
    } else {
      reach(f.bones.upperL, f.bones.foreL, f.bones.handL, temple, elbow);
      reachR(-0.14, KEYS_Y, HANDS_Z);
      aimHand(f.bones.handR, f.fingersR, onDesk);
    }
  } else if (activity === "talking") {
    reachR(-0.2, 1.08 + osc(3.1, 0.035), 0.24 + osc(2.3, 0.025));
  } else if (activity === "signing" || activity === "reviewing") {
    if (activity === "signing") {
      // On the page beside the keyboard, pen in hand.
      pageOnDesk(-0.36);
      reachR(-0.34 + osc(6, 0.03), KEYS_Y + 0.012, HANDS_Z + 0.12);
      aimHand(f.bones.handR, f.fingersR, onDesk);
      f.bones.handR.getWorldPosition(_c);
      f.pen.visible = true;
      f.pen.position.copy(f.root.worldToLocal(_c.clone().addScaledVector(_fwd, 0.07).addScaledVector(UP, -0.005)));
      f.pen.rotation.set(0.6, 0, -0.4);
    }
    reachL(0.17, KEYS_Y, HANDS_Z);
    aimHand(f.bones.handL, f.fingersL, onDesk);
    if (activity === "reviewing") { reachR(-0.17, KEYS_Y, HANDS_Z); aimHand(f.bones.handR, f.fingersR, onDesk); }
  } else if (seatedChest && (activity === "listening" || habit === "typing" || habit === "still")) {
    const [rx, ry, rz] = typing(-0.115, 0);
    reachR(rx, ry, rz);
    aimHand(f.bones.handR, f.fingersR, onDesk);
    const [lx, ly, lz] = typing(0.115, Math.PI);
    reachL(lx, ly, lz);
    aimHand(f.bones.handL, f.fingersL, onDesk);
  } else if (habit === "reading") {
    pageOnDesk(-0.32);
    reachR(-0.3, KEYS_Y, HANDS_Z + 0.03);
    aimHand(f.bones.handR, f.fingersR, onDesk);
    const [lx, ly, lz] = typing(0.115, Math.PI);
    reachL(lx, ly, lz);
    aimHand(f.bones.handL, f.fingersL, onDesk);
  } else if (habit === "coffee") {
    // The mug in the right hand: at the lips for a sip, otherwise held just over the desk; the left hand on the keys.
    f.bones.head.getWorldPosition(_c);
    const lips = _c.clone().addScaledVector(_fwd, 0.1).addScaledVector(UP, -0.1).addScaledVector(_right, -0.03);
    if (sipping) reach(f.bones.upperR, f.bones.foreR, f.bones.handR, lips, _right.clone().multiplyScalar(-0.9).addScaledVector(UP, -0.4));
    else reachR(-0.24, KEYS_Y + 0.07, HANDS_Z + 0.04);
    f.bones.handR.getWorldPosition(_e);
    f.mug.visible = true;
    f.mug.position.copy(f.root.worldToLocal(_e.addScaledVector(UP, 0.03).addScaledVector(_fwd, 0.04)));
    f.mug.rotation.set(sipping ? -0.5 : 0, 0, 0);
    const [lx, ly, lz] = typing(0.115, Math.PI);
    reachL(lx, ly, lz);
    aimHand(f.bones.handL, f.fingersL, onDesk);
  } else if (habit === "phone") {
    f.bones.head.getWorldPosition(_c);
    const ear = _c.clone().addScaledVector(_right, 0.13).addScaledVector(UP, 0.03).addScaledVector(_fwd, 0.03);
    reach(f.bones.upperL, f.bones.foreL, f.bones.handL, ear, _right.clone().multiplyScalar(0.9).addScaledVector(UP, -0.4));
    f.phone.visible = true;
    f.root.worldToLocal(_e.copy(ear).addScaledVector(_right, -0.03));
    f.phone.position.copy(_e);
    f.phone.rotation.set(0, 0, 0.1);
    const [rx, ry, rz] = typing(-0.115, 0);
    reachR(rx, ry, rz);
    aimHand(f.bones.handR, f.fingersR, onDesk);
  }

  // The occasional blink, near enough to be seen: a pure function of the clock, like breathing.
  const blink = f.material.userData.blink as { value: number };
  blink.value = o.animate && ((o.clock + f.phase * 3) % 4.3) < 0.12 ? 1 : 0;
}

/** Sit/stand height for labels above the head. */
export function standRise(stand: number): number {
  return 0.46 * Math.sin((stand * Math.PI) / 2);
}
