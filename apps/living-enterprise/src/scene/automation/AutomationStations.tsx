/**
 * Every automation worker drawn as a station at its desk (stationGeometry.ts), never as a person:
 * two instanced draw calls per floor drawn in full (the body and the arm), one material for the kind.
 * Each group carries its floor (`userData.floor`, building/floorIntegrity.ts) and the ids in instance order.
 *
 * Behaviour (station.ts): running, the arm loops pick-up, scan, stamp, sort on the mission clock (it
 * pauses and scrubs with the mission), the ring glows in the kind's colour and the arc fills with the
 * run; waiting for approval or failed, the ring turns that state's colour and the arm stops; idle, the
 * arm parks and the ring dims; offline, everything goes dark. Reduced motion holds the arm still.
 * A desk cut away with the section draws no station.
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { Worker, WorkerState } from "@/domain/types";
import { DEFAULT_SPEED, selectMission, selectWorkerState, useStore } from "@/engine/store";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { KIND_HEX, STATE_HEX } from "@/ui/labels";
import { workstationMatrix } from "../anchors";
import { useFloorView, type FloorView } from "../building/floorView";
import { floorHidden, personFloor } from "../liveAnchor";
import { isHuman, usePeople } from "../people";
import { ARM_PARKED, ARM_UP, CYCLE_S, runProgress, stationCycle, stepSpans, type Spans } from "./station";
import { ARM_PIVOT, stationArmGeometry, stationBodyGeometry, stationMaterial, withInstanceLights } from "./stationGeometry";

const NONE = new THREE.Matrix4().makeScale(0, 0, 0);
const EMPTY: Spans = new Map();
const running = (st: WorkerState) => st === "WORKING" || st === "COLLABORATING";
/** The ring's colour by state: the kind's own light while it runs or rests, the state's when it needs someone. */
function ringColor(st: WorkerState, out: THREE.Color): THREE.Color {
  if (st === "WAITING_APPROVAL" || st === "FAILED") return out.set(STATE_HEX[st]).multiplyScalar(2.4);
  if (st === "OFFLINE") return out.set(STATE_HEX.OFFLINE).multiplyScalar(0.25);
  return out.set(KIND_HEX.automation).multiplyScalar(running(st) ? 2.4 : 0.7);
}

const _m = new THREE.Matrix4();
const _r = new THREE.Matrix4();
const _q = new THREE.Quaternion();
const _e = new THREE.Euler(0, 0, 0, "YXZ");
const _c = new THREE.Color();
const _pivot = new THREE.Vector3(...ARM_PIVOT);
const _one = new THREE.Vector3(1, 1, 1);

function FloorStations({ floor, stations, view }: { floor: FloorIndex; stations: Worker[]; view: FloorView }) {
  const bodyRef = useRef<THREE.InstancedMesh>(null);
  const armRef = useRef<THREE.InstancedMesh>(null);
  const bodyGeo = useMemo(() => withInstanceLights(stationBodyGeometry(), stations.length), [stations.length]);
  const armGeo = useMemo(() => withInstanceLights(stationArmGeometry(), stations.length), [stations.length]);
  useLayoutEffect(() => () => { bodyGeo.dispose(); armGeo.dispose(); }, [bodyGeo, armGeo]);
  const bases = useMemo(() => stations.map((w) => (floorHidden(w, view) ? null : workstationMatrix(w))), [stations, view]);
  /** A station cut away with the section collapses where it stands, so it never leaves its floor (floorIntegrity). */
  const parked = useMemo(() => stations.map((w) => workstationMatrix(w).multiply(NONE)), [stations]);
  /** How far each arm has come out of its parked pose (eased, so a state change does not snap it). */
  const blend = useMemo(() => new Float32Array(stations.length), [stations]);
  const ids = useMemo(() => stations.map((w) => w.id), [stations]);

  useLayoutEffect(() => {
    const m = bodyRef.current;
    if (!m) return;
    bases.forEach((b, i) => m.setMatrixAt(i, b ?? parked[i]));
    m.instanceMatrix.needsUpdate = true;
  }, [bases, parked]);

  useFrame(({ clock }, dt) => {
    const s = useStore.getState();
    const body = bodyRef.current;
    const arm = armRef.current;
    if (!body || !arm) return;
    const demo = s.mode === "demo";
    const spans = demo ? stepSpans(selectMission(s)) : EMPTY;
    // The mission clock in real seconds at the default speed: the loop pauses and scrubs with the mission.
    const seconds = demo ? s.tMs / (1000 * DEFAULT_SPEED) : clock.elapsedTime;
    const status = body.geometry.getAttribute("iStatus") as THREE.InstancedBufferAttribute;
    const run = body.geometry.getAttribute("iRun") as THREE.InstancedBufferAttribute;
    const press = arm.geometry.getAttribute("iRun") as THREE.InstancedBufferAttribute;
    const k = 1 - Math.exp(-Math.min(dt, 0.1) * 6);
    for (let i = 0; i < stations.length; i++) {
      const base = bases[i];
      if (!base) { arm.setMatrixAt(i, parked[i]); continue; }
      const st = selectWorkerState(s, stations[i].id);
      const on = running(st);
      ringColor(st, _c);
      status.setXYZ(i, _c.r, _c.g, _c.b);
      const p = st === "OFFLINE" ? null : runProgress(spans, stations[i].id, s.tMs, on);
      run.setXY(i, p ?? -1, 0);
      blend[i] += ((on ? 1 : 0) - blend[i]) * (s.reducedMotion ? 1 : k);
      const cyc = s.reducedMotion ? { pitch: ARM_UP, yaw: 0, press: 0 } : stationCycle(seconds / CYCLE_S + i * 0.37);
      const u = blend[i];
      const pitch = ARM_PARKED.pitch + (cyc.pitch - ARM_PARKED.pitch) * u;
      const yaw = cyc.yaw * u;
      press.setXY(i, 0, cyc.press * u);
      _q.setFromEuler(_e.set(pitch, yaw, 0));
      _r.compose(_pivot, _q, _one);
      arm.setMatrixAt(i, _m.multiplyMatrices(base, _r));
    }
    status.needsUpdate = true;
    run.needsUpdate = true;
    press.needsUpdate = true;
    arm.instanceMatrix.needsUpdate = true;
  });

  const material = stationMaterial();
  return (
    <group name={`automation-stations-floor-${floor}`} userData={{ floor, ids }}>
      <instancedMesh ref={bodyRef} name="automation-station" args={[bodyGeo, material, Math.max(1, stations.length)]} count={stations.length} receiveShadow frustumCulled={false} />
      <instancedMesh ref={armRef} name="automation-station-arm" args={[armGeo, material, Math.max(1, stations.length)]} count={stations.length} frustumCulled={false} />
    </group>
  );
}

/** Only the floors the building draws in full have stations on show, like the people at the other desks (Workstation.tsx). */
export function AutomationStations() {
  const people = usePeople();
  const view = useFloorView();
  const byFloor = useMemo(() => {
    const auto = people.filter((p): p is Worker => !isHuman(p) && p.kind === "automation");
    return FLOORS.map((f) => auto.filter((w) => personFloor(w).floor === f));
  }, [people]);
  return (
    <group name="automation-stations">
      {FLOORS.map((f) => (view.show[f] === "full" && byFloor[f].length > 0 ? <FloorStations key={f} floor={f} stations={byFloor[f]} view={view} /> : null))}
    </group>
  );
}
