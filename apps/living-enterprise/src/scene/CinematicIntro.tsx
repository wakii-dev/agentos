/**
 * Plays while `store.intro` is "pending" | "playing": mounts the exterior and drives the camera
 * along introPath for ~18 s, then flips the store to "done" (CameraRig takes over). Reduced motion
 * skips straight to "done". Replay = the UI sets "pending" again; Skip = the UI sets "done".
 * `introClock` is a store-free ref the UI may read for progress.
 */
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";
import { useStore } from "@/engine/store";
import { PRESET_POSE } from "@/engine/presets";
import { IntroExterior } from "./IntroExterior";
import { INTRO_DURATION, samplePath } from "./introPath";

export const introClock = { elapsed: 0, duration: INTRO_DURATION, progress: 0 };
export function useIntroProgress(): typeof introClock {
  return introClock;
}

declare global {
  interface Window {
    /** Dev-only: hold the intro at `t` seconds (captures, look e2e); `hold(null)` lets it run again. */
    __livingEnterpriseIntro?: { hold(t: number | null): void };
  }
}
let heldAt: number | null = null;
if (import.meta.env.DEV && typeof window !== "undefined") window.__livingEnterpriseIntro = { hold: (t) => { heldAt = t; } };

const _pos = new THREE.Vector3();
const _tgt = new THREE.Vector3();

export function CinematicIntro() {
  const intro = useStore((s) => s.intro);
  const start = useRef<number | null>(null);

  useEffect(() => {
    if (intro !== "pending") return;
    const s = useStore.getState();
    s.setIntro(s.reducedMotion ? "done" : "playing");
  }, [intro]);

  useEffect(() => {
    if (intro === "playing") start.current = null;
    else { introClock.elapsed = 0; introClock.progress = intro === "done" ? 1 : 0; }
  }, [intro]);

  useFrame(({ camera, clock }) => {
    const s = useStore.getState();
    if (s.intro !== "playing") return;
    if (s.reducedMotion) { s.setIntro("done"); return; }
    if (start.current === null) start.current = clock.elapsedTime;
    if (heldAt !== null) start.current = clock.elapsedTime - heldAt;
    const t = clock.elapsedTime - start.current;
    introClock.elapsed = t;
    introClock.progress = Math.min(1, t / INTRO_DURATION);
    if (t >= INTRO_DURATION) {
      const o = PRESET_POSE["executive-overview"];
      camera.position.set(o.position[0], o.position[1], o.position[2]);
      camera.lookAt(o.target[0], o.target[1], o.target[2]);
      s.setIntro("done");
      return;
    }
    samplePath(t, _pos, _tgt);
    camera.position.copy(_pos);
    camera.lookAt(_tgt);
  });

  if (intro === "done") return null;
  return <IntroExterior />;
}
