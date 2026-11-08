/**
 * One way to draw the building's static parts cheaply (Stage 6B r2, owner: "siêu thực nhưng nhẹ"): every
 * part is a procedural geometry placed in a floor's local space and tagged with a FINISH (fabric, wood,
 * brushed metal, glass, …); at the end the parts of one finish are merged into ONE geometry, its colours
 * kept per vertex. So a floor's furniture, rooms and shell cost one draw call per finish however many
 * pieces it holds, and a new piece costs no draw call at all. Pure three.js (no React, no DOM): the unit
 * tests build the same geometry the renderer draws (floorIntegrity.test.ts).
 */
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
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

/** A part reduced to the attributes every finish shares: position, normal, uv, colour; never indexed. */
function prepare(geometry: THREE.BufferGeometry, matrix: THREE.Matrix4, color: THREE.ColorRepresentation, gain: number): THREE.BufferGeometry {
  const src = geometry.index ? geometry.toNonIndexed() : geometry.clone();
  const g = new THREE.BufferGeometry();
  const pos = src.getAttribute("position");
  g.setAttribute("position", pos.clone());
  if (src.getAttribute("normal")) g.setAttribute("normal", src.getAttribute("normal").clone());
  else { g.computeVertexNormals(); }
  const uv = src.getAttribute("uv");
  g.setAttribute("uv", uv ? uv.clone() : new THREE.Float32BufferAttribute(new Float32Array(pos.count * 2), 2));
  _c.set(color).multiplyScalar(gain);
  const col = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) { col[i * 3] = _c.r; col[i * 3 + 1] = _c.g; col[i * 3 + 2] = _c.b; }
  g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  g.applyMatrix4(matrix);
  return g;
}

export class Batch {
  private parts = new Map<Finish, THREE.BufferGeometry[]>();

  /** Add one part: `geometry` (not modified) placed by `matrix`, coloured `color` × `gain` (gain > 1 = over the bloom threshold, glow only). */
  add(finish: Finish, geometry: THREE.BufferGeometry, matrix: THREE.Matrix4, color: THREE.ColorRepresentation = "#ffffff", gain = 1): void {
    const list = this.parts.get(finish) ?? [];
    list.push(prepare(geometry, matrix, color, gain));
    this.parts.set(finish, list);
  }

  /** Merge each finish into one geometry. The batch is spent after this. */
  build(): Geometries {
    const out: Geometries = {};
    for (const [finish, list] of this.parts) {
      const merged = mergeGeometries(list, false);
      if (!merged) throw new Error(`batch: the ${finish} parts could not be merged`);
      merged.computeBoundingBox();
      merged.computeBoundingSphere();
      out[finish] = merged;
      for (const g of list) g.dispose();
    }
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
