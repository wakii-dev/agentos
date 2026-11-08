/**
 * One worker's body, baked per moving part into a vertex-coloured geometry (face, ears, suit, lapels,
 * shirt and tie, cuffs, hands). A shaped torso and tapered limbs replace capsules. avatarSkin.ts joins
 * the parts into ONE skinned mesh per person (one draw call), each part following its joint.
 * The classification is carried on the figure as a lit chest badge, a lit visor and a chest core.
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import type { Vec3 } from "@/domain/types";
import { KIND_HEX } from "@/ui/labels";
import { DIMS, aimPose, joints, limbPose, mirrorX, type LimbPose } from "./avatarRig";
import { desaturate, geo, mix } from "./sceneMaterials";
import { isHuman, type Person } from "./people";

interface Part {
  geometry: THREE.BufferGeometry;
  color: string;
  gain?: number;
  position?: Vec3;
  quaternion?: THREE.Quaternion;
  rotation?: Vec3;
  scale?: Vec3;
}

export type BakePart = Part;

export function bake(parts: Part[]): THREE.BufferGeometry {
  const baked = parts.map(({ geometry, color, gain = 1, position = [0, 0, 0], quaternion, rotation = [0, 0, 0], scale = [1, 1, 1] }) => {
    const q = quaternion ?? new THREE.Quaternion().setFromEuler(new THREE.Euler(...rotation));
    const g = geometry.clone().applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(...position), q, new THREE.Vector3(...scale)));
    const c = new THREE.Color(color).multiplyScalar(gain);
    const count = g.getAttribute("position").count;
    const rgb = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) rgb.set([c.r, c.g, c.b], i * 3);
    g.setAttribute("color", new THREE.BufferAttribute(rgb, 3));
    return g;
  });
  const merged = mergeGeometries(baked);
  if (!merged) throw new Error("avatarGeometry: parts have incompatible attributes and cannot be merged");
  for (const g of baked) g.dispose();
  return merged;
}

/** A tapered limb: `start` is the radius at the pose's first joint, `end` at its second. */
function limb(pose: LimbPose, start: number, end: number, color: string, seg: number): Part {
  return { geometry: geo.cylinder(end, start, pose.length, seg), color, position: pose.position, quaternion: pose.quaternion };
}

/** Jacket silhouette, hips to neck base: [height above the seat, radius]. Not a capsule. */
const TORSO_PROFILE: [number, number][] = [[0.5, 0.15], [0.6, 0.142], [0.7, 0.135], [0.82, 0.15], [0.94, 0.166], [1.03, 0.162], [1.09, 0.125], [1.135, 0.062]];
const TORSO_DEPTH = 0.72;
const torso = new Map<number, THREE.LatheGeometry>();
const torsoGeometry = (seg: number) => {
  let g = torso.get(seg);
  if (!g) { g = new THREE.LatheGeometry(TORSO_PROFILE.map(([y, r]) => new THREE.Vector2(r, y)), seg); torso.set(seg, g); }
  return g;
};

/** The jacket's surface z at a height, so chest details sit on it instead of floating. */
function chestZ(y: number, widthScale: number): number {
  for (let i = 1; i < TORSO_PROFILE.length; i++) {
    const [y0, r0] = TORSO_PROFILE[i - 1];
    const [y1, r1] = TORSO_PROFILE[i];
    if (y <= y1) return (r0 + ((y - y0) / (y1 - y0)) * (r1 - r0)) * TORSO_DEPTH * widthScale;
  }
  return 0;
}

/** Elbow, tapered sleeve, cuff and hand, in the forearm's own frame (z runs from elbow to wrist). */
function forearm(length: number, side: 1 | -1, sleeve: string, shirt: string, skin: string, far: boolean): THREE.BufferGeometry {
  const sleeveLen = length - 0.075;
  const s = far ? 7 : 14;
  return bake([
    { geometry: geo.sphere(0.044, far ? 8 : 12, far ? 6 : 10), color: sleeve },
    { geometry: geo.cylinder(0.035, 0.044, sleeveLen, s), color: sleeve, position: [0, 0, sleeveLen / 2], rotation: [Math.PI / 2, 0, 0] },
    { geometry: geo.cylinder(0.036, 0.037, 0.016, s), color: shirt, position: [0, 0, sleeveLen + 0.004], rotation: [Math.PI / 2, 0, 0] },
    { geometry: geo.sphere(1, far ? 8 : 14, far ? 6 : 10), color: skin, position: [0, 0, length - 0.022], scale: [0.04, 0.02, 0.05] },
    ...(far ? [] : [
      { geometry: geo.sphere(1, 12, 8), color: skin, position: [0, 0, length + 0.032] as Vec3, scale: [0.036, 0.013, 0.04] as Vec3 },
      { geometry: geo.capsule(0.009, 0.028), color: skin, position: [-side * 0.04, 0, length - 0.012] as Vec3, rotation: [Math.PI / 2, 0, side * 0.55] as Vec3 },
    ]),
  ]);
}

export interface AvatarGeometry {
  /** Torso, suit details — move with the body joint. */
  body: THREE.BufferGeometry;
  /** Upper arms pivot at the shoulder: they swing when walking, and the hand can really be raised. */
  shoulderL: THREE.BufferGeometry;
  shoulderR: THREE.BufferGeometry;
  foreL: THREE.BufferGeometry;
  foreR: THREE.BufferGeometry;
  head: THREE.BufferGeometry;
  /** Seated legs and shoes as one piece: the cheap version, for anyone not on their feet. */
  legs: THREE.BufferGeometry;
  /** Hip to knee and knee to shoe, each hanging along −y from its joint: for standing and walking. */
  thigh: THREE.BufferGeometry;
  shin: THREE.BufferGeometry;
  /** Held in the right hand, in the forearm's frame. */
  tablet: THREE.BufferGeometry;
  /** Worn on a call, in the head's frame. */
  headset: THREE.BufferGeometry;
  /** The chest badge and the core, in the body's frame: lit (avatarSkin gives them their own light). Empty for a person. */
  glow: THREE.BufferGeometry;
  /** The visor across the face, in the head's frame: lit. Empty for a person. */
  visor: THREE.BufferGeometry;
}

/** The hair cap: the top 55% of a sphere. */
const caps = new Map<string, THREE.SphereGeometry>();
function hairCap(r: number, far: boolean): THREE.SphereGeometry {
  const key = `${r}|${far}`;
  let g = caps.get(key);
  if (!g) { g = new THREE.SphereGeometry(r, far ? 12 : 24, far ? 6 : 12, 0, Math.PI * 2, 0, Math.PI * 0.55); caps.set(key, g); }
  return g;
}

/** Hair locks: fewer segments far away. */
const capsules = new Map<string, THREE.CapsuleGeometry>();
function capsule(r: number, len: number, far: boolean): THREE.CapsuleGeometry {
  const key = `${r}|${len}|${far}`;
  let g = capsules.get(key);
  if (!g) { g = new THREE.CapsuleGeometry(r, len, far ? 2 : 4, far ? 6 : 12); capsules.set(key, g); }
  return g;
}

/** A digital worker's head: dark graphite with a hint of its kind, so it reads as a finished figure and not a pale bulb. */
export function digitalHead(accent: string): string {
  return mix(accent, "#2a303b", 0.92);
}

const cache = new Map<string, AvatarGeometry>();

/**
 * `far`: the cheap level of detail for someone across the floor (avatarSkin): about half the
 * triangles, with the details smaller than a pixel or two at that distance (eyes, brows, mouth,
 * fingers, glasses) left off. Same silhouette, same colours, same joints.
 */
export function avatarGeometry(worker: Person, offline: boolean, far = false): AvatarGeometry {
  const key = `${worker.id}|${offline ? 1 : 0}|${far ? 1 : 0}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const seg = (k: number) => (far ? Math.max(6, Math.round(k * 0.5)) : k);

  const { look } = worker;
  const human = isHuman(worker);
  const accent = human ? look.accent : KIND_HEX[worker.kind];
  const tone = (hex: string) => (offline ? desaturate(hex) : hex);
  // The same rule as the rigged figures (figureLook.ts): people are solid, warm and opaque in their
  // own natural colours; a digital worker is a solid figure in a dark kind-tinted suit with a graphite
  // head, faceless but for a lit visor, with a lit core in the chest. Stage 6B r2: the pale silver head
  // read as a white bulb from the default camera.
  const skin = tone(human ? look.skin : digitalHead(accent));
  const hair = tone(look.hair);
  const outfit = human ? mix(look.outfit, "#9a5a34", 0.3) : mix(accent, "#101a2e", 0.8);
  const suit = tone(mix(outfit, "#ffffff", 0.08));
  const lapel = tone(mix(outfit, "#000000", 0.28));
  const shirt = offline ? "#8d93a6" : human ? "#efe6d6" : mix(accent, "#f2f5f8", 0.88);
  const tie = tone(human ? look.accent : mix(accent, "#0b1424", 0.25));
  const trousers = offline ? "#23283a" : human ? mix(outfit, "#0b0e1a", 0.55) : mix(accent, "#0c1322", 0.88);
  const shoe = human ? "#14171f" : "#151a22";
  const classification = offline ? desaturate(accent) : accent;

  const d = DIMS[look.build];
  const j = joints(d);
  const width = look.build === "a" ? 1 : 0.92;
  const lapelY = d.torsoY + 0.17;
  const front = chestZ(lapelY, width);
  const fromShoulder = (v: Vec3): Vec3 => [v[0] - j.shoulder[0], v[1] - j.shoulder[1], v[2] - j.shoulder[2]];
  const foreLen = aimPose(j.elbow, j.hand).length;
  const thighLen = limbPose(j.hip, j.knee).length;
  const shinLen = limbPose(j.knee, j.ankle).length;

  // Head, in the head joint's frame (origin at the neck).
  const yC = d.headR + 0.02;
  const zC = 0.01;
  const faceZ = zC + d.headR * 0.9;
  const eyeY = yC + 0.012;
  const hairParts: Part[] = d.longHair
    ? [
        { geometry: capsule(0.07, 0.14, far), color: hair, position: [0, d.headR - 0.09, -0.09], scale: [1.08, 1, 0.8] },
        { geometry: capsule(0.026, 0.12, far), color: hair, position: [-d.headR * 0.8, yC - 0.075, -0.012] },
        { geometry: capsule(0.026, 0.12, far), color: hair, position: [d.headR * 0.8, yC - 0.075, -0.012] },
      ]
    : [];
  const faceDetail: Part[] = far ? [] : [
    // Eyes (white, then iris), brows and a quiet mouth.
    { geometry: geo.sphere(0.0125, 10, 8), color: "#f3efe8", position: [-0.036, eyeY, faceZ - 0.004] },
    { geometry: geo.sphere(0.0125, 10, 8), color: "#f3efe8", position: [0.036, eyeY, faceZ - 0.004] },
    { geometry: geo.sphere(0.0078, 10, 8), color: "#1c1a1f", position: [-0.036, eyeY, faceZ + 0.0045] },
    { geometry: geo.sphere(0.0078, 10, 8), color: "#1c1a1f", position: [0.036, eyeY, faceZ + 0.0045] },
    { geometry: geo.box(0.031, 0.005, 0.006), color: hair, position: [-0.036, eyeY + 0.021, faceZ + 0.001], rotation: [0, 0, 0.06] },
    { geometry: geo.box(0.031, 0.005, 0.006), color: hair, position: [0.036, eyeY + 0.021, faceZ + 0.001], rotation: [0, 0, -0.06] },
    { geometry: geo.box(0.036, 0.0065, 0.005), color: "#9a5b5b", position: [0, yC - d.headR * 0.5, faceZ - 0.004] },
    ...(look.glasses
      ? [
          { geometry: geo.torus(0.028, 0.0042, 6, 18), color: "#15181f", position: [-0.036, eyeY, faceZ + 0.008] as Vec3 },
          { geometry: geo.torus(0.028, 0.0042, 6, 18), color: "#15181f", position: [0.036, eyeY, faceZ + 0.008] as Vec3 },
          { geometry: geo.box(0.02, 0.004, 0.004), color: "#15181f", position: [0, eyeY + 0.004, faceZ + 0.009] as Vec3 },
        ]
      : []),
  ];

  // A digital worker's head is sleek and bare: no hair, no eyes, a lit visor instead (`visor`).
  const faceParts: Part[] = !human ? [] : [
    // The cap tilts back: its front edge sits at the hairline, not across the eyes.
    { geometry: hairCap(d.headR + 0.009, far), color: hair, position: [0, yC + 0.012, zC - 0.008], rotation: [-0.62, 0, 0], scale: [0.91, 1.03, 0.98] },
    ...hairParts,
    ...faceDetail,
  ];

  const built: AvatarGeometry = {
    body: bake([
      { geometry: torsoGeometry(seg(22)), color: suit, scale: [1.18 * width, 1, TORSO_DEPTH * width] },
      // Shirt and tie in the V of the jacket, lapels over them.
      { geometry: geo.box(0.08, 0.15, 0.004), color: shirt, position: [0, lapelY + 0.03, chestZ(lapelY + 0.03, width) + 0.002], rotation: [-0.14, 0, 0] },
      { geometry: geo.box(0.024, 0.13, 0.004), color: tie, position: [0, lapelY + 0.02, chestZ(lapelY + 0.02, width) + 0.005], rotation: [-0.14, 0, 0] },
      { geometry: geo.box(0.046, 0.2, 0.005), color: lapel, position: [-0.056, lapelY, front + 0.004], rotation: [-0.08, 0, -0.3] },
      { geometry: geo.box(0.046, 0.2, 0.005), color: lapel, position: [0.056, lapelY, front + 0.004], rotation: [-0.08, 0, 0.3] },
      { geometry: geo.torus(0.052, 0.01, 6, seg(20)), color: shirt, position: [0, 1.122, 0.006], rotation: [Math.PI / 2, 0, 0] },
      // Lanyard down to the badge, lying on the jacket.
      ...(far ? [] : [{ geometry: geo.box(0.007, 0.11, 0.003), color: shirt, position: [0.06, d.torsoY + 0.12, chestZ(d.torsoY + 0.12, width) + 0.007] as Vec3, rotation: [0, 0, 0.22] as Vec3 }]),
    ]),
    shoulderL: bake([
      { geometry: geo.sphere(0.056, seg(14), seg(10)), color: suit },
      limb(limbPose([0, 0, 0], mirrorX(fromShoulder(j.elbow))), 0.055, 0.044, suit, seg(14)),
    ]),
    shoulderR: bake([
      { geometry: geo.sphere(0.056, seg(14), seg(10)), color: suit },
      limb(limbPose([0, 0, 0], fromShoulder(j.elbow)), 0.055, 0.044, suit, seg(14)),
    ]),
    foreL: forearm(foreLen, -1, suit, shirt, skin, far),
    foreR: forearm(foreLen, 1, suit, shirt, skin, far),
    head: bake([
      { geometry: geo.cylinder(0.044, 0.05, 0.13, seg(12)), color: skin, position: [0, -0.015, 0] },
      { geometry: geo.sphere(d.headR, seg(24), seg(18)), color: skin, position: [0, yC, zC], scale: [0.86, 1.05, 0.95] },
      { geometry: geo.sphere(d.headR * 0.7, seg(16), seg(12)), color: skin, position: [0, yC - d.headR * 0.46, zC + 0.012], scale: [0.86, 0.95, 0.92] },
      ...(far ? [] : [
        { geometry: geo.sphere(0.022, 10, 8), color: skin, position: [-d.headR * 0.86, yC + 0.002, 0] as Vec3, scale: [0.45, 1, 0.7] as Vec3 },
        { geometry: geo.sphere(0.022, 10, 8), color: skin, position: [d.headR * 0.86, yC + 0.002, 0] as Vec3, scale: [0.45, 1, 0.7] as Vec3 },
        ...(human ? [{ geometry: geo.sphere(0.014, 10, 8), color: skin, position: [0, yC - 0.012, faceZ + 0.008] as Vec3, scale: [0.8, 1.15, 1.1] as Vec3 }] : []),
      ]),
      ...faceParts,
    ]),
    legs: bake([
      limb(limbPose(mirrorX(j.hip), mirrorX(j.knee)), 0.08, 0.058, trousers, seg(14)),
      limb(limbPose(j.hip, j.knee), 0.08, 0.058, trousers, seg(14)),
      { geometry: geo.sphere(0.058, seg(12), seg(10)), color: trousers, position: mirrorX(j.knee) },
      { geometry: geo.sphere(0.058, seg(12), seg(10)), color: trousers, position: j.knee },
      limb(limbPose(mirrorX(j.knee), mirrorX(j.ankle)), 0.055, 0.038, trousers, seg(14)),
      limb(limbPose(j.knee, j.ankle), 0.055, 0.038, trousers, seg(14)),
      { geometry: geo.sphere(1, seg(14), seg(10)), color: shoe, position: [-0.12, 0.04, 0.5], scale: [0.055, 0.042, 0.125] },
      { geometry: geo.sphere(1, seg(14), seg(10)), color: shoe, position: [0.12, 0.04, 0.5], scale: [0.055, 0.042, 0.125] },
    ]),
    thigh: bake([
      { geometry: geo.cylinder(0.08, 0.058, thighLen, seg(14)), color: trousers, position: [0, -thighLen / 2, 0] },
      { geometry: geo.sphere(0.058, seg(12), seg(10)), color: trousers, position: [0, -thighLen, 0] },
    ]),
    shin: bake([
      { geometry: geo.cylinder(0.055, 0.038, shinLen, seg(14)), color: trousers, position: [0, -shinLen / 2, 0] },
      { geometry: geo.sphere(1, seg(14), seg(10)), color: shoe, position: [0, -shinLen - 0.03, 0.08], scale: [0.055, 0.042, 0.125] },
    ]),
    tablet: bake([
      // White both ways and held upright, so it reads as a document from any side, not a dark sliver.
      { geometry: geo.box(0.25, 0.34, 0.012), color: "#f2f4f8", position: [0, 0.14, foreLen + 0.02] },
      { geometry: geo.box(0.17, 0.012, 0.016), color: "#4a5578", position: [0, 0.24, foreLen + 0.02] },
      { geometry: geo.box(0.17, 0.012, 0.016), color: "#7b86a6", position: [0, 0.19, foreLen + 0.02] },
      { geometry: geo.box(0.17, 0.012, 0.016), color: "#7b86a6", position: [0, 0.14, foreLen + 0.02] },
    ]),
    // Far away a headset is a pixel: left off.
    headset: far ? new THREE.BufferGeometry() : bake([
      { geometry: new THREE.TorusGeometry(d.headR * 1.04, 0.012, 8, 24, Math.PI), color: "#f0f1f4", position: [0, yC, zC], scale: [0.92, 1.06, 1.2] },
      { geometry: geo.sphere(0.04, 12, 8), color: "#f0f1f4", position: [-d.headR * 0.92, yC, zC], scale: [0.55, 1, 1] },
      { geometry: geo.sphere(0.04, 12, 8), color: "#f0f1f4", position: [d.headR * 0.92, yC, zC], scale: [0.55, 1, 1] },
      { geometry: geo.box(0.009, 0.009, 0.13), color: "#f0f1f4", position: [-d.headR * 0.8, yC - 0.052, faceZ - 0.05], rotation: [0.34, 0.3, 0] },
    ]),
    // A person wears nothing lit.
    glow: human ? new THREE.BufferGeometry() : bake([
      // The classification, as a badge worn on the chest.
      { geometry: geo.box(0.07, 0.095, 0.006), color: classification, gain: offline ? 0.5 : 1.35, position: [0.085, d.torsoY + 0.05, chestZ(d.torsoY + 0.05, width) + 0.009] },
      // A lit core at the breastbone, in the V of the jacket.
      { geometry: geo.sphere(0.03, seg(12), seg(8)), color: classification, gain: offline ? 0.4 : 1.7, position: [0, d.torsoY + 0.13, chestZ(d.torsoY + 0.13, width) + 0.004], scale: [1, 1, 0.4] },
    ]),
    // One lit band across the face where a person has eyes; it turns with the head.
    visor: human ? new THREE.BufferGeometry() : bake([
      { geometry: geo.box(0.118, 0.026, 0.03), color: classification, gain: offline ? 0.5 : 2.0, position: [0, eyeY, faceZ] },
    ]),
  };
  cache.set(key, built);
  return built;
}
