/**
 * One storey of the tower, lifted to its floor. Its architecture is merged per finish (building/shell.ts):
 * a full floor (the one in view) is the stone top, the shell, the columns that fade for the view, the
 * plants and the ceiling, about a dozen draw calls; a shell floor (below the one in view) is its merged
 * structure and glass, two or three. A cut floor (the tower in section) keeps only what stands behind
 * the section line. Tagged `userData.floor` for the floor-integrity check (building/floorIntegrity.ts).
 */
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { CEILING_CLEAR, FLOOR_COUNT, floorY, type FloorIndex } from "@/engine/levels";
import { CompanyBoard } from "../BrandWall";
import { COMPANY_BOARD_FLOOR } from "../companyBoard";
import { COLUMN_XY, PLANT_SPOTS } from "../floorplan";
import { fadeGeometry, fadeMaterial, useOccluderFade, type Occluder } from "../occluders";
import { Plants } from "../OfficeFurniture";
import { geo } from "../sceneMaterials";
import { walkPose } from "../walk/walkPose";
import { BatchMeshes } from "./BatchMeshes";
import { SHARED_UNIFORMS } from "../sharedUniforms";
import { crownGeometry, crownMaterial } from "./crown";
import type { Lod } from "./variants";
import { HALF_D, SECTION_Z } from "./plan";
import { ceilingCapped, COLUMN_SIZE, storeyGeometry } from "./shell";
import { Slab } from "./Slab";
import { useFloorView } from "./floorView";

const H = CEILING_CLEAR;
/** X-Ray past this amount: the ceiling is off. */
const XRAY_CEILING_OFF = 0.35;
const COLUMN_MAT = fadeMaterial({ color: "#8e867b", roughness: 0.62, metalness: 0.05 });

function Columns({ spots, y0 }: { spots: readonly (readonly [number, number])[]; y0: number }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const occluders = useMemo<Occluder[]>(() => spots.map(([x, z]) => ({ x, z, r: 0.39 })), [spots]);
  const shape = useMemo(() => fadeGeometry(geo.box(COLUMN_SIZE, H, COLUMN_SIZE), spots.length), [spots]);
  useEffect(() => () => shape.dispose(), [shape]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const mat = new THREE.Matrix4();
    spots.forEach(([x, z], i) => { mat.makeTranslation(x, H / 2, z); m.setMatrixAt(i, mat); });
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
    m.computeBoundingBox();
  }, [spots]);
  useOccluderFade(occluders, [{ ref, perItem: 1 }], y0);
  return <instancedMesh ref={ref} name="columns" castShadow receiveShadow args={[shape, COLUMN_MAT, spots.length]} />;
}

export interface StoreyProps {
  floor: FloorIndex;
  lod: Lod;
  cut: boolean;
  /** The view draws this variant (building/variants.ts): every variant stays built, only one per floor shows. */
  visible: boolean;
}

export function Storey({ floor, lod, cut, visible }: StoreyProps) {
  const y0 = floorY(floor);
  const full = lod === "full";
  const parts = useMemo(() => storeyGeometry(floor, cut, lod), [floor, cut, lod]);
  // The atrium opening is capped only when nothing is drawn above it (walk mode, a floor picked): else it is seen up through.
  const view = useFloorView();
  const capped = ceilingCapped(floor, floor < FLOOR_COUNT - 1 && view.show[(floor + 1) as FloorIndex] !== "hidden");
  const crown = useMemo(() => crownGeometry(cut ? SECTION_Z : HALF_D), [cut]);
  useEffect(() => () => crown.dispose(), [crown]);
  const columns = useMemo(() => COLUMN_XY.filter(([, z]) => !cut || z < SECTION_Z), [cut]);
  const plants = useMemo(() => PLANT_SPOTS.filter(([, , z]) => !cut || z < SECTION_Z), [cut]);
  const frontWall = useRef<THREE.Group>(null);
  const ceiling = useRef<THREE.Group>(null);
  useFrame(({ camera }) => {
    if (!visible) return;
    // Where the eye is: the walker's (walk mode writes the camera after the orbit rig in the same frame,
    // so `camera` can still hold the orbit pose here), else the camera's.
    const eye = walkPose.phase !== "idle" ? walkPose.position : camera.position.toArray();
    // The front steps aside for a camera outside the front of the building (the floor presets look in over it).
    if (frontWall.current) frontWall.current.visible = eye[2] < HALF_D;
    // X-Ray lifts the ceiling off with the walls (spec R-24): the departments are seen from above, lit by the lens.
    if (ceiling.current) ceiling.current.visible = eye[1] < y0 + H && SHARED_UNIFORMS.uXray.value < XRAY_CEILING_OFF;
  });
  return (
    <group name={`storey-${floor}`} position={[0, y0, 0]} visible={visible} userData={{ floor, level: lod, variant: `${lod}${cut ? "-cut" : ""}` }}>
      {full && <Slab floor={floor} cut={cut} />}
      <BatchMeshes name={`storey-${floor}-shell`} geometries={parts.main} near={full} shadows={full} />
      <group ref={frontWall}>
        <BatchMeshes name={`storey-${floor}-front`} geometries={parts.front} near={full} shadows={full} />
      </group>
      {/* Fading columns and plants watch the camera every few frames: only on the variant in view (cheap to mount, shared materials). */}
      {full && visible && <Columns spots={columns} y0={y0} />}
      {full && visible && <Plants spots={plants} floorY={y0} />}
      {/* The crown: the top floor's head band beats with the company (building/crown.ts, R-23). */}
      {full && floor === FLOOR_COUNT - 1 && <mesh name="crown" geometry={crown} material={crownMaterial()} />}
      {/* The company's sign on the default floor, on the head of the glass meeting room (companyBoard.ts). */}
      {full && floor === COMPANY_BOARD_FLOOR && <CompanyBoard />}
      {full && (
        <group ref={ceiling} name={`ceiling-${floor}`}>
          {/* Both variants stay built (one draw call per finish either way); the one for the view shows. */}
          <group visible={capped || !parts.ceilingOpen}>
            <BatchMeshes name={`ceiling-${floor}`} geometries={parts.ceiling} shadows={false} />
          </group>
          {parts.ceilingOpen && (
            <group visible={!capped}>
              <BatchMeshes name={`ceiling-${floor}-open`} geometries={parts.ceilingOpen} shadows={false} />
            </group>
          )}
        </group>
      )}
    </group>
  );
}
