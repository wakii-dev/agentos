/**
 * A state-coloured light strip on the back of every monitor: a small real-world cue that reads
 * from across the floor. One draw call. (Activity itself is shown by people: see encounters.ts.)
 */
import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import type { WorkerState } from "@/domain/types";
import { selectWorkerState, useStore } from "@/engine/store";
import { STATE_HEX } from "@/ui/labels";
import { WORKSTATION, workstationMatrix } from "./anchors";
import { geo } from "./sceneMaterials";
import { usePeople, type Person } from "./people";

const isActive = (st: WorkerState) => st !== "IDLE" && st !== "OFFLINE";

/** Light strip on the back of each monitor, coloured by state: one instanced draw call. */
function MonitorStrips({ workers }: { workers: Person[] }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const material = useMemo(() => new THREE.MeshBasicMaterial({ toneMapped: false }), []);
  const shown = useRef<(WorkerState | null)[]>([]);
  useLayoutEffect(() => {
    const m = ref.current;
    if (!m) return;
    const local = new THREE.Matrix4().makeTranslation(0, WORKSTATION.screen.y - WORKSTATION.screen.h * 0.32, WORKSTATION.screen.z + 0.04);
    workers.forEach((w, i) => m.setMatrixAt(i, new THREE.Matrix4().multiplyMatrices(workstationMatrix(w), local)));
    m.instanceMatrix.needsUpdate = true;
    m.computeBoundingSphere();
    shown.current = workers.map(() => null);
  }, [workers]);
  const c = useMemo(() => new THREE.Color(), []);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    let dirty = false;
    workers.forEach((w, i) => {
      const st = selectWorkerState(s, w.id);
      if (shown.current[i] === st) return;
      shown.current[i] = st;
      m.setColorAt(i, c.set(STATE_HEX[st]).multiplyScalar(isActive(st) ? 2.2 : st === "OFFLINE" ? 0.25 : 0.8));
      dirty = true;
    });
    if (dirty && m.instanceColor) m.instanceColor.needsUpdate = true;
  });
  return <instancedMesh ref={ref} args={[geo.box(0.42, 0.014, 0.004), material, workers.length]} frustumCulled={false} />;
}

export function HoloStatus() {
  const workers = usePeople();
  return <MonitorStrips workers={workers} />;
}
