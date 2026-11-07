/**
 * Workstations: static furniture (desk, chair, monitor, keyboard) is INSTANCED across all workers
 * (10 draw calls for the whole floor); per-worker dynamic parts (emissive screen with scrolling
 * lines, state floor ring) sit in the worker's own group together with the avatar.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Vec3, WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { KIND_HEX, STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { markerFeet, occupantAway } from "./markerRules";
import { callTexture, geo, glowMat, makeKeyboardTexture, makeRadialTexture, makeScreenTexture, standardMat, woodMat } from "./sceneMaterials";
import { poseNow } from "./encounters";
import { BlobShadows } from "./BlobShadows";
import { PersonFigure } from "./PersonFigure";
import { displayName, findPerson, isHuman, teamOf, usePeople, type Person } from "./people";
import { useIsHovered, useIsSelected, useWorkerState } from "./useSceneState";

const { desk, screen, keyboard } = WORKSTATION;

/** Shared procedural textures (created on first use — needs a DOM canvas). */
const textures: { screen?: Record<"ai" | "automation", THREE.CanvasTexture>; radial?: THREE.CanvasTexture } = {};
function screenTexture(kind: "ai" | "automation"): THREE.CanvasTexture {
  textures.screen ??= { ai: makeScreenTexture("ai"), automation: makeScreenTexture("automation") };
  return textures.screen[kind];
}
function radialTexture(): THREE.CanvasTexture {
  textures.radial ??= makeRadialTexture();
  return textures.radial;
}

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
  return <instancedMesh ref={ref} castShadow={part.shadow} receiveShadow={part.shadow} args={[part.geometry, part.material, count]} />;
}

/** Screen tint per state: colour × intensity (multiplies the desktop texture); `lines` = scrolling activity strips. */
const SCREEN: Record<WorkerState, { color: string; intensity: number; lines: boolean }> = {
  IDLE: { color: "#8fb0e8", intensity: 1.15, lines: false },
  WORKING: { color: STATE_HEX.WORKING, intensity: 2.1, lines: true },
  COLLABORATING: { color: STATE_HEX.COLLABORATING, intensity: 1.9, lines: true },
  WAITING_APPROVAL: { color: STATE_HEX.WAITING_APPROVAL, intensity: 1.7, lines: false },
  COMPLETED: { color: STATE_HEX.COMPLETED, intensity: 1.6, lines: false },
  FAILED: { color: STATE_HEX.FAILED, intensity: 1.6, lines: false },
  OFFLINE: { color: "#1a2240", intensity: 0.6, lines: false },
};

/** Light pool on the floor around an active workstation (0 = none). Visible from the overview. */
const POOL: Record<WorkerState, number> = {
  IDLE: 0, WORKING: 0.26, COLLABORATING: 0.26, WAITING_APPROVAL: 0.26, COMPLETED: 0.2, FAILED: 0.42, OFFLINE: 0,
};
/** A digital worker's desk is lit in their kind's colour even at rest: from across the floor the glow says "digital" before any figure can. */
const DIGITAL_DESK_POOL = 0.16;

function LightPool({ worker }: { worker: Person }) {
  const mat = useMemo(() => new THREE.MeshBasicMaterial({ map: radialTexture(), transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false, opacity: 0 }), []);
  const ref = useRef<THREE.Mesh>(null);
  const target = useRef(new THREE.Color());
  const digital = !isHuman(worker);
  useFrame((_, dt) => {
    const s = useStore.getState();
    const st = selectWorkerState(s, worker.id);
    const resting = digital && POOL[st] === 0 && st !== "OFFLINE";
    const goal = occupantAway(s, worker) ? 0 : resting ? DIGITAL_DESK_POOL : POOL[st];
    target.current.set(resting ? KIND_HEX[worker.kind] : STATE_HEX[st]);
    const k = s.reducedMotion ? 1 : 1 - Math.exp(-dt * 3);
    mat.opacity += (goal - mat.opacity) * k;
    mat.color.lerp(target.current, k);
    if (ref.current) ref.current.visible = mat.opacity > 0.01;
  });
  return <mesh ref={ref} visible={false} position={[0, 0.016, 0.45]} rotation={[-Math.PI / 2, 0, 0]} geometry={geo.plane(3.6, 3.6)} material={mat} renderOrder={1} />;
}
const LINES = 6;
const LINE_MAT = glowMat("#dbe7ff", 2.2, 0.75, true);

function Screen({ worker }: { worker: Person }) {
  const state = useWorkerState(worker.id);
  const mat = useRef<THREE.MeshBasicMaterial>(null);
  const lines = useRef<THREE.InstancedMesh>(null);
  // A digital worker's idle screen glows in their kind's colour; a person's stays desktop blue.
  const tint = useMemo(() => (state === "IDLE" && !isHuman(worker) ? { ...SCREEN.IDLE, color: KIND_HEX[worker.kind], intensity: 1.35 } : SCREEN[state]), [state, worker]);
  const map = useMemo(() => screenTexture(isHuman(worker) ? "ai" : worker.kind), [worker]);
  const widths = useMemo(() => Array.from({ length: LINES }, (_, i) => 0.35 + ((i * 37) % 11) / 20), []);
  const onCallWith = useRef<string | null>(null);
  useLayoutEffect(() => { if (!onCallWith.current) mat.current?.color.set(tint.color).multiplyScalar(tint.intensity); }, [tint]);
  useFrame(({ clock }) => {
    const s = useStore.getState();
    const m = lines.current;
    // On a call the screen shows the colleague: a pure function of (mission, tMs), like the pose.
    const partner = poseNow(s, worker.id)?.callPartner ?? null;
    if (partner !== onCallWith.current && mat.current) {
      onCallWith.current = partner;
      const who = findPerson(s, partner);
      mat.current.map = who ? callTexture(who.id, displayName(who), who.look) : map;
      if (who) mat.current.color.setScalar(1.25);
      else mat.current.color.set(tint.color).multiplyScalar(tint.intensity);
    }
    if (m) m.visible = tint.lines && !partner;
    if (s.reducedMotion || !m) return;
    const st = selectWorkerState(s, worker.id);
    if (st === "FAILED" && mat.current && !partner) {
      const f = 1.1 + (Math.sin(clock.elapsedTime * 23) > 0.6 ? 0.6 : 0);
      mat.current.color.set(SCREEN.FAILED.color).multiplyScalar(f);
    }
    if (!m.visible) return;
    const mx = new THREE.Matrix4();
    for (let i = 0; i < LINES; i++) {
      const u = (clock.elapsedTime * 0.22 + i / LINES) % 1;
      mx.makeScale(widths[i], 1, 1);
      mx.setPosition(-screen.w * 0.42 + (widths[i] * 0.42) / 2, screen.h * 0.42 - u * screen.h * 0.84, 0);
      m.setMatrixAt(i, mx);
    }
    m.instanceMatrix.needsUpdate = true;
  });
  return (
    <mesh position={[0, screen.y, screen.z]} rotation={[0, Math.PI, 0]} geometry={geo.plane(screen.w, screen.h)}>
      <meshBasicMaterial ref={mat} map={map} toneMapped={false} />
      <instancedMesh ref={lines} visible={tint.lines} args={[geo.plane(0.42, 0.014), LINE_MAT, LINES]} position={[0, 0, 0.004]} frustumCulled={false} />
    </mesh>
  );
}

/** States worth a ring at the chair on their own; the rest of the time the state lives on the pool, the strip and the tag. */
const RING_STATES: ReadonlySet<WorkerState> = new Set<WorkerState>(["WAITING_APPROVAL", "FAILED"]);

function FloorRing({ worker }: { worker: Person }) {
  const state = useWorkerState(worker.id);
  const selected = useIsSelected(worker.id);
  const hovered = useIsHovered(worker.id);
  // A digital worker's chair already carries the kind halo (KindBadges): a second ring on top of it
  // read as a target. Theirs shows only when asked for or when the state needs attention.
  const shown = isHuman(worker) || selected || hovered || RING_STATES.has(state);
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
function TeamRings() {
  const workers = usePeople();
  const selectedId = useStore((s) => s.selectedWorkerId);
  const ref = useRef<THREE.InstancedMesh>(null);
  const team = useMemo(() => teamOf(workers.find((w) => w.id === selectedId), workers).slice(0, MAX_TEAM), [workers, selectedId]);
  const mx = useMemo(() => new THREE.Matrix4(), []);
  const flat = useMemo(() => new THREE.Matrix4().makeRotationX(-Math.PI / 2), []);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    team.forEach((w, i) => {
      const [fx, fz] = markerFeet(s, w);
      m.setMatrixAt(i, mx.makeTranslation(fx, 0.022, fz).multiply(flat));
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
export function Workstations({ simpleFigures, lite }: { simpleFigures: boolean; lite: boolean }) {
  const workers = usePeople();
  return (
    <group>
      {PARTS.map((p) => <InstancedPart key={p.key} part={p} workers={workers} />)}
      <TeamRings />
      {lite && <BlobShadows />}
      {workers.map((w) => (
        <group key={w.id} position={w.workstation.position} rotation={[0, w.workstation.rotationY, 0]}>
          <Screen worker={w} />
          <LightPool worker={w} />
          <FloorRing worker={w} />
          <PersonFigure person={w} simple={simpleFigures || lite} shadows={!lite} />
        </group>
      ))}
    </group>
  );
}
