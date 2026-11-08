/**
 * The building: three storeys of the tower (src/engine/levels.ts) drawn from the building plan
 * (src/scene/building/plan.ts) by the floor view (building/floorView.ts): the floor in view in full,
 * the floors below it as a cheap merged shell seen down the atrium, the floors above lifted off; the
 * tower in section draws every floor, the upper ones cut back along the section line. Every variant of every
 * floor is built at load and kept (building/variants.ts, T-14): a view only toggles which one is visible. Each storey's
 * architecture (building/Storey.tsx) and each full floor's interior (building/Interior.tsx: fixtures,
 * meeting room, lobby, lift lobby, zone dressing) is merged per finish, so a floor costs a dozen draw
 * calls, not a hundred. Through the storeys run the feature stair and the glass lift. Every top-level
 * part is tagged `userData.floor` (building/floorIntegrity.ts checks them).
 */
import { useEffect } from "react";
import { useThree } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { BrandWall } from "./BrandWall";
import { installFloorCheck } from "./building/floorIntegrity";
import { useFloorView } from "./building/floorView";
import { Interior } from "./building/Interior";
import { Lift } from "./building/Lift";
import { Stair } from "./building/Stair";
import { Storey } from "./building/Storey";
import { STOREY_VARIANTS, storeyShown } from "./building/variants";
import { PodMarkers } from "./PodMarkers";

/** `reflections` (Office3D's capability flag) is no longer read: the stone has no planar mirror on any tier (building/Slab.tsx). */
export function OfficeBuilding(_: { reflections: boolean }) {
  const view = useFloorView();
  const scene = useThree((s) => s.scene);
  useEffect(() => (import.meta.env.DEV ? installFloorCheck(scene) : undefined), [scene]);
  return (
    <group name="building">
      {/* Every storey variant stays built (building/variants.ts): a floor switch only changes which one shows. */}
      {STOREY_VARIANTS.map((v) => <Storey key={v.key} floor={v.floor} lod={v.lod} cut={v.cut} visible={storeyShown(view, v)} />)}
      <Stair view={view} />
      <Lift view={view} />
      <Interior view={view} />
      <PodMarkers view={view} />
      {/* Hidden, not unmounted, off the ground floor: the brand wall's logo textures stay loaded (e2e/look.spec.ts). */}
      <group name="lobby" visible={view.show[0] === "full"} userData={{ floor: 0, level: "full" }}>
        <BrandWall />
      </group>
      <Prewarm />
    </group>
  );
}

/**
 * Once the office is up, compile every material of the scene, the hidden floor variants included, while
 * nothing moves (T-14): the first switch to a floor then finds its shader programs ready. Parallel compile
 * where the browser offers it (KHR_parallel_shader_compile); in an idle callback, so the first frames come first.
 */
function Prewarm() {
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const camera = useThree((s) => s.camera);
  const ready = useStore((s) => s.intro === "done");
  useEffect(() => {
    if (!ready) return;
    const run = () => { void gl.compileAsync(scene, camera).catch(() => { /* a lost context compiles on the next frame anyway */ }); };
    const idle = typeof window.requestIdleCallback === "function" ? window.requestIdleCallback(run, { timeout: 2000 }) : window.setTimeout(run, 500);
    return () => { if (typeof window.cancelIdleCallback === "function") window.cancelIdleCallback(idle); else window.clearTimeout(idle); };
  }, [ready, gl, scene, camera]);
  return null;
}
