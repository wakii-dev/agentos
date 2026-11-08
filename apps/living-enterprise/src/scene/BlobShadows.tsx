/**
 * One soft blob under every person, all in a single instanced draw: what grounds the figures on the
 * degraded and low tiers, where their bodies cast nothing into the shadow map (Stage 6A: ~70 people ×
 * 7 shadow-casting parts were half of the frame's draw calls on a software renderer). Follows each
 * person wherever they walk (markerRules.markerFeet).
 */
import { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { markerFeet } from "./markerRules";
import type { Person } from "./people";
import { geo, makeRadialTexture } from "./sceneMaterials";

const BLOB_M = 1.25;

let blobMat: THREE.MeshBasicMaterial | null = null;
function material(): THREE.MeshBasicMaterial {
  blobMat ??= new THREE.MeshBasicMaterial({ map: makeRadialTexture(), color: "#000000", transparent: true, opacity: 0.62, depthWrite: false });
  return blobMat;
}

export function BlobShadows({ people }: { people: readonly Person[] }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const mx = useMemo(() => new THREE.Matrix4(), []);
  const flat = useMemo(() => new THREE.Matrix4().makeRotationX(-Math.PI / 2), []);
  useFrame(() => {
    const m = ref.current;
    if (!m) return;
    const s = useStore.getState();
    for (let i = 0; i < people.length; i++) {
      const [x, z] = markerFeet(s, people[i]);
      // On the person's own floor (walks stay on it, src/scene/encounters.ts).
      m.setMatrixAt(i, mx.makeTranslation(x, (people[i].workstation.position[1] ?? 0) + 0.018, z).multiply(flat));
    }
    m.count = people.length;
    m.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh key={people.length} ref={ref} args={[geo.plane(BLOB_M, BLOB_M), material(), Math.max(1, people.length)]} frustumCulled={false} renderOrder={1} />;
}
