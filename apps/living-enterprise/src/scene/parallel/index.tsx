/**
 * Parallel Universe, "Hai tương lai song song" (spec R-26): one scene graph, two cameras, two scissored passes on
 * one canvas (splitView.ts, through the composer); the simulated half adds Δ desks and Δ people as InstancedMesh
 * on camera layer 1 (ExtraTeam.tsx). Target ≤ 300 draw calls, FPS ≥ 45 is the hard gate (R-30).
 *
 * Mounted inside the Canvas in scene/Office3D.tsx; reads `store.split` and `store.whatIf`. Turning the split on
 * closes the side panel (it would cover the right half) and frames the department being tried (CameraRig fits it
 * to a half-width frame); turning it off puts the camera and the panel back as they were, so the office returns
 * to one camera and its own frame. Writes `sceneDebug.split` (dev) for e2e.
 */
import { useLayoutEffect, useRef } from "react";
import { useStore, type CameraRequest } from "@/engine/store";
import { sceneDebug } from "../sceneDebug";
import { ExtraTeam } from "./ExtraTeam";
import { splitView } from "./splitView";
import { splitTeamOf } from "./team";

export { splitRenderPass, SIMULATED_LAYER, splitView } from "./splitView";
export { splitTeamOf } from "./team";
export { splitPose } from "./frame";

interface Before { camera: CameraRequest; panelOpen: boolean }

/** The camera and the panel back to how they were before the split. */
function restore(b: Before): void {
  const s = useStore.getState();
  s.setPanelOpen(b.panelOpen);
  if (b.camera.department) { s.focusDepartment(b.camera.department); return; }
  s.focusDepartment(null);
  if (b.camera.preset === "worker-closeup" && b.camera.workerId) s.followWorker(b.camera.workerId);
  else if (b.camera.preset !== "executive-overview") s.setCameraPreset(b.camera.preset);
}

export function ParallelLayer() {
  const split = useStore((s) => s.split);
  const team = useStore((s) => (s.split ? splitTeamOf(s) : null));
  const before = useRef<Before | null>(null);

  // On the switch only (a change of the team while split keeps the camera where the user put it).
  useLayoutEffect(() => {
    splitView.on = split;
    const s = useStore.getState();
    if (split && s.whatIf) {
      before.current = { camera: s.camera, panelOpen: s.panelOpen };
      s.setPanelOpen(false);
      s.focusDepartment(s.whatIf.groupId);
    } else if (!split && before.current) {
      const b = before.current;
      before.current = null;
      restore(b);
    }
  }, [split]);

  useLayoutEffect(() => {
    if (!split) sceneDebug.split = { on: false, extraDesks: 0, extraPeople: 0 };
    else if (!team) sceneDebug.split = { on: true, extraDesks: 0, extraPeople: 0 };
  }, [split, team]);

  useLayoutEffect(() => () => { splitView.on = false; }, []);

  return team ? <ExtraTeam team={team} /> : null;
}
