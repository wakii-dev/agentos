/**
 * The feature stair in the atrium (src/scene/building/plan.ts FLIGHTS): open timber treads on two
 * steel stringers, glass balustrades with a slim handrail. A flight rises from one floor to the next, so
 * it lies in two storeys: up to the ceiling line of the floor it rises from (the underside of the slab
 * above) it belongs to that floor, and is drawn when that floor is; above that line (the last treads, the
 * stringers' heads through the slab, the balustrade arriving on the floor above) it belongs to the floor
 * above, and is drawn only when that floor is too. So with the floors above lifted off (a floor preset,
 * walking) nothing of the stair stands over the ceiling line (density-2 review: the stringers on floor 1
 * poked up past it). Cut away with its floor in the tower in section. Instanced: treads, steel, glass are
 * three draw calls for both flights.
 */
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { CEILING_CLEAR, FLOOR_HEIGHT, FLOORS, floorY, type FloorIndex } from "@/engine/levels";
import { standardMat, woodMat } from "../sceneMaterials";
import { isCut, type FloorView } from "./floorView";
import { UNIT_BOX, useInstances, type Place } from "./instances";
import { FLIGHT_W, FLIGHTS, RISER_M, RISERS, type Flight } from "./plan";

const STEEL = standardMat("#2a2f3c", 0.38, 0.75);
const GLASS = new THREE.MeshStandardMaterial({ color: "#b9d2f0", transparent: true, opacity: 0.16, roughness: 0.08, metalness: 0.1, side: THREE.DoubleSide, depthWrite: false });
const BALUSTRADE_H = 0.95;

export interface FlightParts { treads: Place[]; steel: Place[]; glass: Place[] }

const empty = (): FlightParts => ({ treads: [], steel: [], glass: [] });

/** Top of a placed box (unit box scaled by `s`, tilted by `rx` about x): the highest of its corners. */
export function topOf(p: Place): number {
  const [, sy, sz] = p.s ?? [1, 1, 1];
  const rx = p.rx ?? 0;
  return p.y + (Math.abs(Math.cos(rx)) * sy + Math.abs(Math.sin(rx)) * sz) / 2;
}

/**
 * A tilted box (stringer, rail, glass) cut square across its length where its top reaches `y`: the part below,
 * whose highest corner is at `y`, and the part above. Either may be null.
 */
export function splitAt(p: Place, y: number): [Place | null, Place | null] {
  if (topOf(p) <= y) return [p, null];
  const [sx, sy, len] = p.s ?? [1, 1, 1];
  const rx = p.rx ?? 0;
  // The box's length runs along (0, −sin rx, cos rx), its height along (0, cos rx, sin rx): at length t from the centre its
  // top is the centre's height plus t times the rise, plus half the height's vertical reach. Take t along the rising way.
  const up = -Math.sin(rx);
  const dir = up >= 0 ? 1 : -1;
  const rise = Math.abs(up);
  const reach = (Math.abs(Math.cos(rx)) * sy) / 2;
  if (rise < 1e-6) return [null, p];
  const t = (y - p.y - reach) / rise;
  if (t <= -len / 2) return [null, p];
  const piece = (a: number, b: number): Place => {
    const m = (a + b) / 2;
    return { ...p, y: p.y + m * rise, z: p.z + dir * m * Math.cos(rx), s: [sx, sy, b - a] };
  };
  return [piece(-len / 2, t), piece(t, len / 2)];
}

/** Every part of a flight, as built (the whole flight, from the floor it rises from to the one above). */
export function flightParts(f: Flight): FlightParts {
  const y0 = floorY(f.from);
  const dz = f.zTop - f.zBottom;
  const run = Math.abs(dz);
  const tread = run / RISERS;
  const len = Math.hypot(run, FLOOR_HEIGHT);
  // Tilt that lays +z along the flight, rising from zBottom to zTop.
  const rx = Math.atan2(-FLOOR_HEIGHT, dz);
  const zMid = (f.zBottom + f.zTop) / 2;
  const out = empty();
  for (let i = 0; i < RISERS; i++) {
    out.treads.push({ x: f.x, y: y0 + (i + 1) * RISER_M - 0.025, z: f.zBottom + Math.sign(dz) * tread * (i + 0.5), s: [FLIGHT_W, 0.05, tread + 0.02] });
  }
  for (const side of [-1, 1]) {
    const x = f.x + side * (FLIGHT_W / 2 + 0.03);
    out.steel.push({ x, y: y0 + FLOOR_HEIGHT / 2 - 0.12, z: zMid, rx, s: [0.05, 0.28, len] });
    out.steel.push({ x, y: y0 + FLOOR_HEIGHT / 2 + BALUSTRADE_H + 0.02, z: zMid, rx, s: [0.05, 0.04, len] });
    out.glass.push({ x, y: y0 + FLOOR_HEIGHT / 2 + BALUSTRADE_H / 2, z: zMid, rx, s: [0.012, BALUSTRADE_H, len] });
  }
  return out;
}

/** A flight split at the ceiling line of the floor it rises from: what belongs to that floor, and what to the floor above. */
export function flightStoreys(f: Flight): { own: FlightParts; above: FlightParts } {
  const ceiling = floorY(f.from) + CEILING_CLEAR;
  const all = flightParts(f);
  const own = empty();
  const above = empty();
  for (const k of ["treads", "steel", "glass"] as const) {
    for (const p of all[k]) {
      const [lo, hi] = splitAt(p, ceiling);
      if (lo) own[k].push(lo);
      if (hi) above[k].push(hi);
    }
  }
  return { own, above };
}

/** What the stair draws in a view: per flight its own storey's part, and the part above when that floor is drawn too. */
export function stairInView(view: FloorView): { parts: FlightParts; floor: FloorIndex; spans: number } | null {
  const shown = FLIGHTS.filter((f) => FLOORS.includes(f.from) && view.show[f.from] !== "hidden" && !isCut(view, f.from));
  if (shown.length === 0) return null;
  const parts = empty();
  let top = 0;
  for (const f of shown) {
    const { own, above } = flightStoreys(f);
    const up = (f.from + 1) as FloorIndex;
    const withAbove = FLOORS.includes(up) && view.show[up] !== "hidden";
    for (const k of ["treads", "steel", "glass"] as const) parts[k].push(...own[k], ...(withAbove ? above[k] : []));
    top = Math.max(top, withAbove ? up : f.from);
  }
  // The stair spans from its lowest flight's floor to the highest storey it draws in (building/floorIntegrity.ts `spans`).
  const floor = Math.min(...shown.map((f) => f.from)) as FloorIndex;
  return { parts, floor, spans: top - floor + 1 };
}

export function Stair({ view }: { view: FloorView }) {
  const drawn = useMemo(() => stairInView(view), [view]);
  const parts = drawn?.parts ?? empty();
  const treads = useRef<THREE.InstancedMesh>(null);
  const steel = useRef<THREE.InstancedMesh>(null);
  const glass = useRef<THREE.InstancedMesh>(null);
  useInstances(treads, parts.treads);
  useInstances(steel, parts.steel);
  useInstances(glass, parts.glass);
  if (!drawn) return null;
  return (
    <group name="stair" userData={{ floor: drawn.floor, spans: drawn.spans, level: "shell" }}>
      <instancedMesh ref={treads} castShadow receiveShadow args={[UNIT_BOX, woodMat(), parts.treads.length]} />
      <instancedMesh ref={steel} castShadow args={[UNIT_BOX, STEEL, parts.steel.length]} />
      <instancedMesh ref={glass} args={[UNIT_BOX, GLASS, parts.glass.length]} renderOrder={1} />
    </group>
  );
}
