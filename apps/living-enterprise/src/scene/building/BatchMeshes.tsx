/**
 * Draws a built batch (building/batch.ts): one mesh, one draw call, per finish. Opaque finishes cast
 * and receive shadows unless `shadows` is off (a shell floor seen from far); glass and lights do not.
 * Owns the geometries: disposes them when they are replaced or unmounted.
 */
import { useEffect } from "react";
import { FINISHES, SHADOW_FINISHES, disposeAll, type Geometries } from "./batch";
import { finishMaterial, RENDER_ORDER } from "./finishes";

export function BatchMeshes({ geometries, near = false, shadows = true, name }: { geometries: Geometries; near?: boolean; shadows?: boolean; name?: string }) {
  useEffect(() => () => disposeAll(geometries), [geometries]);
  return (
    <group name={name}>
      {FINISHES.map((f) => {
        const g = geometries[f];
        if (!g) return null;
        const solid = shadows && SHADOW_FINISHES.has(f);
        return <mesh key={f} name={`${name ?? "batch"}-${f}`} geometry={g} material={finishMaterial(f, near)} castShadow={solid} receiveShadow={solid} renderOrder={RENDER_ORDER[f] ?? 0} />;
      })}
    </group>
  );
}
