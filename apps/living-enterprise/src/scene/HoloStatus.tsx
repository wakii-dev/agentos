/**
 * A state-coloured light strip on the back of every monitor: a small real-world cue that reads
 * from across the floor. One draw call per floor drawn in full, on that floor's desks only, the group
 * tagged with its floor (Stage 6B r2, owner: "tầng nào ra tầng đó"). (Activity itself is shown by
 * people: see encounters.ts.) Beside an AI worker's monitor, its second screen of light while it works
 * (HoloPanels, one draw call per floor): the AI's own cue, which nobody else has.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";
import { useFrame } from "@react-three/fiber";
import type { Worker, WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { LED_STATE_HEX, STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { useFloorView, type FloorView } from "./building/floorView";
import { floorHidden, personFloor } from "./liveAnchor";
import { geo } from "./sceneMaterials";
import { isHuman, usePeople, type Person } from "./people";
import { easeLight, lightShare } from "./life/calmLight";

const isActive = (st: WorkerState) => st !== "IDLE" && st !== "OFFLINE";
const NONE = new THREE.Matrix4().makeScale(0, 0, 0);
/**
 * One material each for every floor's strips and panels, shared (P2): they were made per floor mount and never freed,
 * so each floor coming into view left another pair on the GPU. Their colour is per instance, so nothing differs.
 */
const STRIP_MAT = new THREE.MeshBasicMaterial({ toneMapped: false });
const PANEL_MAT = new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide });

/** Light strip on the back of each monitor of one floor, coloured by state: one instanced draw call. */
function MonitorStrips({ floor, workers, view }: { floor: FloorIndex; workers: Person[]; view: FloorView }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  /** Per strip: the colour drawn (eased) and whether it has reached its state's. */
  const shown = useRef<{ color: THREE.Color; settled: WorkerState | null }[]>([]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const local = new THREE.Matrix4().makeTranslation(0, WORKSTATION.screen.y - WORKSTATION.screen.h * 0.32, WORKSTATION.screen.z + 0.04);
    // A desk cut away with the section has no monitor drawn: its strip shrinks to nothing where it stands.
    workers.forEach((w, i) => m.setMatrixAt(i, new THREE.Matrix4().multiplyMatrices(workstationMatrix(w), floorHidden(w, view) ? NONE : local)));
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
    shown.current = workers.map(() => ({ color: new THREE.Color(0, 0, 0), settled: null }));
  }, [workers, view]);
  const c = useMemo(() => new THREE.Color(), []);
  useFrame((_, dt) => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    const k = lightShare(dt, s.reducedMotion);
    let dirty = false;
    workers.forEach((w, i) => {
      const st = selectWorkerState(s, w.id);
      const strip = shown.current[i];
      if (!strip || strip.settled === st) return;
      c.set(STATE_HEX[st]).multiplyScalar(isActive(st) ? 2.2 : st === "OFFLINE" ? 0.25 : 0.8);
      strip.color.lerp(c, k);
      // Settled once within a hair of the state's colour: no more writes until the state changes.
      if (Math.abs(strip.color.r - c.r) + Math.abs(strip.color.g - c.g) + Math.abs(strip.color.b - c.b) < 3e-3) { strip.color.copy(c); strip.settled = st; }
      m.setColorAt(i, strip.color);
      dirty = true;
    });
    if (dirty && m.instanceColor) m.instanceColor.needsUpdate = true;
  });
  return (
    <group name={`monitor-strips-floor-${floor}`} userData={{ floor }}>
      <instancedMesh ref={ref} name="monitor-strips" args={[geo.box(0.42, 0.014, 0.004), STRIP_MAT, workers.length]} frustumCulled={false} />
    </group>
  );
}

/** Only the floors the building draws in full have monitors on show (building/floorView.ts). */
export function HoloStatus() {
  const people = usePeople();
  const view = useFloorView();
  const byFloor = useMemo(() => FLOORS.map((f) => people.filter((w) => personFloor(w).floor === f)), [people]);
  return (
    <>
      {FLOORS.map((f) => (view.show[f] === "full" && byFloor[f].length > 0 ? <MonitorStrips key={f} floor={f} workers={byFloor[f]} view={view} /> : null))}
      {FLOORS.map((f) => {
        const ai = byFloor[f].filter((w): w is Worker => !isHuman(w) && w.kind === "ai");
        return view.show[f] === "full" && ai.length > 0 ? <HoloPanels key={`h${f}`} floor={f} workers={ai} view={view} /> : null;
      })}
    </>
  );
}

/**
 * An AI worker's second screen (KINDS): a small floating panel of light in the processing LED's blue beside its
 * monitor, up while it works and gone when it does not. Nobody else has one, so a working AI reads from
 * across the floor. One additive draw call per floor; the panel's light fades in and out where it stands.
 * Both ease with the calm-light rule (life/calmLight.ts, crisp slice): a change of state is a fade of about a second.
 * The panel no longer bobs: its frame and lines are about a device pixel thin from the overview, and an 8 mm float
 * moved them across pixel rows, which read as a shimmer about twice a second (crisp e2e/flicker.spec.ts).
 */
const PANEL = { x: 0.5, y: 1.16, z: 0.86, yaw: 0.7, w: 0.3, h: 0.2 } as const;
/** final-look: 1.6 → 1.0, the panel's blue haloed with the screen's beside it (rings review: "the loudest element" of the follow view). */
const PANEL_GAIN = 1.0;

let panelGeo: THREE.BufferGeometry | null = null;
function holoPanelGeometry(): THREE.BufferGeometry {
  if (panelGeo) return panelGeo;
  const { w, h } = PANEL;
  const part = (pw: number, ph: number, x: number, y: number, level: number) => {
    const g = new THREE.PlaneGeometry(pw, ph).translate(x, y, 0);
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(g.getAttribute("position").count * 3).fill(level), 3));
    return g;
  };
  const t = 0.008;
  const merged = mergeGeometries([
    part(w, h, 0, 0, 0.1),
    part(w, t, 0, h / 2, 1), part(w, t, 0, -h / 2, 1), part(t, h, -w / 2, 0, 1), part(t, h, w / 2, 0, 1),
    part(w * 0.7, 0.012, -w * 0.1, h * 0.25, 0.75), part(w * 0.5, 0.012, -w * 0.2, h * 0.05, 0.55), part(w * 0.62, 0.012, -w * 0.14, -h * 0.15, 0.55),
    part(w * 0.16, h * 0.34, w * 0.32, -h * 0.02, 0.35),
  ]);
  if (!merged) throw new Error("HoloStatus: the panel parts could not be joined");
  panelGeo = merged;
  return merged;
}

const _m = new THREE.Matrix4();
const _p = new THREE.Matrix4();
const _q = new THREE.Quaternion();
const _v = new THREE.Vector3();
const _s = new THREE.Vector3();
const _Y = new THREE.Vector3(0, 1, 0);

function HoloPanels({ floor, workers, view }: { floor: FloorIndex; workers: Worker[]; view: FloorView }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const bases = useMemo(() => workers.map((w) => (floorHidden(w, view) ? null : workstationMatrix(w))), [workers, view]);
  /** Where an instance with nothing to show collapses: at its own desk, so it never leaves its floor (floorIntegrity). */
  const parked = useMemo(() => workers.map((w) => workstationMatrix(w).multiply(NONE)), [workers]);
  const up = useMemo(() => new Float32Array(workers.length), [workers]);
  const full = useMemo(() => new THREE.Color(LED_STATE_HEX.WORKING.hex).multiplyScalar(PANEL_GAIN), []);
  const c = useMemo(() => new THREE.Color(), []);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    workers.forEach((_, i) => m.setColorAt(i, c.setScalar(0)));
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  }, [workers, c]);
  useFrame((_, dt) => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    let any = false;
    for (let i = 0; i < workers.length; i++) {
      const base = bases[i];
      const st = selectWorkerState(s, workers[i].id);
      up[i] = easeLight(up[i], base && (st === "WORKING" || st === "COLLABORATING") ? 1 : 0, dt, s.reducedMotion);
      const u = up[i] < 0.01 ? 0 : up[i];
      if (!base || u === 0) { m.setMatrixAt(i, parked[i]); continue; }
      any = true;
      // Full size and still; only its light fades (additive: black adds nothing). Growing it from a point swept its
      // one-pixel frame across pixel rows for a second, which read as a burst of blinking (crisp e2e/flicker.spec.ts).
      _q.setFromAxisAngle(_Y, PANEL.yaw);
      _p.compose(_v.set(PANEL.x, PANEL.y, PANEL.z), _q, _s.set(1, 1, 1));
      m.setMatrixAt(i, _m.multiplyMatrices(base, _p));
      m.setColorAt(i, c.copy(full).multiplyScalar(u));
    }
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    m.visible = any;
  });
  return (
    <group name={`ai-holo-panels-floor-${floor}`} userData={{ floor }}>
      <instancedMesh ref={ref} name="ai-holo-panel" args={[holoPanelGeometry(), PANEL_MAT, workers.length]} frustumCulled={false} renderOrder={4} visible={false} />
    </group>
  );
}
