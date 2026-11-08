/**
 * The potted plants of a storey: instanced pots, trunks and leaves that fade for the view like the
 * columns (occluders.ts), in plan coordinates at floor level; the storey lifts them onto its floor
 * (building/Storey.tsx). The rest of the furniture is merged per floor (building/floorInterior.ts).
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { fadeGeometry, fadeMaterial, useOccluderFade, type Occluder } from "./occluders";
import { geo } from "./sceneMaterials";
import { PLANT_SPOTS } from "./floorplan";
import { LEAF } from "./building/pieces/greenery";

function placeInstances(mesh: THREE.InstancedMesh | null, places: { p: [number, number, number]; ry?: number; s?: number }[]) {
  if (!mesh) return;
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  places.forEach(({ p, ry = 0, s = 1 }, i) => {
    q.setFromAxisAngle(up, ry);
    m.compose(new THREE.Vector3(...p), q, new THREE.Vector3(s, s, s));
    mesh.setMatrixAt(i, m);
  });
  mesh.instanceMatrix.needsUpdate = true;
  mesh.computeBoundingSphere();
}

/** Foliage from individual leaves, seeded, one draw call for all of them. */
const LEAVES = 150;
const LEAF_MAT = fadeMaterial({ color: "#ffffff", roughness: 0.62, metalness: 0, side: THREE.DoubleSide });
const POT_MAT = fadeMaterial({ color: "#c9c6be", roughness: 0.55, metalness: 0.05 });
const TRUNK_MAT = fadeMaterial({ color: "#3a2a1c", roughness: 0.8, metalness: 0 });

/** The plants of one storey (plan spots [x, 0, z]; the parent group lifts them onto the floor at `floorY`). */
export function Plants({ spots = PLANT_SPOTS, floorY = 0 }: { spots?: readonly (readonly [number, number, number])[]; floorY?: number }) {
  const pots = useRef<THREE.InstancedMesh>(null);
  const trunks = useRef<THREE.InstancedMesh>(null);
  const leaves = useRef<THREE.InstancedMesh>(null);
  const n = spots.length;
  const occluders = useMemo<Occluder[]>(() => spots.map(([x, , z]) => ({ x, z, r: 0.55 })), [spots]);
  const leafShape = useMemo(() => fadeGeometry(LEAF, n * LEAVES), [n]);
  const potShape = useMemo(() => fadeGeometry(geo.cylinder(0.32, 0.26, 0.52, 20), n), [n]);
  const trunkShape = useMemo(() => fadeGeometry(geo.cylinder(0.03, 0.045, 0.75, 8), n), [n]);
  useEffect(() => () => { leafShape.dispose(); potShape.dispose(); trunkShape.dispose(); }, [leafShape, potShape, trunkShape]);
  useOccluderFade(occluders, [{ ref: pots, perItem: 1 }, { ref: trunks, perItem: 1 }, { ref: leaves, perItem: LEAVES }], floorY);
  useLayoutEffect(() => {
    placeInstances(pots.current, spots.map((p) => ({ p: [p[0], 0.26, p[2]] })));
    placeInstances(trunks.current, spots.map((p) => ({ p: [p[0], 0.85, p[2]] })));
    const m = leaves.current;
    if (m) {
      let seed = 7;
      const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
      const e = new THREE.Euler();
      const q = new THREE.Quaternion();
      const c = new THREE.Color();
      const mat = new THREE.Matrix4();
      const greens = ["#2b6a47", "#3f9262", "#25593c", "#4f9f6c"];
      let i = 0;
      for (const p of spots) {
        for (let k = 0; k < LEAVES; k++) {
          // A loose crown, denser towards its centre; leaves point outward and droop.
          const a = rnd() * Math.PI * 2;
          const r = Math.sqrt(rnd()) * 0.5;
          const y = 1.0 + rnd() * 0.95 - r * 0.35;
          e.set(0.2 + rnd() * 0.9, a + (rnd() - 0.5) * 0.9, (rnd() - 0.5) * 0.8);
          const size = 0.85 + rnd() * 0.75;
          mat.compose(new THREE.Vector3(p[0] + Math.sin(a) * r, y, p[2] + Math.cos(a) * r), q.setFromEuler(e), new THREE.Vector3(size, size, size));
          m.setMatrixAt(i, mat);
          m.setColorAt(i, c.set(greens[Math.floor(rnd() * greens.length)]));
          i++;
        }
      }
      m.instanceMatrix.needsUpdate = true;
      if (m.instanceColor) m.instanceColor.needsUpdate = true;
      m.computeBoundingSphere();
    }
  }, [spots]);
  return (
    <group>
      <instancedMesh ref={pots} castShadow receiveShadow args={[potShape, POT_MAT, n]} />
      <instancedMesh ref={trunks} castShadow args={[trunkShape, TRUNK_MAT, n]} />
      <instancedMesh ref={leaves} castShadow args={[leafShape, LEAF_MAT, n * LEAVES]} />
    </group>
  );
}
