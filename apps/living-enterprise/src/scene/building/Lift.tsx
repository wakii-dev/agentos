/**
 * The glass lift beside the atrium (src/scene/building/plan.ts LIFT): a steel-framed glass shaft
 * through every floor that is drawn, and the car, a lit glass cabin. The car waits at the floor in
 * view; while the walker rides it (walk mode, activity "lift") it carries them, read from the walk
 * rig's per-frame pose. Seen up close in walk mode, so the shaft glass is the physical material.
 * Four draw calls (posts and beams, glass, car shell, car light).
 */
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { CEILING_CLEAR, FLOORS, FLOOR_HEIGHT, floorY, SLAB_T } from "@/engine/levels";
import { glowMat, standardMat } from "../sceneMaterials";
import { EYE_HEIGHT } from "../walk/physics";
import { walkPose } from "../walk/walkPose";
import { isCut, type FloorView } from "./floorView";
import { UNIT_BOX, useInstances, type Place } from "./instances";
import { LIFT } from "./plan";

const STEEL = standardMat("#2a2f3c", 0.38, 0.75);
/** Standard, not physical, glass: the shaft runs through floors the camera is not on (physical glass is for the floor in view). */
const GLASS = new THREE.MeshStandardMaterial({ color: "#bcd6f5", transparent: true, opacity: 0.12, roughness: 0.08, metalness: 0.1, envMapIntensity: 1.1, side: THREE.DoubleSide, depthWrite: false });
const CAR_SHELL = standardMat("#8b919e", 0.32, 0.8);
const CAR_H = 2.5;
const cx = (LIFT.minX + LIFT.maxX) / 2;
const cz = (LIFT.minZ + LIFT.maxZ) / 2;
const w = LIFT.maxX - LIFT.minX;
const d = LIFT.maxZ - LIFT.minZ;

/** How high the shaft rises: to the ceiling of the highest floor drawn, never past a cut floor (the shaft stands in front of the section line). */
export function shaftTop(view: FloorView): number {
  let top = 0;
  for (const f of FLOORS) if (view.show[f] !== "hidden" && !isCut(view, f)) top = floorY(f) + CEILING_CLEAR;
  return top;
}

function beams(steel: Place[], y: number, h: number): void {
  steel.push({ x: cx, y, z: LIFT.minZ, s: [w, h, 0.1] }, { x: cx, y, z: LIFT.maxZ, s: [w, h, 0.1] });
  steel.push({ x: LIFT.minX, y, z: cz, s: [0.1, h, d] }, { x: LIFT.maxX, y, z: cz, s: [0.1, h, d] });
}

function shaftParts(top: number): { steel: Place[]; glass: Place[] } {
  const steel: Place[] = [];
  const glass: Place[] = [];
  for (const [x, z] of [[LIFT.minX, LIFT.minZ], [LIFT.maxX, LIFT.minZ], [LIFT.minX, LIFT.maxZ], [LIFT.maxX, LIFT.maxZ]]) {
    steel.push({ x, y: top / 2, z, s: [0.1, top, 0.1] });
  }
  // A beam round the shaft at every slab it passes between drawn floors, and a head beam under the top
  // ceiling (never into the slab of a floor that is not drawn), the glass between them, one pane per side per storey.
  for (let y = FLOOR_HEIGHT; y < top; y += FLOOR_HEIGHT) beams(steel, y - SLAB_T / 2, SLAB_T);
  beams(steel, top - 0.05, 0.1);
  for (let y0 = 0; y0 < top - 0.1; y0 += FLOOR_HEIGHT) {
    const h = Math.min(CEILING_CLEAR, top - y0);
    const y = y0 + h / 2;
    glass.push({ x: cx, y, z: LIFT.minZ, s: [w, h, 0.012] }, { x: cx, y, z: LIFT.maxZ, s: [w, h, 0.012] });
    glass.push({ x: LIFT.minX, y, z: cz, s: [0.012, h, d] }, { x: LIFT.maxX, y, z: cz, s: [0.012, h, d] });
  }
  return { steel, glass };
}

/** The car: floor, roof, and a corner post at each corner, local to its own floor level. */
const CAR: Place[] = [
  { x: 0, y: 0.04, z: 0, s: [w - 0.25, 0.08, d - 0.25] },
  { x: 0, y: CAR_H, z: 0, s: [w - 0.25, 0.1, d - 0.25] },
  ...[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([sx, sz]): Place => ({ x: sx * (w / 2 - 0.16), y: CAR_H / 2, z: sz * (d / 2 - 0.16), s: [0.05, CAR_H, 0.05] })),
  { x: -(w / 2 - 0.16), y: 1.0, z: 0, s: [0.04, 0.04, d - 0.4] },
];

export function Lift({ view }: { view: FloorView }) {
  const top = shaftTop(view);
  const parts = useMemo(() => shaftParts(top), [top]);
  const steel = useRef<THREE.InstancedMesh>(null);
  const glass = useRef<THREE.InstancedMesh>(null);
  const car = useRef<THREE.InstancedMesh>(null);
  const carGroup = useRef<THREE.Group>(null);
  useInstances(steel, parts.steel);
  useInstances(glass, parts.glass);
  useInstances(car, CAR);
  const rest = floorY(view.focus ?? 0);
  useFrame(() => {
    const g = carGroup.current;
    if (!g) return;
    const riding = walkPose.phase !== "idle" && walkPose.activity === "lift";
    g.position.y = riding ? walkPose.position[1] - EYE_HEIGHT : rest;
  });
  if (top <= 0) return null;
  const spans = Math.round((top - CEILING_CLEAR) / FLOOR_HEIGHT) + 1;
  return (
    <group name="lift" userData={{ floor: 0, spans, level: "shell" }}>
      <instancedMesh ref={steel} castShadow args={[UNIT_BOX, STEEL, parts.steel.length]} />
      <instancedMesh ref={glass} args={[UNIT_BOX, GLASS, parts.glass.length]} renderOrder={1} />
      <group ref={carGroup} name="lift-car" position={[cx, rest, cz]} userData={{ floor: view.focus ?? 0, level: "shell", moves: true }}>
        <instancedMesh ref={car} castShadow args={[UNIT_BOX, CAR_SHELL, CAR.length]} />
        <mesh position={[0, CAR_H - 0.06, 0]} geometry={UNIT_BOX} scale={[w - 0.6, 0.02, d - 0.6]} material={glowMat("#fff1dc", 1.4)} />
      </group>
    </group>
  );
}
