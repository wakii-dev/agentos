/**
 * What humanRig.ts builds a figure from, once per figure: the clips it plays (trimmed to what the office
 * shows), the relaxed finger curl, parts attached to a bone, and the props it may hold. Moved out of
 * humanRig.ts unchanged, to keep that file in its budget.
 */
import * as THREE from "three";
import { paperGeometry, PAPER_MAT, PHONE_MAT } from "./figureLook";
import { geo } from "./sceneMaterials";

export const CLIPS = ["Walk_Loop", "Idle_Loop", "Idle_Talking_Loop", "Sitting_Exit", "Sitting_Idle_Loop", "Sitting_Talking_Loop"] as const;
export type ClipName = (typeof CLIPS)[number];

/** Attach to a bone with the child authored in the model's rest space. */
export function attach(bone: THREE.Bone, skeleton: THREE.Skeleton, child: THREE.Object3D): void {
  const holder = new THREE.Group();
  holder.matrixAutoUpdate = false;
  holder.matrix.copy(skeleton.boneInverses[skeleton.bones.indexOf(bone)]);
  holder.add(child);
  bone.add(holder);
}

const CURL = [0.28, 0.5, 0.34];
/**
 * Each finger's curl (a share of CURL) and its spread from the middle finger (rad, at the knuckle): the index a little
 * straighter, the little finger more curled, and a small gap between each, so a hand reads as four fingers and a thumb
 * and not as a mitten. Bones only: no mesh, no draw call.
 */
const FINGER: Record<string, { curl: number; spread: number }> = {
  index: { curl: 0.8, spread: 0.11 }, middle: { curl: 1, spread: 0 }, ring: { curl: 1.12, spread: -0.1 }, pinky: { curl: 1.25, spread: -0.2 },
};

/** Fingers keep one relaxed pose and leave the clips: hands read better, and the mixer has a third of the work. */
export function curlFingers(skeleton: THREE.Skeleton): void {
  for (const b of skeleton.bones) {
    const m = /(f_(\w+?)|thumb)0([123])(L|R)$/.exec(b.name);
    if (!m) continue;
    const joint = Number(m[3]);
    const finger = m[2] ? FINGER[m[2]] : undefined;
    b.rotateX(CURL[joint - 1] * (finger ? finger.curl : 0.35));
    // The rig's left and right hands are mirrored: a positive turn spreads a left finger towards the front of the hand.
    if (finger && joint === 1) b.rotateZ(finger.spread * (m[4] === "L" ? 1 : -1));
  }
}

const trimmed = new WeakMap<THREE.AnimationClip[], Map<string, THREE.AnimationClip>>();
/**
 * Only what the office shows: bone rotations, plus the hips' travel. The rig's position and scale
 * tracks are constant, and three in every four tracks on a person would otherwise be evaluated for nothing.
 */
export function trimmedClip(animations: THREE.AnimationClip[], name: ClipName): THREE.AnimationClip {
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

export interface DeskProps { doc: THREE.Mesh; pen: THREE.Mesh; phone: THREE.Mesh; mug: THREE.Mesh }

/** A page, a pen, a phone and a mug, hidden until a pose needs one; never hit by the pointer. */
export function deskProps(root: THREE.Object3D): DeskProps {
  const make = (g: THREE.BufferGeometry, m: THREE.Material) => {
    const mesh = new THREE.Mesh(g, m);
    mesh.visible = false;
    mesh.raycast = () => {};
    root.add(mesh);
    return mesh;
  };
  const doc = make(paperGeometry(), PAPER_MAT);
  // Turned about the world's up after it is tilted: a held page turned to someone stays level across.
  doc.rotation.order = "YXZ";
  return {
    doc,
    pen: make(geo.cylinder(0.004, 0.004, 0.14, 6), PHONE_MAT),
    phone: make(geo.box(0.07, 0.145, 0.012), PHONE_MAT),
    mug: make(geo.cylinder(0.04, 0.034, 0.09, 12), PAPER_MAT),
  };
}

/**
 * A person's own way of holding their head at the desk (final-look review: "the same stiff head pose on everyone"):
 * a little turned (yaw), raised or bowed (pitch) and tilted (roll), radians, deterministic by id, so a row of people
 * reads as people and the same person always sits the same way. Small enough to keep the face on the screen they work at.
 */
export interface HeadBias { yaw: number; pitch: number; roll: number }
export const HEAD_BIAS_MAX = { yaw: 0.18, pitch: 0.07, roll: 0.07 } as const;

export function headBiasOf(id: string): HeadBias {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) h = Math.imul(h ^ id.charCodeAt(i), 16777619) >>> 0;
  const u = (k: number) => (((h >>> k) & 1023) / 1023) * 2 - 1;
  return { yaw: u(0) * HEAD_BIAS_MAX.yaw, pitch: u(10) * HEAD_BIAS_MAX.pitch, roll: u(20) * HEAD_BIAS_MAX.roll };
}
