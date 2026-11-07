/**
 * Landmark 81, Bitexco Financial Tower and a generic cable-stayed bridge, built from primitives.
 * Merged per building, so each costs one or two draw calls. Scale and silhouette over detail.
 */
import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { facadeMaterial } from "./cityMaterial";
import { BITEXCO, BRIDGE, LANDMARK_81, LANDMARK_SHAFTS } from "./saigon";
import { glowMat, standardMat } from "./sceneMaterials";
import { FOG, GROUND_Y } from "./WorldBackdrop";

/** Four-sided tapered shaft: a square in plan, seen corner-on by default, rotated to face the axes. */
function shaft(x: number, z: number, y0: number, y1: number, w0: number, w1: number): THREE.BufferGeometry {
  const h = y1 - y0;
  return new THREE.CylinderGeometry((w1 / 2) * Math.SQRT2, (w0 / 2) * Math.SQRT2, h, 4, 1).rotateY(Math.PI / 4).toNonIndexed().translate(x, y0 + h / 2, z);
}

function merged(parts: THREE.BufferGeometry[]): THREE.BufferGeometry {
  const stripped = parts.map((g) => { const c = g.index ? g.toNonIndexed() : g; c.computeVertexNormals(); return c; });
  const out = mergeGeometries(stripped);
  if (!out) throw new Error("SaigonLandmarks: could not merge building parts");
  return out;
}

const CELL = 34;

function landmarkGeometry(): { body: THREE.BufferGeometry; lights: THREE.BufferGeometry } {
  const body: THREE.BufferGeometry[] = [];
  const lights: THREE.BufferGeometry[] = [];
  for (const [c, r, height] of LANDMARK_SHAFTS) {
    const x = c * CELL;
    const z = r * CELL;
    const top = height;
    // Each shaft narrows in two stages, so the bundle reads as stepped bamboo rather than a block.
    const mid = top * 0.72;
    body.push(shaft(x, z, 0, mid, CELL, CELL * 0.9));
    body.push(shaft(x, z, mid, top, CELL * 0.84, CELL * 0.68));
    lights.push(shaft(x, z, top + 0.2, top + 2.2, CELL * 0.7, CELL * 0.7));
  }
  // The crown tapers hard, then the spire: the shape nothing else in the skyline has.
  body.push(shaft(0, 0, 461 - 34, 461 + 6, CELL * 0.62, CELL * 0.14));
  lights.push(shaft(0, 0, 461 + 6, 461 + 24, 3, 0.8));
  return { body: merged(body), lights: merged(lights) };
}

function bitexcoGeometry(): { body: THREE.BufferGeometry; helipad: THREE.BufferGeometry; rim: THREE.BufferGeometry } {
  const H = BITEXCO.height;
  // The lotus bud, as the real tower reads: an oval plan swelling to its fullest above the middle,
  // then a long taper that ends in a narrow rounded crown, not a needle. The helipad is the tell: a
  // thin disc cantilevered off one flank at level 52 (about 191 m), its edge lit at dusk.
  const profile: [number, number][] = [[0, 22], [30, 25], [76, 33], [122, 37], [166, 34], [204, 27], [238, 17], [H - 8, 9], [H - 2, 5], [H, 2.5]];
  const body = new THREE.LatheGeometry(profile.map(([y, r]) => new THREE.Vector2(r, y)), 28).scale(1, 1, 0.78);
  const PAD_Y = 191;
  const PAD_R = 23;
  const PAD_X = 32;
  const helipad = new THREE.CylinderGeometry(PAD_R, PAD_R * 0.92, 2.6, 32).translate(PAD_X, PAD_Y, 0);
  const rim = new THREE.TorusGeometry(PAD_R - 0.6, 0.9, 6, 48).rotateX(Math.PI / 2).translate(PAD_X, PAD_Y + 1.3, 0);
  return { body, helipad, rim };
}

function Bridge() {
  const y = GROUND_Y + BRIDGE.deckHeight;
  const half = BRIDGE.length / 2;
  const parts = useMemo(() => {
    const steel: THREE.BufferGeometry[] = [new THREE.BoxGeometry(BRIDGE.length, 3.5, 26).translate(0, y, 0)];
    const cables: THREE.BufferGeometry[] = [];
    for (const px of [-half * 0.42, half * 0.42]) {
      const top = GROUND_Y + BRIDGE.pylonHeight;
      for (const pz of [-13, 13]) {
        const leg = new THREE.Vector3(px, top, 0).sub(new THREE.Vector3(px, GROUND_Y, pz));
        steel.push(new THREE.BoxGeometry(5, leg.length(), 5).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), leg.clone().normalize())).translate(px, GROUND_Y + leg.y / 2, pz / 2));
      }
      for (let i = 1; i <= 5; i++) {
        for (const dir of [-1, 1]) {
          const from = new THREE.Vector3(px, top - 3 - i * 4.5, 0);
          const to = new THREE.Vector3(px + dir * i * 30, y, 0);
          const d = to.clone().sub(from);
          cables.push(new THREE.BoxGeometry(2.2, d.length(), 2.2).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().normalize())).translate((from.x + to.x) / 2, (from.y + to.y) / 2, 0));
        }
      }
    }
    return { steel: merged(steel), cables: merged(cables), lights: new THREE.BoxGeometry(BRIDGE.length, 0.8, 27).translate(0, y + 2.4, 0) };
  }, [y, half]);
  useEffect(() => () => { parts.steel.dispose(); parts.cables.dispose(); parts.lights.dispose(); }, [parts]);
  return (
    <group position={[BRIDGE.x, 0, BRIDGE.z]} rotation={[0, -1.21, 0]}>
      <mesh geometry={parts.steel} material={standardMat("#59607a", 0.6, 0.3)} />
      <mesh geometry={parts.cables} material={glowMat("#ffe6c8", 0.55)} />
      <mesh geometry={parts.lights} material={glowMat("#ffc98a", 1.4)} />
    </group>
  );
}

export function SaigonLandmarks() {
  const landmark = useMemo(() => landmarkGeometry(), []);
  const bitexco = useMemo(() => bitexcoGeometry(), []);
  const landmarkMat = useMemo(() => facadeMaterial({ cell: [12, 14], litRatio: 0.62, glow: 1.9, base: "#141a33", cool: "#dbe7ff", warm: "#ffd9a6", warmShare: 0.5, seed: 0.41, groundY: GROUND_Y, hazeHeight: 3000, haze: FOG, mirror: 0.45, fog: false, detailFar: 9000, hero: true }), []);
  const bitexcoMat = useMemo(() => facadeMaterial({ cell: [3.2, 7], litRatio: 0.6, glow: 1.7, base: "#1d1b2e", cool: "#ffe6c4", warm: "#ffc98a", warmShare: 0.85, seed: 0.63, groundY: GROUND_Y, hazeHeight: 3000, haze: FOG, mirror: 0.45, fog: false, detailFar: 3400, hero: true }), []);
  useEffect(() => () => { landmark.body.dispose(); landmark.lights.dispose(); bitexco.body.dispose(); bitexco.helipad.dispose(); bitexco.rim.dispose(); landmarkMat.dispose(); bitexcoMat.dispose(); }, [landmark, bitexco, landmarkMat, bitexcoMat]);
  return (
    <group name="saigon-landmarks">
      <group position={[LANDMARK_81.x, GROUND_Y, LANDMARK_81.z]}>
        <mesh geometry={landmark.body} material={landmarkMat} />
        <mesh geometry={landmark.lights} material={glowMat("#ffe9d0", 2.0)} />
      </group>
      <group position={[BITEXCO.x, GROUND_Y, BITEXCO.z]} rotation={[0, -0.91, 0]}>
        <mesh geometry={bitexco.body} material={bitexcoMat} />
        <mesh geometry={bitexco.helipad} material={standardMat("#6a6478", 0.55, 0.3)} />
        <mesh geometry={bitexco.rim} material={glowMat("#ffd9a6", 2.2)} />
      </group>
      <Bridge />
    </group>
  );
}
