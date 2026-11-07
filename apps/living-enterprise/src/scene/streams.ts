/**
 * Which mission handoffs are on the floor as work packets right now, and who is being docked on:
 * the answer the name tags (Nameplate.tsx, NameplateProjector.tsx) and the follow camera share.
 * Kept under its old name for those callers; the source of truth is packets/timeline.ts. Ambient
 * background traffic is not a "stream": it never keeps a tag up or steals the camera.
 */
import type { AppState } from "@/engine/store";
import { landingPulse, missionPacketsOf } from "./packets/timeline";

type Src = Pick<AppState, "display" | "snapshot" | "humans" | "mode" | "playback">;

/** Is `workerId` at either end of a mission packet drawn right now? Their tag stays up for it. */
export function inStream(s: Src, workerId: string): boolean {
  return missionPacketsOf(s).some((p) => p.link.to === workerId || p.link.from === workerId);
}

/** How strongly `workerId` is being docked on (0..1): the brightest pulse of any packet arriving at them. */
export function landingAt(s: Src, workerId: string): number {
  let best = 0;
  for (const p of missionPacketsOf(s)) if (p.link.to === workerId) best = Math.max(best, landingPulse(p.local));
  return best;
}
