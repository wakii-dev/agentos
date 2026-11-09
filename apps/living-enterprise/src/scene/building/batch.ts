/**
 * One way to draw the building's static parts cheaply (Stage 6B r2, owner: "siêu thực nhưng nhẹ"): every
 * part is a procedural geometry placed in a floor's local space and tagged with a FINISH (fabric, wood,
 * brushed metal, glass, …); at the end the parts of one finish are merged into ONE geometry, its colours
 * kept per vertex. So a floor's furniture, rooms and shell cost one draw call per finish however many
 * pieces it holds, and a new piece costs no draw call at all. Pure three.js (no React, no DOM): the unit
 * tests build the same geometry the renderer draws (floorIntegrity.test.ts).
 */
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

/** The materials a static part can be made of (building/finishes.ts makes one material each). */
export type Finish =
  | "fabric" | "leather" | "wood" | "metal" | "stone" | "felt" | "foliage" | "concrete"
  | "frame" | "soffit" | "glass" | "glow" | "screen" | "halo";

export const FINISHES: readonly Finish[] = ["fabric", "leather", "wood", "metal", "stone", "felt", "foliage", "concrete", "frame", "soffit", "glass", "glow", "screen", "halo"];

/** Finishes that cast shadows (glass, light and screens do not). */
export const SHADOW_FINISHES: ReadonlySet<Finish> = new Set<Finish>(["fabric", "leather", "wood", "metal", "stone", "felt", "foliage", "concrete", "frame"]);

export type Geometries = Partial<Record<Finish, THREE.BufferGeometry>>;

const _c = new THREE.Color();
const _n = new THREE.Matrix3();

/** One part waiting for its finish's merge: the shared geometry, where it goes, its colour (× gain). */
interface Part { geometry: THREE.BufferGeometry; matrix: THREE.Matrix4; r: number; g: number; b: number }

/**
 * A part's source geometry as the merge reads it: as it is when it has normals (indexed or not), else once
 * unindexed with flat normals computed (per source, so a shared unit shape is prepared once).
 */
const withNormals = new WeakMap<THREE.BufferGeometry, THREE.BufferGeometry>();
function sourceOf(geometry: THREE.BufferGeometry): THREE.BufferGeometry {
  if (geometry.getAttribute("normal")) return geometry;
  let g = withNormals.get(geometry);
  if (!g) {
    g = geometry.index ? geometry.toNonIndexed() : geometry.clone();
    g.computeVertexNormals();
    withNormals.set(geometry, g);
  }
  return g;
}

/** An attribute's own array when it can be read directly (not interleaved, not normalised, packed at `size`), else null. */
function plain(a: THREE.BufferAttribute | THREE.InterleavedBufferAttribute, size: number): ArrayLike<number> | null {
  return a instanceof THREE.BufferAttribute && !a.normalized && a.itemSize === size ? a.array : null;
}

/**
 * The parts of one finish merged into ONE indexed geometry with the attributes every finish shares (position,
 * normal, uv, colour), written straight into typed arrays: each part's vertices placed by its matrix (normals by
 * its normal matrix, renormalised), its uv copied (zero when it has none), its colour on every vertex, its
 * triangles (its own index, or its vertices in order) offset into the merged index. The same triangles, normals
 * and colours the per-part copy and merge built before (intro-2: that copy was most of the first frame's 1.6 s
 * task, the ground floor alone 0.8 M vertices), with no intermediate geometry.
 */
function merge(parts: readonly Part[]): THREE.BufferGeometry {
  let nv = 0;
  let ni = 0;
  for (const p of parts) {
    const pos = p.geometry.getAttribute("position");
    nv += pos.count;
    ni += p.geometry.index ? p.geometry.index.count : pos.count;
  }
  const position = new Float32Array(nv * 3);
  const normal = new Float32Array(nv * 3);
  const uv = new Float32Array(nv * 2);
  const color = new Float32Array(nv * 3);
  const index = nv > 65535 ? new Uint32Array(ni) : new Uint16Array(ni);
  let vo = 0;
  let io = 0;
  for (const p of parts) {
    const pos = p.geometry.getAttribute("position");
    const nor = p.geometry.getAttribute("normal");
    const tex = p.geometry.getAttribute("uv");
    const e = p.matrix.elements;
    const m = _n.getNormalMatrix(p.matrix).elements;
    const P = plain(pos, 3);
    const N = plain(nor, 3);
    const T = tex ? plain(tex, 2) : null;
    for (let i = 0; i < pos.count; i++) {
      const x = P ? P[i * 3] : pos.getX(i);
      const y = P ? P[i * 3 + 1] : pos.getY(i);
      const z = P ? P[i * 3 + 2] : pos.getZ(i);
      const o = (vo + i) * 3;
      position[o] = e[0] * x + e[4] * y + e[8] * z + e[12];
      position[o + 1] = e[1] * x + e[5] * y + e[9] * z + e[13];
      position[o + 2] = e[2] * x + e[6] * y + e[10] * z + e[14];
      const nx = N ? N[i * 3] : nor.getX(i);
      const ny = N ? N[i * 3 + 1] : nor.getY(i);
      const nz = N ? N[i * 3 + 2] : nor.getZ(i);
      const tx = m[0] * nx + m[3] * ny + m[6] * nz;
      const ty = m[1] * nx + m[4] * ny + m[7] * nz;
      const tz = m[2] * nx + m[5] * ny + m[8] * nz;
      const l = Math.sqrt(tx * tx + ty * ty + tz * tz) || 1;
      normal[o] = tx / l;
      normal[o + 1] = ty / l;
      normal[o + 2] = tz / l;
      color[o] = p.r;
      color[o + 1] = p.g;
      color[o + 2] = p.b;
      if (tex) { uv[(vo + i) * 2] = T ? T[i * 2] : tex.getX(i); uv[(vo + i) * 2 + 1] = T ? T[i * 2 + 1] : tex.getY(i); }
    }
    const idx = p.geometry.index;
    if (idx) { const I = idx.array; for (let k = 0; k < idx.count; k++) index[io + k] = I[k] + vo; }
    else for (let k = 0; k < pos.count; k++) index[io + k] = k + vo;
    io += idx ? idx.count : pos.count;
    vo += pos.count;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(position, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
  g.setAttribute("color", new THREE.BufferAttribute(color, 3));
  g.setIndex(new THREE.BufferAttribute(index, 1));
  g.computeBoundingBox();
  g.computeBoundingSphere();
  return g;
}

export class Batch {
  private parts = new Map<Finish, Part[]>();

  /** Add one part: `geometry` (not modified, read at build time) placed by `matrix`, coloured `color` × `gain` (gain > 1 = over the bloom threshold, glow only). */
  add(finish: Finish, geometry: THREE.BufferGeometry, matrix: THREE.Matrix4, color: THREE.ColorRepresentation = "#ffffff", gain = 1): void {
    const list = this.parts.get(finish) ?? [];
    _c.set(color).multiplyScalar(gain);
    list.push({ geometry: sourceOf(geometry), matrix: matrix.clone(), r: _c.r, g: _c.g, b: _c.b });
    this.parts.set(finish, list);
  }

  /** Merge each finish into one geometry. The batch is spent after this. */
  build(): Geometries {
    const out: Geometries = {};
    for (const [finish, list] of this.parts) out[finish] = merge(list);
    this.parts.clear();
    return out;
  }
}

export function disposeAll(g: Geometries): void {
  for (const f of FINISHES) g[f]?.dispose();
}

/** Unit shapes, scaled per part (never mutated). */
const BOX = new THREE.BoxGeometry(1, 1, 1);
const rounded = new Map<string, THREE.BufferGeometry>();
const cylinders = new Map<string, THREE.BufferGeometry>();

/** A bevelled box of the actual size (a rounded box cannot be scaled without stretching its bevel). */
export function roundedBox(w: number, h: number, d: number, r: number): THREE.BufferGeometry {
  const key = `${w}|${h}|${d}|${r}`;
  let g = rounded.get(key);
  if (!g) { g = new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2 - 1e-3, h / 2 - 1e-3, d / 2 - 1e-3)); rounded.set(key, g); }
  return g;
}

export function cylinder(rTop: number, rBottom: number, h: number, seg = 16): THREE.BufferGeometry {
  const key = `${rTop}|${rBottom}|${h}|${seg}`;
  let g = cylinders.get(key);
  if (!g) { g = new THREE.CylinderGeometry(rTop, rBottom, h, seg); cylinders.set(key, g); }
  return g;
}

const _m = new THREE.Matrix4();
const _q = new THREE.Quaternion();
const _e = new THREE.Euler();
const _p = new THREE.Vector3();
const _s = new THREE.Vector3();

export type V3 = readonly [number, number, number];

/**
 * A piece of furniture being built in its own local space (x across, y up, z forward), placed in the
 * floor by `base`. Every call adds one part to the batch.
 */
export class Piece {
  constructor(private batch: Batch, private base: THREE.Matrix4) {}

  /** A part of any geometry at local `at`, turned by `rot` (Euler XYZ), scaled by `scale`. */
  part(finish: Finish, color: THREE.ColorRepresentation, geometry: THREE.BufferGeometry, at: V3, rot: V3 = [0, 0, 0], scale: V3 = [1, 1, 1], gain = 1): this {
    _q.setFromEuler(_e.set(rot[0], rot[1], rot[2]));
    _m.compose(_p.set(at[0], at[1], at[2]), _q, _s.set(scale[0], scale[1], scale[2]));
    this.batch.add(finish, geometry, new THREE.Matrix4().multiplyMatrices(this.base, _m), color, gain);
    return this;
  }

  /** A box centred at `at`; bevelled when `r` > 0. */
  box(finish: Finish, color: THREE.ColorRepresentation, at: V3, size: V3, r = 0, rot: V3 = [0, 0, 0], gain = 1): this {
    return r > 0 ? this.part(finish, color, roundedBox(size[0], size[1], size[2], r), at, rot, [1, 1, 1], gain) : this.part(finish, color, BOX, at, rot, size, gain);
  }

  /** An upright cylinder centred at `at`. */
  cyl(finish: Finish, color: THREE.ColorRepresentation, at: V3, rTop: number, rBottom: number, h: number, seg = 16, rot: V3 = [0, 0, 0], gain = 1): this {
    return this.part(finish, color, cylinder(rTop, rBottom, h, seg), at, rot, [1, 1, 1], gain);
  }

  /** A child piece offset and turned about +y inside this one. */
  child(at: V3, ry = 0): Piece {
    _q.setFromAxisAngle(_p.set(0, 1, 0), ry);
    _m.compose(new THREE.Vector3(at[0], at[1], at[2]), _q, _s.set(1, 1, 1));
    return new Piece(this.batch, new THREE.Matrix4().multiplyMatrices(this.base, _m));
  }
}

/** A piece standing at plan (x, z) on the floor's walking surface, facing `ry`. */
export function pieceAt(batch: Batch, x: number, z: number, ry = 0, y = 0): Piece {
  return new Piece(batch, new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), ry), new THREE.Vector3(1, 1, 1)));
}
