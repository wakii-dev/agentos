/**
 * How bright a desk screen is for a worker state (spec R-22): lit while someone is at work, dark when the
 * desk has nothing to do. A pure function of the state, so a screen never glows for no reason.
 *
 *   screenLevel(state) → 0..1    WORKING, COLLABORATING, WAITING_APPROVAL bright · IDLE, OFFLINE dark
 *   screenGain(level)  → 0.4..1  what the screen's tint is multiplied by (a level of 1 changes nothing)
 */
import type { WorkerState } from "@/domain/types";

export const SCREEN_LEVEL: Readonly<Record<WorkerState, number>> = {
  WORKING: 1,
  COLLABORATING: 1,
  WAITING_APPROVAL: 0.9,
  FAILED: 0.9,
  COMPLETED: 0.7,
  IDLE: 0.2,
  OFFLINE: 0,
};

/** States whose screen is bright (level ≥ this). */
export const BRIGHT_FROM = 0.85;

export function screenLevel(state: WorkerState): number {
  return SCREEN_LEVEL[state];
}

/** A dark screen still shows its desktop, dimmed: never fully black, never louder than the tint itself. */
export function screenGain(level: number): number {
  return 0.4 + 0.6 * Math.min(1, Math.max(0, level));
}
