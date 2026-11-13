/**
 * The one rule for scene light that changes with time or with state (crisp slice, owner 2026-11-08 on the M2:
 * "đèn chớp chớp nhức mắt"; WCAG 2.3.1 as the bar, executives in the room). Nothing blinks and nothing pops:
 *
 *   ease     a light whose level or colour follows a state (desk screens, monitor strips, light pools, the AI's
 *            panel, a pod's status colour) moves toward its new value with time constant LIGHT_TAU_S: a change of
 *            state is a fade of about a second, never a cut.
 *   breathe  a light that rises and falls by itself (the heartbeat on the pod rims and the crown, a failed screen)
 *            follows a raised cosine of BREATH_MIN_S or longer per breath: one smooth rise a breath, at most
 *            1 / BREATH_MIN_S (0.42) a second, far from 3 flashes a second, and no edge.
 *
 * The heartbeat keeps its meaning: busier work breathes faster (`breathPeriodS`, from the pulse's bpm), status is the
 * colour (and always the word, in the HUD). The ECG line of the HUD (ui/pulse) still draws the beat itself.
 * Reduced motion: no breathing, and a change of state is applied at once (a single step, nothing repeats).
 */

/** Seconds: a light reaches 63 % of a new level in this time, 95 % in three times it. */
export const LIGHT_TAU_S = 0.6;
/** The fastest breath, seconds (busiest work). */
export const BREATH_MIN_S = 2.4;
/** The slowest breath, seconds (at rest). */
export const BREATH_MAX_S = 6;
/** Heartbeats per breath: 48 bpm → 5 s, 100 bpm and over → BREATH_MIN_S. */
export const BEATS_PER_BREATH = 4;
/** A frame longer than this (a hitch, a hidden tab) moves a light no further than this would. */
const MAX_STEP_S = 0.25;

/** Share of the way to its goal a state-driven light covers in a frame of `dtS` seconds (1 with reduced motion). */
export function lightShare(dtS: number, reducedMotion: boolean): number {
  if (reducedMotion) return 1;
  return 1 - Math.exp(-Math.min(MAX_STEP_S, Math.max(0, dtS)) / LIGHT_TAU_S);
}

/** `current` one frame closer to `goal`; snaps when within 0.1 % so a light settles. */
export function easeLight(current: number, goal: number, dtS: number, reducedMotion: boolean): number {
  const next = current + (goal - current) * lightShare(dtS, reducedMotion);
  return Math.abs(goal - next) < 1e-3 ? goal : next;
}

/** 0 … 1 … 0 over one breath: a raised cosine of the phase (in breaths), smooth at both ends. */
export function breath(phase: number): number {
  return 0.5 - 0.5 * Math.cos(2 * Math.PI * phase);
}

/** Seconds per breath for a heartbeat of `bpm` (0 = at rest: the slowest breath). */
export function breathPeriodS(bpm: number): number {
  if (!(bpm > 0)) return BREATH_MAX_S;
  return Math.min(BREATH_MAX_S, Math.max(BREATH_MIN_S, (BEATS_PER_BREATH * 60) / bpm));
}

/**
 * The phase one frame on. The phase is carried from frame to frame, not computed from the clock, so a change of
 * rhythm (a group getting busier) changes how fast it breathes, never where it is in the breath: no jump.
 */
export function advanceBreath(phase: number, dtS: number, periodS: number): number {
  return (phase + Math.min(MAX_STEP_S, Math.max(0, dtS)) / Math.max(BREATH_MIN_S, periodS)) % 1;
}
