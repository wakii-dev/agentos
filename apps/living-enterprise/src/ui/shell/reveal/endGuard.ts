/**
 * The end of a mission, once per run. A pure guard decides when the moment fires: on the TRANSITION
 * into "completed" or "stopped" (never because the state merely is ended), at most once per run, and
 * never for a scrub back past the end and forward again. A run begins when a mission starts, is reset
 * or changes, or the clock is put back to 0. Demo Mode only, and never under the intro.
 * The hook that drives it against the store lives in revealStore.ts.
 */
import type { AppState, IntroPhase, Mode, PlaybackStatus } from "@/engine/store";
import { isEnded, isMissionStart, selectMissionPhase, type MissionPhase } from "../missionStatus";

export type EndPhase = "completed" | "stopped";

export interface MissionEnd {
  /** Increments on every firing, so a second end of the same mission is a new moment. */
  seq: number;
  missionId: string;
  phase: EndPhase;
}

export interface EndSnap { missionId: string; playback: PlaybackStatus; tMs: number; phase: MissionPhase; mode: Mode; intro: IntroPhase }
export interface EndGuard { armed: boolean }
export type EndEvent = "fire" | "clear" | null;

export function snapOf(s: AppState): EndSnap {
  return { missionId: s.missionId, playback: s.playback, tMs: s.tMs, phase: selectMissionPhase(s), mode: s.mode, intro: s.intro };
}

/** A new run re-arms the guard; the first ended state of an armed run fires; leaving the ended state clears. */
export function guardStep(guard: EndGuard, prev: EndSnap, next: EndSnap): { guard: EndGuard; event: EndEvent } {
  let armed = guard.armed;
  if (next.missionId !== prev.missionId || next.playback === "idle" || next.tMs === 0 || isMissionStart(prev, next)) armed = true;
  const ended = isEnded(next.phase);
  const wasEnded = isEnded(prev.phase);
  const fresh = !wasEnded || next.missionId !== prev.missionId;
  if (ended && fresh && armed && next.mode === "demo" && next.intro === "done") return { guard: { armed: false }, event: "fire" };
  if (!ended && wasEnded) return { guard: { armed }, event: "clear" };
  return { guard: { armed }, event: null };
}
