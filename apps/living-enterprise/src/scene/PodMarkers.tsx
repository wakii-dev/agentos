/**
 * The floor language of the office: each team pod sits on its own low rug in the lead's department
 * colour, edged with a hairline of light, with a double ring under the lead and a thin rod from
 * the ceiling to where the pod's banner hangs. Always on. No beams, nothing animated. The lead's
 * ring is theirs, not the chair's: it goes with them when they get up (round 3: a ring pulsing on
 * an empty chair read as a marker with no owner).
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { OFFICE } from "@/engine/presets";
import { useStore } from "@/engine/store";
import { liveAnchor } from "./liveAnchor";
import { geo, glowMat, mix } from "./sceneMaterials";
import { BANNER_Y, usePods, type Pod } from "./pods";

const RUG_Y = 0.016;
const EDGE_Y = 0.03;
const CORNER_M = 0.6;
const EDGE_M = 0.045;
/** Charcoal with a warm cast: a rug dark enough to read on pale stone, quiet enough not to shout. */
const RUG_BASE = "#34302c";

function roundedRect(w: number, d: number, r: number): THREE.Shape {
  const x = w / 2;
  const z = d / 2;
  const s = new THREE.Shape();
  s.moveTo(-x + r, -z);
  s.lineTo(x - r, -z);
  s.absarc(x - r, -z + r, r, -Math.PI / 2, 0, false);
  s.lineTo(x, z - r);
  s.absarc(x - r, z - r, r, 0, Math.PI / 2, false);
  s.lineTo(-x + r, z);
  s.absarc(-x + r, z - r, r, Math.PI / 2, Math.PI, false);
  s.lineTo(-x, -z + r);
  s.absarc(-x + r, -z + r, r, Math.PI, Math.PI * 1.5, false);
  return s;
}

/** A rounded rectangle lying on the floor, optionally as a frame of the given width. */
export function floorShape(w: number, d: number, r: number, frame = 0): THREE.ShapeGeometry {
  const outer = roundedRect(w, d, r);
  if (frame > 0) outer.holes.push(new THREE.Path(roundedRect(w - frame * 2, d - frame * 2, Math.max(0.01, r - frame)).getPoints(10)));
  return new THREE.ShapeGeometry(outer, 10).rotateX(-Math.PI / 2);
}

function PodMarker({ pod }: { pod: Pod }) {
  const { x, z, w, d } = pod.rect;
  const rug = useMemo(() => floorShape(w, d, CORNER_M), [w, d]);
  const edge = useMemo(() => floorShape(w - 0.1, d - 0.1, CORNER_M, EDGE_M), [w, d]);
  const rugMat = useMemo(() => new THREE.MeshStandardMaterial({ color: mix(RUG_BASE, pod.color, 0.13), roughness: 0.96, metalness: 0, envMapIntensity: 0.3 }), [pod.color]);
  useEffect(() => () => { rug.dispose(); edge.dispose(); rugMat.dispose(); }, [rug, edge, rugMat]);
  const [hx, hz] = pod.head;
  const rod = OFFICE.wallHeight - BANNER_Y;
  const headRing = useRef<THREE.Group>(null);
  useFrame(() => {
    const g = headRing.current;
    if (!g) return;
    const [fx, fz] = liveAnchor(useStore.getState(), pod.lead).feet;
    g.position.set(fx, EDGE_Y, fz);
  });
  return (
    <group name={`pod-${pod.id}`}>
      <mesh position={[x, RUG_Y, z]} geometry={rug} material={rugMat} receiveShadow />
      <mesh position={[x, EDGE_Y, z]} geometry={edge} material={glowMat(pod.color, 1.35)} renderOrder={2} />
      {/* The head of the pod: a double ring under the lead, wherever they are standing or sitting. */}
      <group ref={headRing} name="pod-head-ring" position={[hx, EDGE_Y, hz]} rotation={[-Math.PI / 2, 0, 0]}>
        <mesh geometry={geo.ring(0.9, 0.96, 56)} material={glowMat(pod.color, 1.9)} renderOrder={2} />
        <mesh geometry={geo.ring(0.8, 0.82, 56)} material={glowMat(pod.color, 1.1, 0.7)} renderOrder={2} />
      </group>
      <mesh position={[pod.banner[0], BANNER_Y + rod / 2, pod.banner[2]]} geometry={geo.cylinder(0.012, 0.012, rod, 6)} material={glowMat(pod.color, 0.9, 0.7)} />
    </group>
  );
}

export function PodMarkers() {
  const pods = usePods();
  return <group name="pods">{pods.map((p) => <PodMarker key={p.id} pod={p} />)}</group>;
}
