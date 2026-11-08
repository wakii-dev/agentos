/**
 * The feature stair in the atrium (src/scene/building/plan.ts FLIGHTS): open timber treads on two
 * steel stringers, glass balustrades with a slim handrail. A flight belongs to the floor it rises
 * from: drawn when that floor is, gone with it when it is lifted off or cut away. Instanced: treads,
 * steel, glass are three draw calls for both flights.
 */
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { FLOOR_HEIGHT, FLOORS, floorY } from "@/engine/levels";
import { standardMat, woodMat } from "../sceneMaterials";
import { isCut, type FloorView } from "./floorView";
import { UNIT_BOX, useInstances, type Place } from "./instances";
import { FLIGHT_W, FLIGHTS, RISER_M, RISERS, type Flight } from "./plan";

const STEEL = standardMat("#2a2f3c", 0.38, 0.75);
const GLASS = new THREE.MeshStandardMaterial({ color: "#b9d2f0", transparent: true, opacity: 0.16, roughness: 0.08, metalness: 0.1, side: THREE.DoubleSide, depthWrite: false });
const BALUSTRADE_H = 0.95;

interface FlightParts { treads: Place[]; steel: Place[]; glass: Place[] }

export function flightParts(f: Flight): FlightParts {
  const y0 = floorY(f.from);
  const dz = f.zTop - f.zBottom;
  const run = Math.abs(dz);
  const tread = run / RISERS;
  const len = Math.hypot(run, FLOOR_HEIGHT);
  // Tilt that lays +z along the flight, rising from zBottom to zTop.
  const rx = Math.atan2(-FLOOR_HEIGHT, dz);
  const zMid = (f.zBottom + f.zTop) / 2;
  const out: FlightParts = { treads: [], steel: [], glass: [] };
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

export function Stair({ view }: { view: FloorView }) {
  const shown = useMemo(() => FLIGHTS.filter((f) => FLOORS.includes(f.from) && view.show[f.from] !== "hidden" && !isCut(view, f.from)), [view]);
  const parts = useMemo(() => {
    const all: FlightParts = { treads: [], steel: [], glass: [] };
    for (const f of shown) {
      const p = flightParts(f);
      all.treads.push(...p.treads);
      all.steel.push(...p.steel);
      all.glass.push(...p.glass);
    }
    return all;
  }, [shown]);
  const treads = useRef<THREE.InstancedMesh>(null);
  const steel = useRef<THREE.InstancedMesh>(null);
  const glass = useRef<THREE.InstancedMesh>(null);
  useInstances(treads, parts.treads);
  useInstances(steel, parts.steel);
  useInstances(glass, parts.glass);
  if (shown.length === 0) return null;
  // A flight joins the floor it rises from to the one above: the stair spans from its lowest flight's floor.
  const floor = Math.min(...shown.map((f) => f.from));
  const spans = Math.max(...shown.map((f) => f.from)) - floor + 2;
  return (
    <group name="stair" userData={{ floor, spans, level: "shell" }}>
      <instancedMesh ref={treads} castShadow receiveShadow args={[UNIT_BOX, woodMat(), parts.treads.length]} />
      <instancedMesh ref={steel} castShadow args={[UNIT_BOX, STEEL, parts.steel.length]} />
      <instancedMesh ref={glass} args={[UNIT_BOX, GLASS, parts.glass.length]} renderOrder={1} />
    </group>
  );
}
