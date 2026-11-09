/**
 * The Δ extra desks and people of the simulated half (spec R-26), by instancing: three draw calls whatever Δ
 * is (a workstation, a seated lite figure, and a soft pool of the simulated side's blue on the floor that marks "added
 * in the forecast": softPool.ts, no edge and no pulse, since no ring is drawn on a floor, owner 2026-11-08), on
 * camera layer 1, so only the right half's camera draws them (splitView.ts). Built from the real desk's
 * measures (anchors.WORKSTATION) in one vertex-coloured mesh each. Tagged with its floor and drawn only while
 * that floor is in full view (floor integrity, e2e/floors.spec.ts). Mounted only while the split is on;
 * unmounting disposes every geometry and material, so nothing leaks when it closes.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { WORKSTATION } from "../anchors";
import { bake } from "../avatarGeometry";
import { currentFloorView } from "../building/floorView";
import { sceneDebug } from "../sceneDebug";
import { geo } from "../sceneMaterials";
import { POOL_STRENGTH, POOL_Y_M, poolGeometry, poolMaterial } from "../softPool";
import { monitorStand } from "../Workstation";
import { SIMULATED_LAYER, splitView } from "./splitView";
import type { SplitTeam } from "./team";

const { desk, screen } = WORKSTATION;
const stand = monitorStand();
/** The pool's colour: the simulated side's accent, the `--color-accent` token (src/styles.css) the split HUD uses. */
export const SIMULATED_HEX = "#4f7cff";

function workstationGeometry(): THREE.BufferGeometry {
  return bake([
    { geometry: geo.box(desk.w, desk.thickness, desk.d), color: "#8a6a4c", position: [0, desk.topY, desk.z] },
    { geometry: geo.box(0.05, 0.7, desk.d - 0.08), color: "#4a443d", position: [-desk.w / 2 + 0.03, 0.355, desk.z] },
    { geometry: geo.box(0.05, 0.7, desk.d - 0.08), color: "#4a443d", position: [desk.w / 2 - 0.03, 0.355, desk.z] },
    { geometry: geo.box(0.5, 0.09, 0.5), color: "#6e6a62", position: [0, 0.4, 0.1] },
    { geometry: geo.box(0.46, 0.6, 0.07), color: "#6e6a62", position: [0, 0.74, -0.09] },
    { geometry: geo.cylinder(0.03, 0.03, 0.36, 10), color: "#4a4f5c", position: [0, 0.2, 0.1] },
    { geometry: geo.cylinder(0.3, 0.3, 0.03, 20), color: "#3a3e49", position: [0, 0.035, 0.1] },
    { geometry: geo.box(screen.w + 0.05, screen.h + 0.05, 0.03), color: "#6d7484", position: [0, screen.y, screen.z + 0.02] },
    { geometry: geo.box(0.06, stand.h, 0.04), color: "#6d7484", position: [0, stand.y, screen.z + 0.03] },
  ]);
}

/** A seated person, facing the desk (+z), in the simulated side's shirt. */
function personGeometry(): THREE.BufferGeometry {
  const shirt = "#5fb8ad";
  const skin = "#d4a283";
  const trousers = "#2b3242";
  return bake([
    { geometry: geo.box(0.36, 0.14, 0.44), color: trousers, position: [0, 0.52, 0.16] },
    { geometry: geo.box(0.32, 0.45, 0.12), color: trousers, position: [0, 0.27, 0.4] },
    { geometry: geo.capsule(0.16, 0.3), color: shirt, position: [0, 0.86, -0.02] },
    { geometry: geo.capsule(0.05, 0.28), color: shirt, position: [-0.21, 0.84, 0.14], rotation: [-1.1, 0, 0] },
    { geometry: geo.capsule(0.05, 0.28), color: shirt, position: [0.21, 0.84, 0.14], rotation: [-1.1, 0, 0] },
    { geometry: geo.cylinder(0.05, 0.05, 0.1, 10), color: skin, position: [0, 1.1, 0] },
    { geometry: geo.sphere(0.11, 20, 14), color: skin, position: [0, 1.24, 0.01] },
    { geometry: geo.halfSphere(0.116), color: "#2a211c", position: [0, 1.255, -0.005] },
  ]);
}

/** The pool's centre under the seated figure, seat-local (between the chair and the desk's front edge). */
const POOL_Z = 0.35;

interface Built { meshes: THREE.InstancedMesh[]; dispose(): void }

function build(capacity: number): Built {
  const solid = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.72, metalness: 0.08 });
  // The follow pool's own shader and profile, in the simulated side's blue at a hovered person's strength.
  const pool = poolMaterial().clone();
  pool.uniforms.uColor.value = new THREE.Color(SIMULATED_HEX);
  const pools = poolGeometry(capacity);
  (pools.getAttribute("iLight") as THREE.InstancedBufferAttribute).array.fill(POOL_STRENGTH.focus);
  const geometries = [workstationGeometry(), personGeometry(), pools];
  const meshes = geometries.map((g, i) => {
    const m = new THREE.InstancedMesh(g, i === 2 ? pool : solid, capacity);
    m.name = ["parallel-desks", "parallel-people", "parallel-pools"][i];
    m.layers.set(SIMULATED_LAYER);
    m.count = 0;
    return m;
  });
  return { meshes, dispose: () => { for (const g of geometries) g.dispose(); solid.dispose(); pool.dispose(); for (const m of meshes) m.dispose(); } };
}

const _m = new THREE.Matrix4();
/** The pool's plane lies in its own xy (softPool.ts): turned flat onto the floor, just over the rugs. */
const FLAT = new THREE.Matrix4().makeRotationX(-Math.PI / 2);

export function ExtraTeam({ team }: { team: SplitTeam }) {
  const group = useRef<THREE.Group>(null);
  const capacity = Math.max(1, team.seats.length);
  const built = useMemo(() => build(capacity), [capacity]);
  useEffect(() => () => built.dispose(), [built]);

  useLayoutEffect(() => {
    built.meshes.forEach((mesh, k) => {
      team.seats.forEach((p, i) => mesh.setMatrixAt(i, k === 2 ? _m.makeTranslation(p.x, team.y + POOL_Y_M, p.z + POOL_Z).multiply(FLAT) : _m.makeTranslation(p.x, team.y, p.z)));
      mesh.count = team.seats.length;
      mesh.instanceMatrix.needsUpdate = true;
      mesh.boundingSphere = null;
      mesh.boundingBox = null;
    });
  }, [built, team]);

  useFrame(() => {
    const g = group.current;
    if (!g) return;
    g.visible = splitView.on && currentFloorView().show[team.floor] === "full";
    if (import.meta.env.DEV) sceneDebug.split = { on: splitView.on, extraDesks: g.visible ? built.meshes[0].count : 0, extraPeople: g.visible ? built.meshes[1].count : 0 };
  });
  useEffect(() => () => { sceneDebug.split = { on: false, extraDesks: 0, extraPeople: 0 }; }, []);

  return (
    <group ref={group} name="parallel-extra" userData={{ floor: team.floor, level: "full" }}>
      {built.meshes.map((m) => <primitive key={m.name} object={m} />)}
    </group>
  );
}
