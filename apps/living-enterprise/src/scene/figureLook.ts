/**
 * What a person on the rig looks like. figureShader.ts paints the clothes and the face; here the
 * mannequin is tailored once in its rest pose, and hair, nose, glasses and headset are built to fit
 * the actual surface of its head, so nothing floats off the skin or leaves a gap in the scalp.
 * Buffers are shared: a figure adds a material and a few hundred vertices of hair.
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { KIND_HEX } from "@/ui/labels";
import { bake, type BakePart } from "./avatarGeometry";
import { withCameraFill, type Dress, type HeadBox } from "./figureShader";
import { isHuman, type Person } from "./people";
import { desaturate, geo, mix } from "./sceneMaterials";

export interface BaseMesh {
  geometry: THREE.BufferGeometry;
  head: HeadBox;
  /** Distance from the head's centre to its skin, along a unit direction. */
  headRadius: (x: number, y: number, z: number) => number;
}

const baseMeshes = new WeakMap<object, BaseMesh>();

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
    if (/upper_arm/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.72; v.z = p.z + (v.z - p.z) * 0.72; };
    if (/forearm/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.8; v.z = p.z + (v.z - p.z) * 0.8; };
    if (/shoulder/.test(n)) return (v) => { v.y = p.y + (v.y - p.y) * 0.76; v.z = p.z + (v.z - p.z) * 0.76; v.x *= 0.95; };
    if (/spine/.test(n)) return (v) => { v.x *= 0.9; v.z = p.z + (v.z - p.z) * 0.82; };
    if (/hips/.test(n)) return (v) => { v.x *= 0.92; v.z = p.z + (v.z - p.z) * 0.86; };
    if (/neck/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 0.72; v.z = p.z + (v.z - p.z) * 0.72; };
    if (/head/.test(n)) return (v) => { v.sub(headC).multiplyScalar(0.92).add(headC); };
    if (/shin/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 1.08; v.z = p.z + (v.z - p.z) * 1.08; };
    if (/foot|toe/.test(n)) return (v) => { v.x = p.x + (v.x - p.x) * 1.12; };
    return () => {};
  });
  const v = new THREE.Vector3();
  const sum = new THREE.Vector3();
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
  }
}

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
  const bones = dominantBones(geometry, skeleton.bones.map((b) => b.name));
  // Wide across the clothes, where lumps read as armour; hands and head keep their own shapes.
  smoothOverSeams(geometry, 0.05, (i) => /hand|f_|thumb|head/.test(bones[i]));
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

/** The hair's edge, as an angle down from the crown, by how far round from the forehead (0) to the nape (π). */
const HAIRLINE: [number, number][] = [[0, 0.88], [0.5, 0.86], [0.95, 1.0], [1.3, 1.36], [1.62, 1.4], [2.05, 1.72], [2.6, 2.02], [Math.PI, 2.1]];
function hairlineAt(phi: number): number {
  const a = Math.abs(phi);
  for (let i = 1; i < HAIRLINE.length; i++) {
    const [p0, t0] = HAIRLINE[i - 1];
    const [p1, t1] = HAIRLINE[i];
    if (a <= p1) { const u = (a - p0) / (p1 - p0); const s = u * u * (3 - 2 * u); return t0 + (t1 - t0) * s; }
  }
  return HAIRLINE[HAIRLINE.length - 1][1];
}

interface HairStyle { long: boolean; part: number; volume: number; /** A fringe over the forehead: the hairline comes down at the front. */ fringe: number }

const smooth = (a: number, b: number, v: number) => { const u = Math.max(0, Math.min(1, (v - a) / (b - a))); return u * u * (3 - 2 * u); };

/**
 * Hair shrink-wrapped to the head it sits on: rings from the crown down to the hairline, each point
 * lifted off that direction's actual skin, tucked back under at the edge. No scalp can show.
 */
function hairShell(base: BaseMesh, style: HairStyle): { position: Float32Array; shade: Float32Array; index: number[] } {
  const RINGS = 16;
  const SEGS = 44;
  const { x: cx, y: cy, z: cz } = base.head;
  const position = new Float32Array((RINGS + 1) * SEGS * 3);
  const shade = new Float32Array((RINGS + 1) * SEGS);
  let seed = style.long ? 11 : 5;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  const streak = Array.from({ length: SEGS }, () => 0.88 + rnd() * 0.24);
  // No ruler-straight hairline: it wanders a little from strand to strand.
  const wander = Array.from({ length: SEGS }, (_, s) => { const a = (s / SEGS) * Math.PI * 2; return 0.03 * Math.sin(a * 3 + style.part) + 0.018 * Math.sin(a * 7 + 1.3 * style.part); });
  const { rx, ry, rz } = base.head;
  for (let r = 0; r <= RINGS; r++) {
    const t = r / RINGS;
    for (let s = 0; s < SEGS; s++) {
      const phi = -Math.PI + (s / SEGS) * Math.PI * 2;
      const aphi = Math.abs(phi);
      const hang = style.long ? smooth(1.1, 2.0, aphi) : 0;
      // A side parting: the fringe sits higher on one side.
      const line = hairlineAt(phi) + style.part * 0.2 * Math.sin(phi) * (1 - smooth(0.5, 1.6, aphi)) + hang * 0.26 + wander[s] * smooth(0.6, 1, t)
        + style.fringe * 0.42 * (1 - smooth(0.35, 1.1, aphi));
      const theta = t * line;
      const dx = Math.sin(theta) * Math.sin(phi);
      const dy = Math.cos(theta);
      const dz = Math.sin(theta) * Math.cos(phi);
      const lift = style.volume * (0.011 + 0.009 * Math.max(0, dy) + 0.005 * (1 - smooth(0.2, 0.9, aphi)) * smooth(0.4, 0.8, t)) * (1 - smooth(0.68, 1, t)) - 0.002 * smooth(0.88, 1, t);
      // The neck's vertices count as head for skinning: cap the radius, or the hair bulges into a knot at the nape.
      const shape = 1 / Math.hypot(dx / rx, dy / ry, dz / rz);
      const skin = Math.min(base.headRadius(dx, dy, dz), shape * 1.04) + lift;
      const drop = hang * smooth(0.55, 1, t) * 0.055;
      const i = (r * SEGS + s) * 3;
      position[i] = cx + dx * skin * (1 + hang * smooth(0.6, 1, t) * 0.08);
      position[i + 1] = cy + dy * skin - drop;
      position[i + 2] = cz + dz * skin - hang * smooth(0.6, 1, t) * 0.012;
      // Strands by segment, a soft sheen across the crown, darker into the edge.
      shade[r * SEGS + s] = streak[s] * (1 + 0.28 * Math.exp(-(((t - 0.38) / 0.16) ** 2))) * (1 - 0.25 * smooth(0.8, 1, t));
    }
  }
  const index: number[] = [];
  for (let r = 0; r < RINGS; r++) {
    for (let s = 0; s < SEGS; s++) {
      const a = r * SEGS + s;
      const b = r * SEGS + (s + 1) % SEGS;
      const c = a + SEGS;
      const d = b + SEGS;
      index.push(a, c, b, b, c, d);
    }
  }
  return { position, shade, index };
}

const hairCache = new WeakMap<BaseMesh, Map<string, THREE.BufferGeometry>>();
function hairGeometry(base: BaseMesh, style: HairStyle): THREE.BufferGeometry {
  const byStyle = hairCache.get(base) ?? new Map<string, THREE.BufferGeometry>();
  hairCache.set(base, byStyle);
  const key = `${style.long}|${style.part}|${style.volume}|${style.fringe}`;
  const hit = byStyle.get(key);
  if (hit) return hit;
  const { position, shade, index } = hairShell(base, style);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setAttribute("shade", new THREE.BufferAttribute(shade, 1));
  g.setIndex(index);
  g.computeVertexNormals();
  byStyle.set(key, g);
  return g;
}

function hairColored(base: BaseMesh, style: HairStyle, hex: string): THREE.BufferGeometry {
  const shared = hairGeometry(base, style);
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", shared.getAttribute("position"));
  g.setAttribute("normal", shared.getAttribute("normal"));
  g.setIndex(shared.getIndex());
  const shade = shared.getAttribute("shade");
  const c = new THREE.Color(hex);
  const rgb = new Float32Array(shade.count * 3);
  for (let i = 0; i < shade.count; i++) { const k = shade.getX(i); rgb.set([c.r * k, c.g * k, c.b * k], i * 3); }
  g.setAttribute("color", new THREE.BufferAttribute(rgb, 3));
  return g;
}

/** What ordinary office staff wear, in warm natural colours. None near skin tone, none blown out under the lights. */
const WARDROBE = [
  { jacket: "#6d2f2a", trousers: "#2c2723", shirt: "#d9d2c4", tie: false },
  { jacket: "#4a4540", trousers: "#2b2825", shirt: "#d9d3c6", tie: false },
  { jacket: "#4f5a3a", trousers: "#2a2822", shirt: "#d8d1bf", tie: true },
  { jacket: "#8a3f1f", trousers: "#3a3129", shirt: "#ded7c6", tie: false },
  { jacket: "#3e3129", trousers: "#6f6455", shirt: "#d9d3c4", tie: true },
  { jacket: "#8f6f22", trousers: "#2e2a26", shirt: "#e0dacc", tie: false },
];

export function hashOf(id: string): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) % 1009;
  return h;
}

/**
 * A digital worker's shirt under the dark suit: crisp white, pale grey, or a dark knit worn without a tie.
 * `dark` shirts never take a tie.
 */
const DIGITAL_SHIRTS = [
  { shirt: "#eef1f4", dark: false },
  { shirt: "#d7dde3", dark: false },
  { shirt: "#232a33", dark: true },
] as const;

/** How a digital worker's own skin tone is cooled: a person, a shade more even and composed than one. */
const DIGITAL_SKIN_COOL = "#a9aeb7";

/**
 * The difference is the message: human colleagues dress as ordinary office staff in their own warm,
 * natural colours, solid and with no light on them; a digital worker wears a dark, tailored suit in its
 * own outfit colour (navy, slate, deep green, src/demo) with the kind's colour in the piping, the tie and a
 * lit ID on a lanyard, and has a person's face with one thin light line at the temple (figureShader.ts,
 * `accent` set). Polish after Gate 6B (blind review: "uniform shiny green mannequins with visors"): no
 * visor, no glowing core, no rim glow; matte cloth and skin; shirt, tie and hair vary per person.
 */
export function dressOf(p: Person, offline: boolean): Dress {
  const tone = (hex: string) => (offline ? desaturate(hex) : hex);
  const { look } = p;
  const h = hashOf(p.id);
  if (isHuman(p)) {
    const w = WARDROBE[h % WARDROBE.length];
    return { skin: tone(look.skin), hair: tone(look.hair), jacket: tone(w.jacket), trousers: tone(w.trousers), shoe: tone("#33261d"), shirt: tone(w.shirt), tie: tone(mix(w.jacket, "#000000", 0.35)), accent: null, hasTie: w.tie, lanyard: tone("#26221e") };
  }
  const accent = offline ? desaturate(KIND_HEX[p.kind]) : KIND_HEX[p.kind];
  // The person's own outfit colour, deepened to a dark suit: no two pods in one uniform.
  const suit = mix(look.outfit, "#15181d", 0.5);
  const s = DIGITAL_SHIRTS[(h >> 1) % DIGITAL_SHIRTS.length];
  return {
    skin: tone(mix(look.skin, DIGITAL_SKIN_COOL, 0.22)),
    hair: tone(mix(look.hair, "#0d1014", 0.3)),
    jacket: tone(suit),
    trousers: tone(mix(suit, "#0a0d12", 0.5)),
    shoe: tone("#14171c"),
    shirt: tone(s.shirt),
    tie: tone(mix(accent, "#0b1424", 0.55)),
    accent,
    hasTie: !s.dark && (h >> 3) % 3 !== 0,
    lanyard: tone(mix(accent, "#0d141c", 0.74)),
  };
}

/**
 * A digital worker's hair, by id: the person's own cut (as for a colleague), or close-cropped. Never the
 * bare mannequin scalp.
 */
function digitalHair(style: HairStyle, h: number): HairStyle {
  return (h >> 4) % 3 === 0 ? { long: false, part: style.part, volume: 0.32, fringe: 0 } : style;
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
      return { geometry: geo.sphere(0.024, 10, 8), color: dress.skin, position: [ex, ey, ez], scale: [0.34, 1, 0.62] };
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

export interface FigureDetails { head: THREE.BufferGeometry; headset: THREE.BufferGeometry }

const detailCache = new Map<string, FigureDetails>();

export function detailsOf(base: BaseMesh, p: Person, dress: Dress, offline: boolean): FigureDetails {
  const key = `${p.id}|${offline ? 1 : 0}`;
  const hit = detailCache.get(key);
  if (hit) return hit;
  const { x, y, z, rx, ry } = base.head;
  const h = hashOf(p.id);
  // Long or short, parted left or right, three volumes, with or without a fringe: 24 heads of hair, by id.
  const style: HairStyle = { long: p.look.build === "b", part: h % 2 === 0 ? 1 : -1, volume: [0.85, 1.1, 1.35][h % 3], fringe: (h >> 2) % 3 === 0 ? 1 : 0 };
  // Everyone has hair and their own glasses; a digital worker's temple line is painted by the body shader.
  const face = bake(faceParts(base, p, dress));
  face.deleteAttribute("uv");
  const merged = mergeGeometries([hairColored(base, isHuman(p) ? style : digitalHair(style, h), dress.hair), face]);
  if (!merged) throw new Error("figureLook: hair and face details could not be merged");
  const built: FigureDetails = {
    head: merged,
    headset: bake([
      { geometry: new THREE.TorusGeometry(rx * 1.2, 0.007, 8, 24, Math.PI), color: "#2a2e38", position: [x, y + ry * 0.12, z], scale: [1, (ry / rx) * 1.02, 1.05] },
      { geometry: geo.sphere(0.03, 12, 8), color: "#2a2e38", position: [x - rx * 1.18, y, z], scale: [0.5, 1, 1] },
      { geometry: geo.sphere(0.03, 12, 8), color: "#2a2e38", position: [x + rx * 1.18, y, z], scale: [0.5, 1, 1] },
      { geometry: geo.box(0.006, 0.006, 0.1), color: "#2a2e38", position: [x + rx * 0.92, y - ry * 0.46, z + 0.07], rotation: [0.42, -0.3, 0] },
    ]),
  };
  detailCache.set(key, built);
  return built;
}

/** Colour is in the vertices of everything attached to a figure; no self-light, so white stays paper-white. */
export const DETAIL_MAT = withCameraFill(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.62, metalness: 0, envMapIntensity: 0.7 }));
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
