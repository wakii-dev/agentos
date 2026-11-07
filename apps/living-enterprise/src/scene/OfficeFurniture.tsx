/**
 * Non-workstation furniture: glass meeting room (long table, chairs, wall display), reception
 * at the entrance (+z), instanced plants and a lounge corner. Everything procedural.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { MEETING_ROOM } from "@/engine/presets";
import { fadeGeometry, fadeMaterial, useOccluderFade, type Occluder } from "./occluders";
import { geo, glowMat, makeDashboardTexture, standardMat, woodMat } from "./sceneMaterials";
import { LOUNGE_Z, PLANT_SPOTS, RECEPTION_Z } from "./floorplan";

const ROOM_H = 3.1;
const GLASS = new THREE.MeshPhysicalMaterial({
  color: "#c3dcff", transparent: true, opacity: 0.06, roughness: 0.08, metalness: 0, specularIntensity: 0.08, envMapIntensity: 1.2, side: THREE.DoubleSide, depthWrite: false,
});
const FRAME = standardMat("#3b4260", 0.42, 0.7);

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

export function MeetingRoom() {
  const { x, z, w, d } = MEETING_ROOM;
  const seats = useRef<THREE.InstancedMesh>(null);
  const backs = useRef<THREE.InstancedMesh>(null);
  const stems = useRef<THREE.InstancedMesh>(null);
  const chairs = useMemo(() => {
    const out: { p: [number, number, number]; ry: number }[] = [];
    for (let i = 0; i < 4; i++) {
      const cx = x - 2.1 + i * 1.4;
      out.push({ p: [cx, 0, z + 1.05], ry: Math.PI });
      out.push({ p: [cx, 0, z - 1.05], ry: 0 });
    }
    return out;
  }, [x, z]);
  useLayoutEffect(() => {
    placeInstances(seats.current, chairs.map((c) => ({ ...c, p: [c.p[0], 0.46, c.p[2]] })));
    placeInstances(backs.current, chairs.map((c) => ({ ...c, p: [c.p[0] - Math.sin(c.ry) * 0.24, 0.78, c.p[2] - Math.cos(c.ry) * 0.24] })));
    placeInstances(stems.current, chairs.map((c) => ({ ...c, p: [c.p[0], 0.21, c.p[2]] })));
  }, [chairs]);
  const display = useMemo(() => makeDashboardTexture(), []);
  const displayMat = useMemo(() => new THREE.MeshBasicMaterial({ map: display, toneMapped: false, color: new THREE.Color(1.25, 1.25, 1.25) }), [display]);
  const doorHalf = 1.0;
  const sideW = w / 2 - doorHalf;
  return (
    <group>
      {/* Glass box; the door on the +z side is glass too, so no band of unglazed room shows through. */}
      <mesh position={[x, ROOM_H / 2, z - d / 2]} geometry={geo.plane(w, ROOM_H)} material={GLASS} />
      <mesh position={[x - w / 2, ROOM_H / 2, z]} rotation={[0, Math.PI / 2, 0]} geometry={geo.plane(d, ROOM_H)} material={GLASS} />
      <mesh position={[x + w / 2, ROOM_H / 2, z]} rotation={[0, -Math.PI / 2, 0]} geometry={geo.plane(d, ROOM_H)} material={GLASS} />
      <mesh position={[x - doorHalf - sideW / 2, ROOM_H / 2, z + d / 2]} geometry={geo.plane(sideW, ROOM_H)} material={GLASS} />
      <mesh position={[x + doorHalf + sideW / 2, ROOM_H / 2, z + d / 2]} geometry={geo.plane(sideW, ROOM_H)} material={GLASS} />
      <mesh position={[x, ROOM_H / 2, z + d / 2]} geometry={geo.plane(doorHalf * 2, ROOM_H)} material={GLASS} />
      <mesh position={[x + doorHalf - 0.14, 1.1, z + d / 2 + 0.04]} geometry={geo.box(0.022, 0.9, 0.022)} material={standardMat("#c8ccd6", 0.3, 0.9)} />
      <mesh position={[x, ROOM_H, z + d / 2]} geometry={geo.box(w + 0.1, 0.1, 0.1)} material={FRAME} />
      <mesh position={[x, ROOM_H, z - d / 2]} geometry={geo.box(w + 0.1, 0.1, 0.1)} material={FRAME} />
      {[-1, 1].map((sx) => <mesh key={sx} position={[x + sx * w / 2, ROOM_H, z]} geometry={geo.box(0.1, 0.1, d + 0.1)} material={FRAME} />)}
      {[[-w / 2, -d / 2], [w / 2, -d / 2], [-w / 2, d / 2], [w / 2, d / 2]].map(([ox, oz], i) => (
        <mesh key={i} position={[x + ox, ROOM_H / 2, z + oz]} geometry={geo.box(0.12, ROOM_H, 0.12)} material={FRAME} />
      ))}
      {/* Long table + two slab legs, under a linear pendant that makes it the room's focal point. */}
      <mesh castShadow receiveShadow position={[x, 0.74, z]} geometry={geo.box(5.6, 0.07, 1.3)} material={woodMat()} />
      <mesh position={[x, 2.3, z]} geometry={geo.box(4.4, 0.035, 0.09)} material={glowMat("#fff1dc", 1.7)} />
      {[-1.9, 1.9].map((ox) => <mesh key={`rod${ox}`} position={[x + ox, 2.7, z]} geometry={geo.cylinder(0.006, 0.006, 0.8, 6)} material={standardMat("#8a8f9e", 0.35, 0.85)} />)}
      {[-2.2, 2.2].map((ox) => <mesh key={ox} castShadow position={[x + ox, 0.36, z]} geometry={geo.box(0.12, 0.72, 1.0)} material={standardMat("#1b2036", 0.6, 0.3)} />)}
      <instancedMesh ref={seats} castShadow args={[geo.rounded(0.5, 0.09, 0.5, 0.035), standardMat("#4d4740", 0.9, 0.02), chairs.length]} />
      <instancedMesh ref={stems} castShadow args={[geo.cylinder(0.022, 0.2, 0.42, 14), standardMat("#a4abbb", 0.32, 0.85), chairs.length]} />
      <instancedMesh ref={backs} castShadow args={[geo.rounded(0.48, 0.55, 0.075, 0.03), standardMat("#4d4740", 0.9, 0.02), chairs.length]} />
      {/* Wall display on the back wall. */}
      <mesh position={[x, 1.85, z - d / 2 + 0.12]} geometry={geo.box(3.3, 1.9, 0.08)} material={standardMat("#0d1020", 0.3, 0.6)} />
      <mesh position={[x, 1.85, z - d / 2 + 0.165]} geometry={geo.plane(3.1, 1.72)} material={displayMat} />
      <mesh position={[x, 0.025, z]} geometry={geo.flatPlane(w - 0.3, d - 0.3)} material={standardMat("#1a2038", 0.95, 0)} receiveShadow />
    </group>
  );
}

export function Reception() {
  return (
    <group position={[0, 0, RECEPTION_Z]}>
      <mesh castShadow receiveShadow position={[0, 0.52, 0]} geometry={geo.box(4.4, 1.04, 0.8)} material={woodMat()} />
      <mesh position={[0, 1.06, 0]} geometry={geo.box(4.6, 0.05, 1.0)} material={standardMat("#6e6a62", 0.5, 0.05)} />
      <mesh position={[0, 0.3, 0.41]} geometry={geo.box(4.2, 0.05, 0.02)} material={glowMat("#22d3ee", 1.4)} />
      {/* Slim totem display beside the desk. */}
      <mesh castShadow position={[-3.6, 1.2, 0.2]} geometry={geo.box(0.6, 2.4, 0.16)} material={woodMat()} />
      <mesh position={[-3.6, 1.3, 0.29]} geometry={geo.plane(0.5, 1.9)} material={glowMat("#4f7cff", 0.45)} />
    </group>
  );
}

/** Foliage from individual leaves, seeded, one draw call for all of them. */
const LEAVES = 150;
function leafGeometry(): THREE.BufferGeometry {
  // A pointed leaf folded along its spine: eight triangles, so a thousand of them cost nothing.
  const pts = [0, 0, 0, 0.055, 0.012, 0.09, 0, -0.008, 0.11, -0.055, 0.012, 0.09, 0.05, 0.012, 0.19, 0, -0.008, 0.22, -0.05, 0.012, 0.19, 0, 0, 0.32];
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  g.setIndex([0, 1, 2, 0, 2, 3, 1, 4, 2, 2, 4, 5, 2, 5, 6, 2, 6, 3, 4, 7, 5, 5, 7, 6]);
  g.computeVertexNormals();
  return g;
}
const LEAF_MAT = fadeMaterial({ color: "#ffffff", roughness: 0.62, metalness: 0, side: THREE.DoubleSide });
const POT_MAT = fadeMaterial({ color: "#c9c6be", roughness: 0.55, metalness: 0.05 });
const TRUNK_MAT = fadeMaterial({ color: "#3a2a1c", roughness: 0.8, metalness: 0 });
const PLANT_OCCLUDERS: Occluder[] = PLANT_SPOTS.map(([x, , z]) => ({ x, z, r: 0.55 }));

export function Plants() {
  const pots = useRef<THREE.InstancedMesh>(null);
  const trunks = useRef<THREE.InstancedMesh>(null);
  const leaves = useRef<THREE.InstancedMesh>(null);
  const n = PLANT_SPOTS.length;
  const leafShape = useMemo(() => fadeGeometry(leafGeometry(), n * LEAVES), [n]);
  const potShape = useMemo(() => fadeGeometry(geo.cylinder(0.32, 0.26, 0.52, 20), n), [n]);
  const trunkShape = useMemo(() => fadeGeometry(geo.cylinder(0.03, 0.045, 0.75, 8), n), [n]);
  useOccluderFade(PLANT_OCCLUDERS, [{ ref: pots, perItem: 1 }, { ref: trunks, perItem: 1 }, { ref: leaves, perItem: LEAVES }]);
  useLayoutEffect(() => {
    placeInstances(pots.current, PLANT_SPOTS.map((p) => ({ p: [p[0], 0.26, p[2]] })));
    placeInstances(trunks.current, PLANT_SPOTS.map((p) => ({ p: [p[0], 0.85, p[2]] })));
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
      for (const p of PLANT_SPOTS) {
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
  }, []);
  return (
    <group>
      <instancedMesh ref={pots} castShadow receiveShadow args={[potShape, POT_MAT, n]} />
      <instancedMesh ref={trunks} castShadow args={[trunkShape, TRUNK_MAT, n]} />
      <instancedMesh ref={leaves} castShadow args={[leafShape, LEAF_MAT, n * LEAVES]} />
    </group>
  );
}

function Sofa({ position, rotationY = 0 }: { position: [number, number, number]; rotationY?: number }) {
  const cushion = standardMat("#6b6157", 0.95, 0);
  return (
    <group position={position} rotation={[0, rotationY, 0]}>
      <mesh castShadow receiveShadow position={[0, 0.25, 0]} geometry={geo.rounded(2.4, 0.5, 0.95, 0.09)} material={cushion} />
      <mesh castShadow position={[0, 0.65, -0.36]} geometry={geo.rounded(2.4, 0.5, 0.24, 0.09)} material={cushion} />
      {[-1.1, 1.1].map((ox) => <mesh key={ox} castShadow position={[ox, 0.42, 0]} geometry={geo.rounded(0.22, 0.34, 0.95, 0.08)} material={cushion} />)}
    </group>
  );
}

export function Lounge() {
  const zFront = LOUNGE_Z;
  return (
    <group>
      <Sofa position={[-18.5, 0, zFront]} rotationY={Math.PI} />
      <Sofa position={[18.5, 0, zFront]} rotationY={Math.PI} />
      <mesh castShadow position={[-18.5, 0.2, zFront - 1.6]} geometry={geo.cylinder(0.55, 0.55, 0.4, 24)} material={standardMat("#2c2622", 0.4, 0.1)} />
      <mesh castShadow position={[18.5, 0.2, zFront - 1.6]} geometry={geo.cylinder(0.55, 0.55, 0.4, 24)} material={standardMat("#2c2622", 0.4, 0.1)} />
    </group>
  );
}
