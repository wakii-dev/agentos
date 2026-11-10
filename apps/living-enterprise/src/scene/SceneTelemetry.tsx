/**
 * DEV only: which encounters the current mission has shown so far, tallied on every store tick or
 * seek (not per rendered frame, so a slow software renderer misses nothing) into
 * `window.__le_scene.seen` (sceneDebug.ts). The browser lane reads it to report the in-person vs
 * call share from a real run of the store rather than from code. Renders nothing; not mounted in a
 * production build (Office3D).
 */
import { useEffect } from "react";
import { useStore } from "@/engine/store";
import { encounterAt, scheduleOf } from "./encounters";
import { sceneDebug } from "./sceneDebug";

export function SceneTelemetry() {
  useEffect(() => {
    let last = { missionId: "", tMs: 0 };
    sceneDebug.ready = true;
    const unsubscribe = useStore.subscribe((s) => {
      // A new mission, or the clock running backwards (restart / rewind), starts a fresh tally.
      if (s.missionId !== last.missionId || s.tMs < last.tMs - 1) sceneDebug.seen = {};
      last = { missionId: s.missionId, tMs: s.tMs };
      const schedule = scheduleOf(s);
      const e = schedule ? encounterAt(schedule, s.tMs) : null;
      if (e) sceneDebug.seen[`${e.from}>${e.to}#${e.stepId}`] = e.kind;
    });
    return () => { sceneDebug.ready = false; unsubscribe(); };
  }, []);
  return null;
}
