/**
 * What the living office is doing right now, in one place the scene's parts read each frame (spec R-22,
 * R-23). LifeLayer (./index.tsx) is the only writer. The lights (Lighting.tsx), the sky and city
 * (WorldBackdrop, cityMaterial), the desk pools (WorkstationScreens) and the pod glow (PodMarkers) read it,
 * so none of them needs to know the feed, the clock or the pulse.
 *
 *   look      the sky/sun/city look being drawn (engine/daylight.ts), eased toward the hour's look
 *   version   +1 whenever `look` changes: a reader that applied an older version applies the new one
 *   hour      the hour it stands at (Vietnam time)
 *   calm      1 lively … CALM_MIN quiet: the zone lights breathe lower when the feed has no real work
 *   quiet     the feed has had no real work for two minutes (engine/ambient.ts `isQuiet`)
 *   pulses    the heartbeat of the company and of each group, read twice a second (engine/pulse.ts)
 */
import { DUSK_HOUR, DUSK_LOOK, type DayLook } from "@/engine/daylight";
import type { PulseFrame } from "@/engine/pulse";

/** How low the zone lights go when the office is quiet (desk pools, pod glow). */
export const CALM_MIN = 0.45;

export interface LifeState {
  look: DayLook;
  version: number;
  hour: number;
  calm: number;
  quiet: boolean;
  pulses: PulseFrame | null;
}

export const LIFE: LifeState = { look: DUSK_LOOK, version: 0, hour: DUSK_HOUR, calm: 1, quiet: false, pulses: null };

/** The usual look at the usual hour: what the app starts with, and what a test resets to. */
export function resetLife(): void {
  LIFE.look = DUSK_LOOK;
  LIFE.version = 0;
  LIFE.hour = DUSK_HOUR;
  LIFE.calm = 1;
  LIFE.quiet = false;
  LIFE.pulses = null;
}

/**
 * The hour one step closer to `target` on the 24-hour circle (the short way round): `k` is the share of
 * the way covered this frame. Snaps when closer than a minute of the clock, so it settles.
 */
export function easeHour(current: number, target: number, k: number): number {
  const d = ((target - current + 36) % 24) - 12;
  if (Math.abs(d) < 1 / 60 || k >= 1) return target;
  return (current + d * k + 24) % 24;
}

/** Frame-rate independent ease share for a time constant `tauS`: 1 − e^(−dt/τ). */
export function easeShare(dtS: number, tauS: number): number {
  return tauS <= 0 ? 1 : 1 - Math.exp(-Math.max(0, dtS) / tauS);
}
