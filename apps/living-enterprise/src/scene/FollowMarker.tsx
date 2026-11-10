/**
 * Who the camera is on, and who the visitor points at, as light on the floor (owner 2026-11-08, softPool.ts): the
 * beat's subject while the camera follows the workflow (followFocus.ts) stands in a soft pool of light, and the
 * hovered or selected person in a dimmer one. No ring, no edge, no pulse. A pool follows its owner wherever they
 * are (markerRules.markerFeet: the live position), and is not drawn for anyone whose floor is not drawn in full
 * (liveAnchor.floorHidden), so a still frame shows who the camera is on and nothing over another floor.
 *
 * One instanced draw per floor drawn in full, tagged with its floor (building/floorIntegrity.ts), and none while no
 * pool is lit. For the browser lanes: `follow-pool` (not drawn) stands where the followed person's pool is, visible
 * while it is lit, and each floor's mesh lists its pools' owners in instance order (`userData.ids`).
 */
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { FLOORS, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { useFloorView } from "./building/floorView";
import { followFocus } from "./followFocus";
import { floorHidden, personFloor } from "./liveAnchor";
import { markerFeet } from "./markerRules";
import { findPerson } from "./people";
import { MAX_POOLS, POOL_Y_M, poolGeometry, poolGoals, poolLevel, poolMaterial, stepPools, type PoolEntry } from "./softPool";

const _m = new THREE.Matrix4();
const _flat = new THREE.Matrix4().makeRotationX(-Math.PI / 2);

export function FollowMarker() {
  const view = useFloorView();
  const meshes = useRef<Partial<Record<FloorIndex, THREE.InstancedMesh | null>>>({});
  const anchor = useRef<THREE.Object3D>(null);
  const entries = useMemo<PoolEntry[]>(() => [], []);
  const geometries = useMemo(() => Object.fromEntries(FLOORS.map((f) => [f, poolGeometry(MAX_POOLS)])) as Record<FloorIndex, THREE.BufferGeometry>, []);
  useEffect(() => () => { for (const g of Object.values(geometries)) g.dispose(); }, [geometries]);

  useFrame((_, dt) => {
    const s = useStore.getState();
    stepPools(entries, poolGoals(s, followFocus.id), dt);
    const count: Record<FloorIndex, number> = { 0: 0, 1: 0, 2: 0 };
    const ids: Record<FloorIndex, string[]> = { 0: [], 1: [], 2: [] };
    let followAt: [number, number, number] | null = null;
    for (const e of entries) {
      const who = findPerson(s, e.id);
      if (!who || floorHidden(who)) continue;
      const { floor, floorY } = personFloor(who);
      const mesh = meshes.current[floor];
      const level = poolLevel(e);
      if (!mesh || level <= 0) continue;
      const [x, z] = markerFeet(s, who);
      const i = count[floor]++;
      mesh.setMatrixAt(i, _m.makeTranslation(x, floorY + POOL_Y_M, z).multiply(_flat));
      (mesh.geometry.getAttribute("iLight") as THREE.InstancedBufferAttribute).setX(i, level);
      ids[floor].push(e.id);
      if (e.role === "follow") followAt = [x, floorY + POOL_Y_M, z];
    }
    for (const f of FLOORS) {
      const mesh = meshes.current[f];
      if (!mesh) continue;
      mesh.count = count[f];
      mesh.visible = count[f] > 0;
      mesh.userData.ids = ids[f];
      if (count[f] === 0) continue;
      mesh.instanceMatrix.needsUpdate = true;
      mesh.geometry.getAttribute("iLight").needsUpdate = true;
    }
    const a = anchor.current;
    if (a) {
      a.visible = followAt !== null;
      if (followAt) a.position.set(...followAt);
    }
  });

  return (
    <group name="soft-pools">
      <object3D ref={anchor} name="follow-pool" visible={false} />
      {FLOORS.map((f) => (view.show[f] === "full" ? (
        <instancedMesh
          key={f}
          ref={(m) => { meshes.current[f] = m; }}
          name={`soft-pool-floor-${f}`}
          userData={{ floor: f, ids: [] }}
          args={[geometries[f], poolMaterial(), MAX_POOLS]}
          count={0}
          visible={false}
          frustumCulled={false}
          renderOrder={3}
        />
      ) : null))}
    </group>
  );
}
