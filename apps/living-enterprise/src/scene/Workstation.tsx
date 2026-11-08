/**
 * Workstations: static furniture (desk, chair, monitor, keyboard) is INSTANCED across all workers
 * (14 draw calls for the whole floor), and so are the lit parts, screens and light pools
 * (WorkstationScreens: four per floor); the state floor ring sits in the worker's own group with the avatar.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Vec3, WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { FRONT_DESK_ID } from "@/demo/lobby";
import { CHAIR_PARTS, hasChair } from "./chairs";
import { STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { markerFeet, occupantAway } from "./markerRules";
import { geo, makeKeyboardTexture, standardMat, woodMat } from "./sceneMaterials";
import { BlobShadows } from "./BlobShadows";
import { WorkstationScreens } from "./WorkstationScreens";
import { keepsZ, useFloorView } from "./building/floorView";
import { floorOfSeat } from "./floorplan";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { PersonFigure, type FigureDrive } from "./PersonFigure";
import { teamOf, usePeople, type Person } from "./people";
import { useIsHovered, useIsSelected, useWorkerState } from "./useSceneState";

const { desk, screen, keyboard } = WORKSTATION;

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
  { key: "stand", geometry: geo.box(0.06, 0.22, 0.04), material: standardMat("#6d7484", 0.5, 0.45), offsets: [[0, screen.y - screen.h / 2 - 0.1, screen.z + 0.03]] },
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

/** States worth a ring at the chair on their own; the rest of the time the state lives on the pool, the strip and the tag. */
const RING_STATES: ReadonlySet<WorkerState> = new Set<WorkerState>(["WAITING_APPROVAL", "FAILED"]);

function FloorRing({ worker }: { worker: Person }) {
  const state = useWorkerState(worker.id);
  const selected = useIsSelected(worker.id);
  const hovered = useIsHovered(worker.id);
  // A ring at the chair only when asked for or when the state needs attention, for humans and digital
  // workers alike (Gate 6B blind review: a ring under every desk read as clutter).
  const shown = selected || hovered || RING_STATES.has(state);
  const ring = useMemo(() => new THREE.MeshBasicMaterial({ toneMapped: false, transparent: true, depthWrite: false, side: THREE.DoubleSide }), []);
  const glow = useMemo(() => new THREE.MeshBasicMaterial({ toneMapped: false, transparent: true, depthWrite: false, opacity: 0.45, side: THREE.DoubleSide }), []);
  useLayoutEffect(() => {
    const boost = selected ? 1.9 : hovered ? 1.4 : 1.0;
    ring.color.set(STATE_HEX[state]).multiplyScalar(boost);
    ring.opacity = selected ? 1 : hovered ? 0.85 : 0.5;
    glow.color.set(STATE_HEX[state]).multiplyScalar(1.6);
  }, [state, selected, hovered, ring, glow]);
  const ref = useRef<THREE.Mesh>(null);
  const group = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    const s = useStore.getState();
    if (!ref.current) return;
    // The ring marks the person, and the person has left: nothing to mark at the chair.
    if (group.current) group.current.visible = shown && !occupantAway(s, worker);
    const pulse = !s.reducedMotion && selectWorkerState(s, worker.id) === "WAITING_APPROVAL" ? 1 + Math.sin(clock.elapsedTime * 2.5) * 0.06 : 1;
    ref.current.scale.setScalar((selected ? 1.35 : 1) * pulse);
  });
  return (
    <group ref={group} position={[0, 0.02, 0.1]} rotation={[-Math.PI / 2, 0, 0]} visible={shown}>
      <mesh ref={ref} geometry={geo.ring(0.6, 0.635, 56)} material={ring} />
      {selected && <mesh geometry={geo.ring(0.78, 0.82, 64)} material={glow} />}
    </group>
  );
}

const MAX_TEAM = 32;
const TEAM_RING = new THREE.MeshBasicMaterial({ color: "#ffe6c8", transparent: true, opacity: 0.72, depthWrite: false, toneMapped: false, side: THREE.DoubleSide });

/** Selecting someone lightly marks who goes with them: a person's team, a worker's supervisor. Floor only, under each of them wherever they are. */
function TeamRings({ seated }: { seated: readonly Person[] }) {
  const workers = usePeople();
  const selectedId = useStore((s) => s.selectedWorkerId);
  const ref = useRef<THREE.InstancedMesh>(null);
  // Only the team members seated on this floor: each floor draws its own rings, none over another floor.
  const team = useMemo(() => teamOf(workers.find((w) => w.id === selectedId), workers).filter((w) => seated.includes(w)).slice(0, MAX_TEAM), [workers, selectedId, seated]);
  const mx = useMemo(() => new THREE.Matrix4(), []);
  const flat = useMemo(() => new THREE.Matrix4().makeRotationX(-Math.PI / 2), []);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    team.forEach((w, i) => {
      const [fx, fz] = markerFeet(s, w);
      m.setMatrixAt(i, mx.makeTranslation(fx, (w.workstation.position[1] ?? 0) + 0.022, fz).multiply(flat));
    });
    m.count = team.length;
    m.visible = team.length > 0;
    m.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={ref} visible={false} args={[geo.ring(0.8, 0.86, 64), TEAM_RING, MAX_TEAM]} frustumCulled={false} />;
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
    </group>
  );
}

/** One floor's desks and the people at them, tagged with the floor (building/floorIntegrity.ts). World coordinates. */
function FloorDesks({ floor, workers, simpleFigures, lite, drive }: { floor: FloorIndex; workers: Person[]; simpleFigures: boolean; lite: boolean; drive?: FigureDrive }) {
  // The front desk sits at the reception counter, which is her desk (building/pieces/rooms.ts): no second desk, chair or screen.
  const desks = useMemo(() => workers.filter((w) => w.id !== FRONT_DESK_ID), [workers]);
  // An automation worker stands at its desk as a station: the desk, monitor and keyboard stay, the chair does not (KINDS).
  const seated = useMemo(() => desks.filter(hasChair), [desks]);
  return (
    <group name={`desks-${floor}`} userData={{ floor, level: "full" }}>
      {PARTS.map((p) => <InstancedPart key={p.key} part={p} workers={CHAIR_PARTS.has(p.key) ? seated : desks} />)}
      <TeamRings seated={workers} />
      {lite && <BlobShadows people={workers} />}
      <WorkstationScreens workers={desks} />
      {workers.map((w) => (
        <group key={w.id} position={w.workstation.position} rotation={[0, w.workstation.rotationY, 0]}>
          <FloorRing worker={w} />
          <PersonFigure person={w} simple={simpleFigures} lite={lite} shadows={!lite} drive={drive} />
        </group>
      ))}
    </group>
  );
}
