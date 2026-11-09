/**
 * Workstations: static furniture (desk, chair, monitor, keyboard) is INSTANCED across all workers
 * (14 draw calls for the whole floor), and so are the lit parts, screens and light pools
 * (WorkstationScreens: four per floor). Nothing rings a desk or a person on the floor (owner 2026-11-08: thin
 * rings flashed and broke up): status is on the uniform's LEDs, the person in focus stands in a soft pool
 * (FollowMarker.tsx, softPool.ts).
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { Vec3 } from "@/domain/types";
import { FRONT_DESK_ID } from "@/demo/lobby";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { geo, makeKeyboardTexture, standardMat, woodMat } from "./sceneMaterials";
import { BlobShadows } from "./BlobShadows";
import { WorkstationScreens } from "./WorkstationScreens";
import { keepsZ, useFloorView } from "./building/floorView";
import { floorOfSeat } from "./floorplan";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { useFigureGate } from "./figureGate";
import { PersonFigure, type FigureDrive } from "./PersonFigure";
import { usePeople, type Person } from "./people";
import { NamedPeople } from "./NamedPeople";

const { desk, screen, keyboard } = WORKSTATION;

/**
 * The monitor's stand, seat-local: from the top of its foot on the desk up into the back of the monitor, 4 cm over its
 * frame's lower edge. Derived from the screen's height, so a lower or higher monitor (anchors WORKSTATION.screen.y) keeps
 * its stand on the desk instead of pushing it through the top.
 */
export function monitorStand(): { h: number; y: number } {
  const base = desk.topY + desk.thickness / 2 + 0.02;
  const top = screen.y - (screen.h + 0.05) / 2 + 0.04;
  return { h: top - base, y: (top + base) / 2 };
}
const stand = monitorStand();

let keys: THREE.MeshStandardMaterial | null = null;
function keyboardMat(): THREE.MeshStandardMaterial {
  keys ??= new THREE.MeshStandardMaterial({ map: makeKeyboardTexture(), roughness: 0.55, metalness: 0.05 });
  return keys;
}

interface Part { key: string; geometry: THREE.BufferGeometry; material: THREE.Material; offsets: Vec3[]; shadow?: boolean }

const PARTS: Part[] = [
  { key: "deskTop", geometry: geo.box(desk.w, desk.thickness, desk.d), get material() { return woodMat(); }, offsets: [[0, desk.topY, desk.z]], shadow: true },
  { key: "deskLegs", geometry: geo.box(0.05, 0.7, desk.d - 0.08), material: standardMat("#4a443d", 0.6, 0.2), offsets: [[-desk.w / 2 + 0.03, 0.355, desk.z], [desk.w / 2 - 0.03, 0.355, desk.z]], shadow: true },
  { key: "seat", geometry: geo.rounded(0.5, 0.09, 0.5, 0.035), material: standardMat("#6e6a62", 0.92, 0.02), offsets: [[0, 0.4, 0.1]], shadow: true },
  { key: "back", geometry: geo.rounded(0.46, 0.6, 0.07, 0.03), material: standardMat("#6e6a62", 0.92, 0.02), offsets: [[0, 0.74, -0.09]], shadow: true },
  { key: "arms", geometry: geo.rounded(0.05, 0.035, 0.28, 0.015), material: standardMat("#23262f", 0.5, 0.4), offsets: [[-0.29, 0.62, 0.1], [0.29, 0.62, 0.1]], shadow: true },
  { key: "armPosts", geometry: geo.box(0.03, 0.2, 0.04), material: standardMat("#23262f", 0.5, 0.4), offsets: [[-0.29, 0.52, 0.05], [0.29, 0.52, 0.05]] },
  { key: "column", geometry: geo.cylinder(0.03, 0.03, 0.36, 10), material: standardMat("#4a4f5c", 0.55, 0.4), offsets: [[0, 0.2, 0.1]] },
  { key: "base", geometry: geo.cylinder(0.3, 0.3, 0.03, 20), material: standardMat("#3a3e49", 0.6, 0.3), offsets: [[0, 0.035, 0.1]] },
  { key: "monitor", geometry: geo.box(screen.w + 0.05, screen.h + 0.05, 0.03), material: standardMat("#6d7484", 0.5, 0.45), offsets: [[0, screen.y, screen.z + 0.02]] },
  { key: "stand", geometry: geo.box(0.06, stand.h, 0.04), material: standardMat("#6d7484", 0.5, 0.45), offsets: [[0, stand.y, screen.z + 0.03]] },
  { key: "foot", geometry: geo.box(0.26, 0.02, 0.16), material: standardMat("#6d7484", 0.5, 0.45), offsets: [[0, desk.topY + 0.035, screen.z + 0.03]] },
  { key: "keyboard", geometry: geo.box(0.42, 0.016, 0.14), get material() { return keyboardMat(); }, offsets: [[0, keyboard.y, keyboard.z]] },
  { key: "mug", geometry: geo.cylinder(0.042, 0.036, 0.095, 14), material: standardMat("#e9e6df", 0.35, 0), offsets: [[0.56, desk.topY + 0.072, desk.z - 0.14]], shadow: true },
  { key: "notebook", geometry: geo.box(0.21, 0.018, 0.29), material: standardMat("#20253c", 0.6, 0), offsets: [[-0.52, desk.topY + 0.034, desk.z - 0.08]], shadow: true },
];

function InstancedPart({ part, workers }: { part: Part; workers: Person[] }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const count = workers.length * part.offsets.length;
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const t = new THREE.Matrix4();
    let i = 0;
    for (const w of workers) {
      const base = workstationMatrix(w);
      for (const o of part.offsets) {
        t.makeTranslation(o[0], o[1], o[2]);
        m.setMatrixAt(i++, new THREE.Matrix4().multiplyMatrices(base, t));
      }
    }
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
  }, [workers, part]);
  return <instancedMesh ref={ref} name={`desk-${part.key}`} castShadow={part.shadow} receiveShadow={part.shadow} args={[part.geometry, part.material, count]} />;
}

/**
 * `lite` (the "low" quality tier, or "auto" once the frame rate has degraded): everyone is drawn with
 * the simple figure, as the software renderer already does, and no body casts a shadow; one blob per
 * person grounds them instead (Stage 6A: ~70 people × 7 shadow-casting parts was the frame).
 */
export function Workstations({ simpleFigures, lite, drive }: { simpleFigures: boolean; lite: boolean; drive?: FigureDrive }) {
  const everyone = usePeople();
  const view = useFloorView();
  // Only the floors in full view seat their people (Stage 6B: the others are a shell, or lifted off).
  const byFloor = useMemo(() => FLOORS.filter((f) => view.show[f] === "full").map((f) => ({
    floor: f,
    workers: everyone.filter((w) => floorOfSeat(w) === f && keepsZ(view, f, w.workstation.position[2])),
  })).filter(({ workers }) => workers.length > 0), [everyone, view]);
  return (
    <group name="workstations">
      {byFloor.map(({ floor, workers }) => <FloorDesks key={floor} floor={floor} workers={workers} simpleFigures={simpleFigures} lite={lite} drive={drive} />)}
      <NamedPeople simpleFigures={simpleFigures} lite={lite} drive={drive} />
    </group>
  );
}

/** One floor's desks and the people at them, tagged with the floor (building/floorIntegrity.ts). World coordinates. */
function FloorDesks({ floor, workers, simpleFigures, lite, drive }: { floor: FloorIndex; workers: Person[]; simpleFigures: boolean; lite: boolean; drive?: FigureDrive }) {
  // The front desk sits at the reception counter, which is her desk (building/pieces/rooms.ts): no second desk, chair or screen.
  const desks = useMemo(() => workers.filter((w) => w.id !== FRONT_DESK_ID), [workers]);
  // The people are built once the intro's first picture is on screen (figureGate.ts); the desks are there from the start.
  const people = useFigureGate();
  return (
    <group name={`desks-${floor}`} userData={{ floor, level: "full" }}>
      {PARTS.map((p) => <InstancedPart key={p.key} part={p} workers={desks} />)}
      {lite && <BlobShadows people={workers} />}
      <WorkstationScreens workers={desks} />
      {people && workers.map((w) => (
        <group key={w.id} position={w.workstation.position} rotation={[0, w.workstation.rotationY, 0]}>
          <PersonFigure person={w} simple={simpleFigures} lite={lite} shadows={!lite} drive={drive} />
        </group>
      ))}
    </group>
  );
}
