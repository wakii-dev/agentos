/**
 * Auto-advance timer per scene (pausable), plus the scene's timed beats: the show reaches its
 * interesting moments by seeking, never by a faster clock, so nobody sprints on screen. Manual
 * navigation always wins immediately.
 */
import { useEffect, useRef, useState } from "react";
import { useStore } from "@/engine/store";
import { SCENES, sceneDuration, type SceneBeat } from "./script";

export interface PresentationClock {
  /** 0..1 progress inside the current scene. */
  progress: number;
  paused: boolean;
  setPaused(v: boolean): void;
  restartScene(): void;
}

/** Beats that have come due and have not fired yet (pure). */
export function dueBeats(beats: readonly SceneBeat[], elapsedSec: number, fired: ReadonlySet<number>): number[] {
  return beats.flatMap((b, i) => (!fired.has(i) && elapsedSec >= b.atSec ? [i] : []));
}

export function usePresentationClock(scene: number, onElapsed: () => void): PresentationClock {
  const [progress, setProgress] = useState(0);
  const [paused, setPaused] = useState(false);
  const elapsed = useRef(0);
  const fired = useRef(new Set<number>());
  const onElapsedRef = useRef(onElapsed);
  onElapsedRef.current = onElapsed;

  useEffect(() => { elapsed.current = 0; fired.current = new Set(); setProgress(0); }, [scene]);

  useEffect(() => {
    const duration = sceneDuration(scene);
    if (paused || duration <= 0) return;
    const beats = SCENES[scene]?.beats ?? [];
    let last = performance.now();
    const id = window.setInterval(() => {
      const now = performance.now();
      elapsed.current += (now - last) / 1000;
      last = now;
      for (const i of dueBeats(beats, elapsed.current, fired.current)) {
        fired.current.add(i);
        beats[i].run(useStore.getState());
      }
      const p = Math.min(1, elapsed.current / duration);
      setProgress(p);
      if (p >= 1) { window.clearInterval(id); onElapsedRef.current(); }
    }, 200);
    return () => window.clearInterval(id);
  }, [scene, paused]);

  return { progress, paused, setPaused, restartScene: () => { elapsed.current = 0; fired.current = new Set(); setProgress(0); } };
}
