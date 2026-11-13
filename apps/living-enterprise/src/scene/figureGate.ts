/**
 * When the office's people may be built (final-look, intro-2 Request 1: "first frame under 1 s"). Building every person
 * (the procedural stand-in's skin, its baked geometry and clones, ~520 ms of the 930 ms first commit) held back the
 * tour's first picture, the tower seen from 275 m, where nobody inside is visible. So while the intro is about to play,
 * the people are built only once that first picture is on screen (CinematicIntro opens the gate on the frame it notes
 * `introClock.firstFrameAt`); the tour holds the tower until the scene has settled and been warmed (intro/warmup.ts,
 * which waits for new materials to stop arriving), so they are in, compiled and posed before the camera comes near
 * anyone: nothing pops in. With no intro to play (it is done, skipped, or reduced motion lands straight on the office)
 * the gate is open from the start. Once open it stays open for the page: a Replay does not rebuild anyone.
 */
import { useSyncExternalStore } from "react";
import { useStore } from "@/engine/store";

let open = false;
const listeners = new Set<() => void>();

/** Lets the people be built (idempotent). */
export function openFigureGate(): void {
  if (open) return;
  open = true;
  for (const l of listeners) l();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  // The intro ending (done, skipped) opens it too: someone has to be at their desk once the office is on show.
  const off = useStore.subscribe((s) => s.intro, (intro) => { if (intro === "done") openFigureGate(); });
  return () => { listeners.delete(listener); off(); };
}

const snapshot = (): boolean => open || useStore.getState().intro === "done";

/** True once the office's people may be built. */
export function useFigureGate(): boolean {
  return useSyncExternalStore(subscribe, snapshot, snapshot);
}

/**
 * People still standing in for their rigged figure (PersonFigure: the model being probed or loaded). The intro's warm-up
 * (intro/warmup.ts) waits for none to be left: React reveals suspended content a few hundred ms after it loads, so with the
 * people built after the first frame the rigged figures came in after the warm-up, as a hitch once the tour moved.
 */
let pending = 0;
export function figurePending(delta: 1 | -1): void {
  pending = Math.max(0, pending + delta);
}
export function figuresPending(): number {
  return pending;
}
