/**
 * What a person on the rig looks like. figureShader.ts paints the clothes and the face (a colleague's own
 * clothes, or a digital worker's uniform with its LEDs); here the mannequin is tailored once in its rest
 * pose, and everyone's hair, ears and glasses are built to fit the actual surface of its head, so nothing
 * floats off the skin or leaves a gap in the scalp. Buffers are shared: a figure adds a material and a few
 * hundred vertices of hair, drawn near by only.
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { bake, type BakePart } from "./avatarGeometry";
import { withCameraFill, type Dress, type HairStyle, type HeadBox } from "./figureShader";
import { hairColored } from "./figureHair";
import { isHuman, type Person } from "./people";
import { desaturate, geo, mix } from "./sceneMaterials";

export interface BaseMesh {
  geometry: THREE.BufferGeometry;
  head: HeadBox;
  /** Distance from the head's centre to its skin, along a unit direction. */
  headRadius: (x: number, y: number, z: number) => number;
}

const baseMeshes = new WeakMap<object, BaseMesh>();
/** How far a head's normals go towards a smooth head's (0 the mesh's own, 1 an ellipsoid's): most of the way, so the
 * light falls off softly over the cheeks and the jaw instead of in the mesh's facets (the face's own relief is in the
 * shader, figureShaderFace.ts). */
const HEAD_SMOOTH = 0.7;

function dominantBones(g: THREE.BufferGeometry, names: string[]): string[] {
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  return Array.from({ length: idx.count }, (_, i) => {
    let best = 0;
    let bestW = -1;
    for (let k = 0; k < 4; k++) {
      const w = wgt.getComponent(i, k);
      if (w > bestW) { bestW = w; best = idx.getComponent(i, k); }
    }
    return names[best] ?? "";
  });
}

/**
 * The mannequin is built like a padded action figure: tailor it in its rest pose, once, before any
 * skinning. Each vertex moves by the rules of the bones that drive it, in proportion to their
 * weights, so joints stay closed.
 */
function tailor(g: THREE.BufferGeometry, skeleton: THREE.Skeleton): void {
  const pos = g.getAttribute("position");
  const idx = g.getAttribute("skinIndex");
  const wgt = g.getAttribute("skinWeight");
  const rest = skeleton.boneInverses.map((m) => new THREE.Vector3().setFromMatrixPosition(m.clone().invert()));
  const at = (name: string) => rest[skeleton.bones.findIndex((b) => b.name === name)];
  const headC = at("DEF-head").clone().add(new THREE.Vector3(0, 0.11, 0.01));
  const rule = skeleton.bones.map((b, i): ((v: THREE.Vector3) => void) => {
    const n = b.name;
    const side = n.endsWith("L") ? "L" : "R";
    const p = rest[i];
    if (/hand|f_|thumb/.test(n)) { const w = at(`DEF-hand${side}`); return (v) => { v.sub(w).multiplyScalar(0.72).add(w); }; }
    if (/upper_arm/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.8; v.z = p.z + (v.z - p.z) * 0.8; };
    if (/forearm/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.86; v.z = p.z + (v.z - p.z) * 0.86; };
    if (/shoulder/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.82; v.z = p.z + (v.z - p.z) * 0.82; v.x *= 0.97; };
    if (/spine/.test(n)) return (v) => { v.x *= 0.95; v.z = p.z + (v.z - p.z) * 0.9; };
    if (/hips/.test(n)) return (v) => { v.x *= 0.92; v.z = p.z + (v.z - p.z) * 0.86; };
    if (/neck/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 0.72; v.z = p.z + (v.z - p.z) * 0.72; };
    if (/head/.test(n)) return (v) => { v.sub(headC).multiplyScalar(0.92).add(headC); };
    if (/shin/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 1.08; v.z = p.z + (v.z - p.z) * 1.08; };
    if (/foot|toe/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 1.12; };
    return () => {};
  });
  const v = new THREE.Vector3();
  const sum = new THREE.Vector3();
  const armAxis = at("DEF-upper_armL");
  const neckAxis = at("DEF-neck");
  const names = dominantBones(g, skeleton.bones.map((b) => b.name));
  for (let i = 0; i < pos.count; i++) {
    sum.set(0, 0, 0);
    let total = 0;
    for (let k = 0; k < 4; k++) {
      const w = wgt.getComponent(i, k);
      if (w <= 0) continue;
      v.fromBufferAttribute(pos, i);
      rule[idx.getComponent(i, k)](v);
      sum.addScaledVector(v, w);
      total += w;
    }
    if (total > 0) pos.setXYZ(i, sum.x / total, sum.y / total, sum.z / total);
    // Natural shoulders: the mannequin's ball of a deltoid, taken in round the arm's axis where the sleeve is set in.
    const X = Math.abs(pos.getX(i));
    const k = 1 - DELTOID_IN * Math.exp(-(((X - DELTOID_AT) / DELTOID_W) ** 2));
    if (pos.getY(i) > 1.33 && X > 0.15) pos.setXYZ(i, pos.getX(i), armAxis.y + (pos.getY(i) - armAxis.y) * k, armAxis.z + (pos.getZ(i) - armAxis.z) * k);
    // A stand collar with some body to it: the neck stands out a little round its foot, where a collar sits (the paint,
    // figureShaderDw.ts COLLAR), fading to the neck's own size above it.
    const y = pos.getY(i);
    const c = COLLAR_OUT_M * Math.exp(-(((y - COLLAR_Y[0]) / COLLAR_Y[1]) ** 2));
    if (c > 1e-4 && X < 0.12 && /neck/.test(names[i] ?? "")) {
      const dx = pos.getX(i) - neckAxis.x;
      const dz = pos.getZ(i) - neckAxis.z;
      const r = Math.hypot(dx, dz) || 1;
      pos.setXYZ(i, pos.getX(i) + (dx / r) * c, y, pos.getZ(i) + (dz / r) * c);
    }
  }
}

/** The collar's body: how far the neck stands out (m) at the collar's middle height (y, m) and how far that fades up and down. */
const COLLAR_OUT_M = 0.011;
const COLLAR_Y: readonly [number, number] = [1.49, 0.035];

/**
 * The deltoid taken in (share of its radius round the arm's axis), where along the arm (|x|, m) and over how much. final-look
 * review ("skin-tight, ball-joint shoulders"): a deeper, longer taper (0.12 over 3 cm → 0.18 over 5 cm), so the sleeve runs
 * from the shoulder seam without a ball where the arm meets the body; the torso and the sleeves above are taken in less, so
 * the cloth stands off the body as a jacket does.
 */
const DELTOID_IN = 0.18;
const DELTOID_AT = 0.2;
const DELTOID_W = 0.05;

/** Blend normals across the mannequin's joint seams, by position: sleeves stop reading as armour plates. */
function smoothOverSeams(g: THREE.BufferGeometry, radius: number, skip: (i: number) => boolean): void {
  const pos = g.getAttribute("position");
  const nor = g.getAttribute("normal");
  const cells = new Map<string, number[]>();
  const keyOf = (x: number, y: number, z: number) => `${Math.floor(x / radius)},${Math.floor(y / radius)},${Math.floor(z / radius)}`;
  for (let i = 0; i < pos.count; i++) {
    const k = keyOf(pos.getX(i), pos.getY(i), pos.getZ(i));
    const list = cells.get(k);
    if (list) list.push(i); else cells.set(k, [i]);
  }
  const out = new Float32Array(pos.count * 3);
  const a = new THREE.Vector3();
  const n = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    a.fromBufferAttribute(pos, i);
    n.set(0, 0, 0);
    if (skip(i)) { out.set([nor.getX(i), nor.getY(i), nor.getZ(i)], i * 3); continue; }
    const [cx, cy, cz] = [Math.floor(a.x / radius), Math.floor(a.y / radius), Math.floor(a.z / radius)];
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      for (const j of cells.get(`${cx + dx},${cy + dy},${cz + dz}`) ?? []) {
        const d = Math.hypot(pos.getX(j) - a.x, pos.getY(j) - a.y, pos.getZ(j) - a.z);
        if (d < radius) { const w = 1 - d / radius; n.x += nor.getX(j) * w; n.y += nor.getY(j) * w; n.z += nor.getZ(j) * w; }
      }
    }
    n.normalize();
    out.set([n.x, n.y, n.z], i * 3);
  }
  g.setAttribute("normal", new THREE.BufferAttribute(out, 3));
}

/** The front of the torso a jacket hangs over (rest pose, m): up to |x| FRONT_X, from FRONT_Y[0] to FRONT_Y[1], in front of z 0. */
const FRONT_X = 0.17;
const FRONT_Y: readonly [number, number] = [1.0, 1.47];
/** The low-pass over the front's depth: wide over height, narrow across (the torso curves back across, not down). */
const DRAPE_SIGMA_X = 0.02;
const DRAPE_SIGMA_Y = 0.1;

const step01 = (a: number, b: number, v: number) => { const u = Math.max(0, Math.min(1, (v - a) / (b - a))); return u * u * (3 - 2 * u); };
const frontWeight = (x: number, y: number, z: number) =>
  step01(0, 0.03, z) * (1 - step01(FRONT_X - 0.04, FRONT_X, Math.abs(x))) * step01(FRONT_Y[0], FRONT_Y[0] + 0.08, y) * (1 - step01(FRONT_Y[1] - 0.05, FRONT_Y[1], y));

/**
 * A tailored jacket hangs from the chest; it does not follow a mannequin's pectorals (review 2026-11-08: "a
 * breast-like chest bulge"). The front of the torso is smoothed by position, a low-pass of its depth over height and
 * width, so the ridge across the upper chest and the hollow under it go while the torso's width, the shoulders and the
 * back keep their shape. By position, so the vertices the model splits along its seams move as one and nothing opens;
 * the normals there are recomputed from the new surface.
 */
function drapeFront(g: THREE.BufferGeometry): void {
  const pos = g.getAttribute("position");
  const moved: boolean[] = new Array<boolean>(pos.count).fill(false);
  const samples: [number, number, number][] = [];
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    if (z > 0 && Math.abs(x) < FRONT_X + 0.03 && y > FRONT_Y[0] - 0.1 && y < FRONT_Y[1] + 0.05) samples.push([Math.abs(x), y, z]);
  }
  const next = new Float32Array(pos.count);
  for (let i = 0; i < pos.count; i++) {
    const x = Math.abs(pos.getX(i)), y = pos.getY(i), z = pos.getZ(i);
    const w = frontWeight(x, y, z);
    next[i] = z;
    if (w <= 0) continue;
    let sum = 0;
    let total = 0;
    for (const [sx, sy, sz] of samples) {
      const k = Math.exp(-(((sx - x) / DRAPE_SIGMA_X) ** 2) - (((sy - y) / DRAPE_SIGMA_Y) ** 2));
      sum += sz * k;
      total += k;
    }
    if (total > 0) { next[i] = z + (sum / total - z) * w; moved[i] = true; }
  }
  for (let i = 0; i < pos.count; i++) pos.setZ(i, next[i]);
  const fresh = g.clone();
  fresh.computeVertexNormals();
  const nor = g.getAttribute("normal");
  const fn = fresh.getAttribute("normal");
  for (let i = 0; i < pos.count; i++) if (moved[i]) nor.setXYZ(i, fn.getX(i), fn.getY(i), fn.getZ(i));
}

export function prepareBase(root: THREE.Object3D): BaseMesh {
  const hit = baseMeshes.get(root);
  if (hit) return hit;
  const meshes: THREE.SkinnedMesh[] = [];
  root.traverse((o) => { if ((o as THREE.SkinnedMesh).isSkinnedMesh) meshes.push(o as THREE.SkinnedMesh); });
  if (meshes.length === 0) throw new Error("figureLook: the model has no skinned mesh");
  const parts = meshes.map((m) => {
    const g = new THREE.BufferGeometry();
    for (const k of ["position", "normal", "skinIndex", "skinWeight"]) g.setAttribute(k, m.geometry.getAttribute(k));
    g.setIndex(m.geometry.getIndex());
    return g;
  });
  const geometry = mergeGeometries(parts);
  if (!geometry) throw new Error("figureLook: the model's parts could not be merged");
  const skeleton = meshes[0].skeleton;
  tailor(geometry, skeleton);
  drapeFront(geometry);
  const bones = dominantBones(geometry, skeleton.bones.map((b) => b.name));
  // Wide across the clothes, where lumps read as armour; hands and head keep their own shapes.
  smoothOverSeams(geometry, 0.06, (i) => /hand|f_|thumb|head/.test(bones[i]));
  const pos = geometry.getAttribute("position");
  const min = new THREE.Vector3(Infinity, Infinity, Infinity);
  const max = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
  const onHead: THREE.Vector3[] = [];
  for (let i = 0; i < pos.count; i++) {
    if (!/head/.test(bones[i])) continue;
    const v = new THREE.Vector3().fromBufferAttribute(pos, i);
    min.min(v);
    max.max(v);
    onHead.push(v);
  }
  const c = min.clone().add(max).multiplyScalar(0.5);
  const head: HeadBox = { x: c.x, y: c.y, z: c.z, rx: (max.x - min.x) / 2, ry: (max.y - min.y) / 2, rz: (max.z - min.z) / 2 };
  // The head is a few hundred vertices: its normals, halfway to a smooth head's, so the cheeks and the jaw do not
  // shade in facets (its outline keeps the mesh's own steps: see the handoff on the mesh's limits).
  const nor = geometry.getAttribute("normal");
  const e = new THREE.Vector3();
  const nv = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    if (!/head/.test(bones[i]) || pos.getY(i) < c.y - head.ry * 0.85) continue;
    e.set((pos.getX(i) - c.x) / head.rx ** 2, (pos.getY(i) - c.y) / head.ry ** 2, (pos.getZ(i) - c.z) / head.rz ** 2).normalize();
    nv.fromBufferAttribute(nor, i).lerp(e, HEAD_SMOOTH).normalize();
    nor.setXYZ(i, nv.x, nv.y, nv.z);
  }
  const samples = onHead.map((v) => { const d = v.clone().sub(c); const r = d.length() || 1; return { d: d.divideScalar(r), r }; });
  const COS = Math.cos((24 * Math.PI) / 180);
  const headRadius = (x: number, y: number, z: number) => {
    let sum = 0;
    let weight = 0;
    let far = 0;
    for (const s of samples) {
      const dot = s.d.x * x + s.d.y * y + s.d.z * z;
      if (dot < COS) continue;
      const w = (dot - COS) ** 2;
      sum += s.r * w;
      weight += w;
      far = Math.max(far, s.r);
    }
    if (weight === 0) return 1 / Math.hypot(x / head.rx, y / head.ry, z / head.rz);
    return Math.max(sum / weight, far - 0.005);
  };
  const base: BaseMesh = { geometry, head, headRadius };
  baseMeshes.set(root, base);
  return base;
}

/**
 * What ordinary office staff wear, in warm natural colours. None near skin tone, none blown out under the lights. None dark either
 * (review r3-2: a standing colleague seen from behind, in a near-black jacket over near-black trousers, read as a bare silhouette): the
 * office's light and the back of a figure take a good half off a colour, so a jacket keeps its colour and trousers their tone.
 */
export const WARDROBE = [
  { jacket: "#8f4238", trousers: "#5a544d", shirt: "#d9d2c4", tie: false },
  { jacket: "#7d766c", trousers: "#514d47", shirt: "#d9d3c6", tie: false },
  { jacket: "#6c7a4e", trousers: "#565345", shirt: "#d8d1bf", tie: true },
  { jacket: "#a2522c", trousers: "#605448", shirt: "#ded7c6", tie: false },
  { jacket: "#6d5a4a", trousers: "#8c806e", shirt: "#d9d3c4", tie: true },
  { jacket: "#a6852f", trousers: "#524d46", shirt: "#e0dacc", tie: false },
];

export function hashOf(id: string): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) % 1009;
  return h;
}

/**
 * Which hair a person has, by id: long or short (by build), parted left or right or near the middle, five volumes, a full
 * fringe, a short one or none: 120 heads of hair (final-look review: "cloned hair at mid": two partings and three volumes,
 * read from a few metres, made a row of colleagues one haircut). Each choice reads its own digits of the id's hash, so
 * they vary independently. The same for the hair's mesh (near by) and the hair painted on the scalp (further off).
 */
export const HAIR_PARTS = [-1, -0.5, 0.5, 1] as const;
export const HAIR_VOLUMES = [0.8, 0.95, 1.1, 1.25, 1.4] as const;
export const HAIR_FRINGES = [0, 0.6, 1] as const;
export function hairStyleOf(p: Person): HairStyle {
  let h = 2166136261;
  for (let i = 0; i < p.id.length; i++) h = Math.imul(h ^ p.id.charCodeAt(i), 16777619) >>> 0;
  return [p.look.build === "b" ? 1 : 0, HAIR_PARTS[h % 4], HAIR_VOLUMES[(h >>> 4) % 5], HAIR_FRINGES[(h >>> 12) % 3]];
}

/**
 * A digital worker's uniform (owner design sheet 2026-11-08, review 2026-11-08): the same silver-grey tailored tech
 * jacket for every one (figureShaderDw.ts), trousers a tailored mid-grey, a shade of the jacket's (r3-2: near-black legs read as
 * tights), modern shoes on a light sole, graphite cuffs, a neutral graphite lanyard with no hue of its own (r3-2: on green, yellow and
 * red figures a blue ribbon down the chest read as an LED in the wrong colour). Its face, skin and hair are its own (the roster's `look`), like anyone's.
 */
export const DW_UNIFORM = { jacket: "#9aa1aa", trousers: "#62666d", shoe: "#1c1e23", trim: "#2c3038", lanyard: "#6a6d72" } as const;

/**
 * The difference is the message, and it is the uniform and the LEDs: human colleagues dress as ordinary office
 * staff in their own warm, natural colours, with no light on them; a digital worker is a real person in the
 * DW uniform with status LEDs (figureShader.ts `dwPaint`). Kind plays no part in either look.
 */
export function dressOf(p: Person, offline: boolean): Dress {
  const tone = (hex: string) => (offline ? desaturate(hex) : hex);
  const { look } = p;
  const hairStyle = hairStyleOf(p);
  if (isHuman(p)) {
    const w = p.attire ?? WARDROBE[hashOf(p.id) % WARDROBE.length];
    return { skin: tone(look.skin), hair: tone(look.hair), jacket: tone(w.jacket), trousers: tone(w.trousers), shoe: tone("#33261d"), shirt: tone(w.shirt), tie: tone(mix(w.jacket, "#000000", 0.35)), hasTie: w.tie, lanyard: tone("#26221e"), hairStyle, dw: false };
  }
  // Resting (offline) shows in its LEDs alone, dim white: the uniform stays the uniform and the face a face, never the
  // grey of a switched-off machine (review 2026-11-08: a greyed jacket read as another material).
  const u = DW_UNIFORM;
  return { skin: look.skin, hair: look.hair, jacket: u.jacket, trousers: u.trousers, shoe: u.shoe, shirt: u.trim, tie: u.trim, hasTie: false, lanyard: u.lanyard, hairStyle, dw: true };
}

function faceParts(base: BaseMesh, p: Person, dress: Dress): BakePart[] {
  const { x, y, z, rx, ry } = base.head;
  const surface = (dx: number, dy: number, dz: number) => {
    const l = Math.hypot(dx, dy, dz);
    const r = base.headRadius(dx / l, dy / l, dz / l);
    return [x + (dx / l) * r, y + (dy / l) * r, z + (dz / l) * r] as [number, number, number];
  };
  const parts: BakePart[] = [
    ...[-1, 1].map((sign): BakePart => {
      const [ex, ey, ez] = surface(sign * rx, -ry * 0.04, -base.head.rz * 0.12);
      return { geometry: geo.sphere(0.024, 14, 10), color: dress.skin, position: [ex, ey, ez], scale: [0.3, 0.86, 0.54] };
    }),
  ];
  if (p.look.glasses) {
    const eyeL = surface(rx * 0.4, ry * 0.07, base.head.rz);
    const eyeR = surface(-rx * 0.4, ry * 0.07, base.head.rz);
    const r = rx * 0.27;
    const front = Math.max(eyeL[2], eyeR[2]) + 0.009;
    parts.push(
      { geometry: geo.torus(r, 0.0024, 6, 22), color: "#15181f", position: [eyeL[0], eyeL[1], front] },
      { geometry: geo.torus(r, 0.0024, 6, 22), color: "#15181f", position: [eyeR[0], eyeR[1], front] },
      { geometry: geo.box(Math.abs(eyeL[0] - eyeR[0]) - r * 2, 0.0028, 0.003), color: "#15181f", position: [x, eyeL[1] + 0.002, front] },
    );
    for (const sign of [-1, 1]) {
      const from = new THREE.Vector3(x + sign * (rx * 0.4 + r), eyeL[1], front);
      const to = new THREE.Vector3(...surface(sign * rx, ry * 0.07, 0));
      const d = to.clone().sub(from);
      parts.push({ geometry: geo.box(0.0028, 0.0028, d.length()), color: "#15181f", position: [(from.x + to.x) / 2, (from.y + to.y) / 2, (from.z + to.z) / 2], quaternion: new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), d.normalize()) });
    }
  }
  return parts;
}

/** `head`: hair, ears and glasses, drawn near by only (PersonFigure; further off the hair is painted on the scalp). */
export interface FigureDetails { head: THREE.BufferGeometry; headset: THREE.BufferGeometry }

const detailCache = new Map<string, FigureDetails>();

export function detailsOf(base: BaseMesh, p: Person, dress: Dress, offline: boolean): FigureDetails {
  const key = `${p.id}|${offline ? 1 : 0}`;
  const hit = detailCache.get(key);
  if (hit) return hit;
  const { x, y, z, rx, ry } = base.head;
  const [long, part, volume, fringe] = dress.hairStyle;
  const face = bake(faceParts(base, p, dress));
  face.deleteAttribute("uv");
  face.setAttribute("hairStrand", new THREE.BufferAttribute(new Float32Array(face.getAttribute("position").count * 3), 3));
  const head = mergeGeometries([hairColored(base, { long: long === 1, part, volume, fringe }, dress.hair), face]);
  if (!head) throw new Error("figureLook: hair and face details could not be merged");
  const headset = bake([
    { geometry: new THREE.TorusGeometry(rx * 1.2, 0.007, 8, 24, Math.PI), color: "#2a2e38", position: [x, y + ry * 0.12, z], scale: [1, (ry / rx) * 1.02, 1.05] },
    { geometry: geo.sphere(0.03, 12, 8), color: "#2a2e38", position: [x - rx * 1.18, y, z], scale: [0.5, 1, 1] },
    { geometry: geo.sphere(0.03, 12, 8), color: "#2a2e38", position: [x + rx * 1.18, y, z], scale: [0.5, 1, 1] },
    { geometry: geo.box(0.006, 0.006, 0.1), color: "#2a2e38", position: [x + rx * 0.92, y - ry * 0.46, z + 0.07], rotation: [0.42, -0.3, 0] },
  ]);
  // Same material as the hair: no strands on it (the attribute must be there, or the GPU reads whatever was last set).
  headset.setAttribute("hairStrand", new THREE.BufferAttribute(new Float32Array(headset.getAttribute("position").count * 3), 3));
  const built: FigureDetails = { head, headset };
  detailCache.set(key, built);
  return built;
}

/** Colour is in the vertices of everything attached to a figure; no self-light, so white stays paper-white. */
export const DETAIL_MAT = withCameraFill(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.62, metalness: 0, envMapIntensity: 0.7 }), true);
export const PAPER_MAT = withCameraFill(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.92, metalness: 0, envMapIntensity: 0.4 }));
export const PHONE_MAT = new THREE.MeshStandardMaterial({ color: "#1b1d24", roughness: 0.35, metalness: 0.4 });

let paper: THREE.BufferGeometry | null = null;
export function paperGeometry(): THREE.BufferGeometry {
  paper ??= bake([
    { geometry: geo.box(0.21, 0.297, 0.004), color: "#d6d3cb" },
    { geometry: geo.box(0.15, 0.011, 0.006), color: "#3f4966", position: [0, 0.105, 0] },
    { geometry: geo.box(0.15, 0.007, 0.006), color: "#737d9c", position: [0, 0.07, 0] },
    { geometry: geo.box(0.15, 0.007, 0.006), color: "#737d9c", position: [0, 0.04, 0] },
    { geometry: geo.box(0.11, 0.007, 0.006), color: "#737d9c", position: [-0.02, 0.01, 0] },
  ]);
  return paper;
}
