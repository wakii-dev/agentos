/**
 * The building: polished stone floor (reflections quality-gated), zones marked by a thin line of
 * light, perimeter floor-to-ceiling glass with mullions that cast long dusk shadows, columns, and
 * a timber-baffled ceiling with linear lights and a perimeter cove. Furniture that is not a
 * workstation lives in OfficeFurniture.tsx, zone furnishings and signs in ZoneDressing.tsx.
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { MeshReflectorMaterial } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { OFFICE } from "@/engine/presets";
import { fadeGeometry, fadeMaterial, useOccluderFade, type Occluder } from "./occluders";
import { geo, glowMat, makeRadialTexture, makeStoneTexture, standardMat, woodMat } from "./sceneMaterials";
import { Lounge, MeetingRoom, Plants, Reception } from "./OfficeFurniture";
import { ZoneDressing } from "./ZoneDressing";
import { PodMarkers } from "./PodMarkers";
import { BrandWall } from "./BrandWall";
import { COLUMN_XY } from "./floorplan";
import { CEILING_STRIP_LEN, CEILING_STRIPS } from "./ceilingPlan";

const HALF_W = OFFICE.width / 2;
const HALF_D = OFFICE.depth / 2;
const H = OFFICE.wallHeight;
const ENTRANCE_HALF = 2.4;
const FLOOR_COLOR = "#77736b";

function FloorPlate({ reflections }: { reflections: boolean }) {
  const stone = useMemo(() => {
    const t = makeStoneTexture();
    t.repeat.set(OFFICE.width / 2.4, OFFICE.depth / 2.4);
    return t;
  }, []);
  useEffect(() => () => stone.dispose(), [stone]);
  const plain = useMemo(() => new THREE.MeshStandardMaterial({ map: stone, color: FLOOR_COLOR, roughness: 0.62, metalness: 0.05, envMapIntensity: 1.0 }), [stone]);
  return (
    <group>
      <mesh receiveShadow position={[0, -0.15, 0]} geometry={geo.box(OFFICE.width, 0.3, OFFICE.depth)} material={standardMat(FLOOR_COLOR, 0.35, 0.3, { envMapIntensity: 1.2 })} />
      {reflections ? (
        <mesh receiveShadow position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(OFFICE.width, OFFICE.depth)}>
          <MeshReflectorMaterial
            map={stone}
            resolution={1024}
            blur={[420, 160]}
            mixBlur={0.75}
            mixStrength={0.72}
            mixContrast={1.05}
            depthScale={0.7}
            minDepthThreshold={0.4}
            maxDepthThreshold={1.5}
            mirror={0.3}
            color={FLOOR_COLOR}
            roughness={0.62}
            metalness={0.05}
          />
        </mesh>
      ) : (
        <mesh receiveShadow position={[0, 0.002, 0]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(OFFICE.width, OFFICE.depth)} material={plain} />
      )}
    </group>
  );
}

const GLASS = new THREE.MeshPhysicalMaterial({
  color: "#a9c8f5", transparent: true, opacity: 0.06, roughness: 0.1, metalness: 0, reflectivity: 0.9, specularIntensity: 0.08,
  envMapIntensity: 1.2, side: THREE.DoubleSide, depthWrite: false,
});

/** Upright mullions at the given plan positions, one instanced draw. */
function Mullions({ positions, material }: { positions: [number, number][]; material: THREE.Material }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mat = new THREE.Matrix4();
    positions.forEach(([x, z], i) => { mat.makeTranslation(x, H / 2, z); m.setMatrixAt(i, mat); });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [positions]);
  return <instancedMesh ref={ref} args={[geo.box(0.09, H, 0.09), material, positions.length]} frustumCulled={false} />;
}

function GlassWalls() {
  const [sides, front] = useMemo(() => {
    const side: [number, number][] = [];
    const face: [number, number][] = [];
    const step = 2.3;
    for (let x = -HALF_W; x <= HALF_W + 0.01; x += step) { side.push([x, -HALF_D]); if (Math.abs(x) > ENTRANCE_HALF + 0.1) face.push([x, HALF_D]); }
    for (let z = -HALF_D + step; z < HALF_D - 0.01; z += step) { side.push([-HALF_W, z]); side.push([HALF_W, z]); }
    face.push([-ENTRANCE_HALF, HALF_D], [ENTRANCE_HALF, HALF_D]);
    return [side, face];
  }, []);
  const frontW = HALF_W - ENTRANCE_HALF;
  const frontX = ENTRANCE_HALF + frontW / 2;
  const frame = standardMat("#3b4260", 0.42, 0.7);
  // The front wall steps aside for a camera outside the front of the building (the default view
  // looks in over it): otherwise its top rail and mullions bar the whole floor like a fence.
  const frontWall = useRef<THREE.Group>(null);
  useFrame(({ camera }) => { if (frontWall.current) frontWall.current.visible = camera.position.z < HALF_D; });
  return (
    <group>
      <mesh position={[0, H / 2, -HALF_D]} geometry={geo.plane(OFFICE.width, H)} material={GLASS} />
      <mesh position={[-HALF_W, H / 2, 0]} rotation={[0, Math.PI / 2, 0]} geometry={geo.plane(OFFICE.depth, H)} material={GLASS} />
      <mesh position={[HALF_W, H / 2, 0]} rotation={[0, -Math.PI / 2, 0]} geometry={geo.plane(OFFICE.depth, H)} material={GLASS} />
      <Mullions positions={sides} material={frame} />
      <group ref={frontWall}>
        <mesh position={[-frontX, H / 2, HALF_D]} geometry={geo.plane(frontW, H)} material={GLASS} />
        <mesh position={[frontX, H / 2, HALF_D]} geometry={geo.plane(frontW, H)} material={GLASS} />
        {/* Entrance header + rails + a low skirting that grounds the glass. */}
        <mesh position={[0, H - 0.25, HALF_D]} geometry={geo.box(ENTRANCE_HALF * 2 + 0.3, 0.5, 0.16)} material={standardMat("#1b2140", 0.4, 0.7)} />
        <Mullions positions={front} material={frame} />
        <mesh position={[0, H - 0.04, HALF_D]} geometry={geo.box(OFFICE.width, 0.08, 0.12)} material={frame} />
        <mesh position={[0, 0.06, HALF_D]} geometry={geo.box(OFFICE.width, 0.12, 0.14)} material={frame} />
      </group>
      <mesh position={[0, H - 0.04, -HALF_D]} geometry={geo.box(OFFICE.width, 0.08, 0.12)} material={frame} />
      <mesh position={[0, 0.06, -HALF_D]} geometry={geo.box(OFFICE.width, 0.12, 0.14)} material={frame} />
      {[-HALF_W, HALF_W].map((x) => (
        <group key={`s${x}`}>
          <mesh position={[x, H - 0.04, 0]} geometry={geo.box(0.12, 0.08, OFFICE.depth)} material={frame} />
          <mesh position={[x, 0.06, 0]} geometry={geo.box(0.14, 0.12, OFFICE.depth)} material={frame} />
        </group>
      ))}
    </group>
  );
}

const COLUMN_OCCLUDERS: Occluder[] = COLUMN_XY.map(([x, z]) => ({ x, z, r: 0.39 }));

function Columns() {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mat = new THREE.Matrix4();
    COLUMN_XY.forEach(([x, z], i) => { mat.makeTranslation(x, H / 2, z); m.setMatrixAt(i, mat); });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, []);
  const shape = useMemo(() => fadeGeometry(geo.box(0.55, H, 0.55), COLUMN_XY.length), []);
  const material = useMemo(() => fadeMaterial({ color: "#8e867b", roughness: 0.62, metalness: 0.05 }), []);
  useEffect(() => () => { shape.dispose(); material.dispose(); }, [shape, material]);
  useOccluderFade(COLUMN_OCCLUDERS, [{ ref, perItem: 1 }]);
  return <instancedMesh ref={ref} castShadow receiveShadow args={[shape, material, COLUMN_XY.length]} />;
}

const CEILING_MAT = new THREE.MeshStandardMaterial({ color: "#4f4438", roughness: 0.9, metalness: 0, emissive: new THREE.Color("#1c1610"), emissiveIntensity: 0.5 });

/** Timber baffles and linear lights under a one-sided slab. Hidden when the camera rises above it. */
function Ceiling() {
  const group = useRef<THREE.Group>(null);
  const strips = useRef<THREE.InstancedMesh>(null);
  const halos = useRef<THREE.InstancedMesh>(null);
  const baffles = useRef<THREE.InstancedMesh>(null);
  // Laid out from the floor plan (ceilingPlan.ts): over every pod row, front to back.
  const slots = CEILING_STRIPS;
  const baffleZ = useMemo(() => {
    const out: number[] = [];
    for (let z = -HALF_D + 0.9; z < HALF_D - 0.5; z += 2.4) out.push(z);
    return out;
  }, []);
  useLayoutEffect(() => {
    const mat = new THREE.Matrix4();
    const s = strips.current;
    const h = halos.current;
    const b = baffles.current;
    if (!s || !h || !b) return;
    slots.forEach(([x, z], i) => {
      mat.makeTranslation(x, H - 0.2, z);
      s.setMatrixAt(i, mat);
      mat.makeTranslation(x, H - 0.21, z);
      h.setMatrixAt(i, mat);
    });
    baffleZ.forEach((z, i) => { mat.makeTranslation(0, H - 0.08, z); b.setMatrixAt(i, mat); });
    for (const m of [s, h, b]) { m.instanceMatrix.needsUpdate = true; m.computeBoundingSphere(); }
  }, [slots, baffleZ]);
  const haloMat = useMemo(() => new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: new THREE.Color("#ffe9cf").multiplyScalar(0.34), transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }), []);
  useFrame(({ camera }) => { if (group.current) group.current.visible = camera.position.y < H; });
  const cove = glowMat("#ffe2c0", 0.72);
  return (
    <group ref={group}>
      <mesh position={[0, H, 0]} geometry={geo.flatPlane(OFFICE.width, OFFICE.depth, true)} material={CEILING_MAT} />
      <instancedMesh ref={baffles} args={[geo.box(OFFICE.width - 0.8, 0.1, 0.05), woodMat(), baffleZ.length]} frustumCulled={false} />
      <instancedMesh ref={strips} args={[geo.flatPlane(CEILING_STRIP_LEN, 0.1, true), glowMat("#fff0dc", 1.3), slots.length]} frustumCulled={false} />
      <instancedMesh ref={halos} args={[geo.flatPlane(5.4, 1.5, true), haloMat, slots.length]} frustumCulled={false} renderOrder={3} />
      {/* Perimeter light cove just under the ceiling. */}
      <mesh position={[0, H - 0.1, -HALF_D + 0.35]} geometry={geo.box(OFFICE.width - 0.7, 0.05, 0.1)} material={cove} />
      <mesh position={[0, H - 0.1, HALF_D - 0.35]} geometry={geo.box(OFFICE.width - 0.7, 0.05, 0.1)} material={cove} />
      <mesh position={[-HALF_W + 0.35, H - 0.1, 0]} geometry={geo.box(0.1, 0.05, OFFICE.depth - 0.7)} material={cove} />
      <mesh position={[HALF_W - 0.35, H - 0.1, 0]} geometry={geo.box(0.1, 0.05, OFFICE.depth - 0.7)} material={cove} />
    </group>
  );
}

export function OfficeBuilding({ reflections }: { reflections: boolean }) {
  return (
    <group>
      <FloorPlate reflections={reflections} />
      <ZoneDressing />
      <PodMarkers />
      <GlassWalls />
      <Columns />
      <Ceiling />
      <MeetingRoom />
      <BrandWall />
      <Reception />
      <Plants />
      <Lounge />
    </group>
  );
}
