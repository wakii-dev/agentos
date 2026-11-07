/**
 * Dresses the department zones so they read as furnished workplaces rather than empty mats: a
 * timber credenza along the zone's back edge, and a small lounge (rug, low table, two armchairs)
 * in whichever corner is furthest from the desks, columns and trees, each only where it fits. Placement is
 * computed from the data, never per department. All instanced: 6 draw calls for the whole floor.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useStore } from "@/engine/store";
import { credenzaAt, loungeSpot } from "./floorplan";
import { usePeople } from "./people";
import { geo, standardMat, woodMat } from "./sceneMaterials";

interface Place { x: number; y: number; z: number; ry?: number }

function usePlaces(ref: React.RefObject<THREE.InstancedMesh | null>, places: Place[]) {
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mx = new THREE.Matrix4();
    const q = new THREE.Quaternion();
    const up = new THREE.Vector3(0, 1, 0);
    const one = new THREE.Vector3(1, 1, 1);
    places.forEach((p, i) => { q.setFromAxisAngle(up, p.ry ?? 0); mx.compose(new THREE.Vector3(p.x, p.y, p.z), q, one); m.setMatrixAt(i, mx); });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [ref, places]);
}

export function ZoneDressing() {
  const departments = useStore((s) => s.departments);
  const workers = usePeople();
  // A zone full of desks has no room for either (floorplan answers null): it simply goes without.
  const spots = useMemo(() => departments.flatMap((d) => { const spot = loungeSpot(d, workers); return spot ? [{ d, spot }] : []; }), [departments, workers]);
  const credenzaBody = useMemo<Place[]>(() => departments.flatMap((d) => { const c = credenzaAt(d, workers); return c ? [{ x: c[0], y: 0.36, z: c[1] }] : []; }), [departments, workers]);
  const credenzaTop = useMemo<Place[]>(() => credenzaBody.map((p) => ({ ...p, y: 0.74 })), [credenzaBody]);
  const rugs = useMemo<Place[]>(() => spots.map(({ spot }) => ({ x: spot[0], y: 0.022, z: spot[1] })), [spots]);
  const tables = useMemo<Place[]>(() => spots.map(({ spot }) => ({ x: spot[0], y: 0.2, z: spot[1] })), [spots]);
  const seats = useMemo<Place[]>(() => spots.flatMap(({ spot }) => [{ x: spot[0] - 0.95, y: 0.25, z: spot[1], ry: Math.PI / 2 }, { x: spot[0] + 0.95, y: 0.25, z: spot[1], ry: -Math.PI / 2 }]), [spots]);
  const backs = useMemo<Place[]>(() => spots.flatMap(({ spot }) => [{ x: spot[0] - 1.26, y: 0.5, z: spot[1], ry: Math.PI / 2 }, { x: spot[0] + 1.26, y: 0.5, z: spot[1], ry: -Math.PI / 2 }]), [spots]);

  const a = useRef<THREE.InstancedMesh>(null); usePlaces(a, credenzaBody);
  const b = useRef<THREE.InstancedMesh>(null); usePlaces(b, credenzaTop);
  const c = useRef<THREE.InstancedMesh>(null); usePlaces(c, rugs);
  const e = useRef<THREE.InstancedMesh>(null); usePlaces(e, tables);
  const f = useRef<THREE.InstancedMesh>(null); usePlaces(f, seats);
  const g = useRef<THREE.InstancedMesh>(null); usePlaces(g, backs);

  const n = spots.length;
  const nc = credenzaBody.length;
  const fabric = standardMat("#7b6f62", 0.95, 0);
  return (
    <group>
      <instancedMesh ref={a} castShadow receiveShadow args={[geo.box(3.4, 0.72, 0.5), woodMat(), nc]} />
      <instancedMesh ref={b} castShadow args={[geo.box(3.5, 0.04, 0.56), standardMat("#6e6a62", 0.5, 0.05), nc]} />
      <instancedMesh ref={c} receiveShadow args={[geo.cylinder(1.7, 1.7, 0.02, 48), standardMat("#6a6358", 0.98, 0), n]} />
      <instancedMesh ref={e} castShadow args={[geo.cylinder(0.42, 0.42, 0.4, 24), woodMat(), n]} />
      <instancedMesh ref={f} castShadow args={[geo.rounded(0.72, 0.42, 0.72, 0.08), fabric, n * 2]} />
      <instancedMesh ref={g} castShadow args={[geo.rounded(0.72, 0.74, 0.16, 0.07), fabric, n * 2]} />
    </group>
  );
}
