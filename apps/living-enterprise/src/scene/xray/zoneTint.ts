/**
 * The X-Ray floor of one storey (spec R-24, R-21): each department's zone a lit plate in its lens colour with
 * a brighter rim, all zones of the floor in ONE mesh (one draw call per floor in full view). Colours are
 * per vertex (RGBA), repainted in place when the values change: no new geometry, no new material. In the
 * storey's local space (y = 0 is its walking surface). Pure three.js.
 */
import * as THREE from "three";
import type { DepartmentId } from "@/domain/types";

export interface ZoneRect { id: DepartmentId; x: number; z: number; w: number; d: number }

/** Over the stone (+0.002) and the pod rugs (+0.016, their rim +0.03), under every desk foot and shoe. */
export const TINT_Y = 0.045;
/** Width of the rim round each zone. */
export const RIM_M = 0.14;
const FILL_ALPHA = 0.5;
const RIM_ALPHA = 0.95;
const NA_FILL_ALPHA = 0.28;

export interface ZoneTint {
  geometry: THREE.BufferGeometry;
  /** Vertex range of each zone: [first, count] of the fill, then of the rim. */
  ranges: Map<DepartmentId, { fill: [number, number]; rim: [number, number] }>;
  zones: ZoneRect[];
}

/** A zone clipped to the floor that is drawn: behind the section line on a cut floor; null when nothing is left. */
export function clipZone(z: ZoneRect, maxZ: number | null): ZoneRect | null {
  if (maxZ === null) return z;
  const z0 = z.z - z.d / 2;
  const z1 = Math.min(z.z + z.d / 2, maxZ);
  if (z1 - z0 < 0.5) return null;
  return { ...z, z: (z0 + z1) / 2, d: z1 - z0 };
}

function quad(out: number[], x0: number, z0: number, x1: number, z1: number): void {
  // Two triangles facing up (+y): (x0,z0) (x0,z1) (x1,z1) · (x0,z0) (x1,z1) (x1,z0).
  out.push(x0, TINT_Y, z0, x0, TINT_Y, z1, x1, TINT_Y, z1, x0, TINT_Y, z0, x1, TINT_Y, z1, x1, TINT_Y, z0);
}

export function buildZoneTint(zones: readonly ZoneRect[]): ZoneTint {
  const pos: number[] = [];
  const ranges: ZoneTint["ranges"] = new Map();
  for (const z of zones) {
    const x0 = z.x - z.w / 2, x1 = z.x + z.w / 2, z0 = z.z - z.d / 2, z1 = z.z + z.d / 2;
    const fillStart = pos.length / 3;
    quad(pos, x0 + RIM_M, z0 + RIM_M, x1 - RIM_M, z1 - RIM_M);
    const rimStart = pos.length / 3;
    quad(pos, x0, z0, x1, z0 + RIM_M);
    quad(pos, x0, z1 - RIM_M, x1, z1);
    quad(pos, x0, z0 + RIM_M, x0 + RIM_M, z1 - RIM_M);
    quad(pos, x1 - RIM_M, z0 + RIM_M, x1, z1 - RIM_M);
    ranges.set(z.id, { fill: [fillStart, rimStart - fillStart], rim: [rimStart, pos.length / 3 - rimStart] });
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geometry.setAttribute("normal", new THREE.Float32BufferAttribute(new Float32Array(pos.length).map((_, i) => (i % 3 === 1 ? 1 : 0)), 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(new Float32Array((pos.length / 3) * 4), 4));
  geometry.computeBoundingBox();
  geometry.computeBoundingSphere();
  return { geometry, ranges, zones: [...zones] };
}

const _c = new THREE.Color();
const _w = new THREE.Color("#ffffff");

/** Paints each zone: `hex` the fill (null ⇒ the zone is not painted), `na` a quieter fill. Returns true when a colour changed. */
export function paintZoneTint(t: ZoneTint, paint: (id: DepartmentId) => { hex: string; na: boolean } | null): boolean {
  const attr = t.geometry.getAttribute("color") as THREE.BufferAttribute;
  const arr = attr.array as Float32Array;
  let changed = false;
  const set = (first: number, count: number, r: number, g: number, b: number, a: number) => {
    for (let i = first; i < first + count; i++) {
      const k = i * 4;
      if (arr[k] !== r || arr[k + 1] !== g || arr[k + 2] !== b || arr[k + 3] !== a) { arr[k] = r; arr[k + 1] = g; arr[k + 2] = b; arr[k + 3] = a; changed = true; }
    }
  };
  for (const [id, r] of t.ranges) {
    const p = paint(id);
    if (!p) { set(r.fill[0], r.fill[1], 0, 0, 0, 0); set(r.rim[0], r.rim[1], 0, 0, 0, 0); continue; }
    _c.set(p.hex);
    set(r.fill[0], r.fill[1], _c.r, _c.g, _c.b, p.na ? NA_FILL_ALPHA : FILL_ALPHA);
    _c.lerp(_w, 0.35);
    set(r.rim[0], r.rim[1], _c.r, _c.g, _c.b, RIM_ALPHA);
  }
  if (changed) attr.needsUpdate = true;
  return changed;
}

/** The department whose zone holds the plan point (x, z), or null. */
export function zoneAt(zones: readonly ZoneRect[], x: number, z: number): DepartmentId | null {
  for (const r of zones) if (Math.abs(x - r.x) <= r.w / 2 && Math.abs(z - r.z) <= r.d / 2) return r.id;
  return null;
}
