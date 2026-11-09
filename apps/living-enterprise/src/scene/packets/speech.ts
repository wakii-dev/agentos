/**
 * What a mission handoff says through the existing speech-bubble layer (the name tag turns into a
 * bubble: Nameplate.tsx / NameplateProjector.tsx both read `speechOf` below). At departure the
 * sender says what is handed over (`label`); on docking the receiver answers with a short
 * acknowledgement. An encounter's own speech (a colleague walking over to talk) always wins: this is
 * only the fallback for the moments nobody is talking. Ambient traffic never speaks. Independent of
 * the work-flow toggle (owner: the bubbles of a mission handoff stay when packets are off). Demo Mode
 * only (timeline.ts answers nothing in Live Mode).
 */
import type { AppState } from "@/engine/store";
import type { Message } from "@/i18n";
import { poseNow, type WorkerPose } from "../encounters";
import { DOCK_AT, missionHandoffsOf } from "./timeline";
import { ackOf } from "./title";

/** The sender's line shows for the first part of the flight (≈ 2 s at the default speed). */
export const SAY_END = 0.24;
/** The receiver's reply after docking (≈ 2 s at the default speed). */
export const ACK_END = DOCK_AT + 0.22;

/** The handoff line `workerId` is saying right now, if any. Newest handoff first. */
export function handoffSpeech(s: Pick<AppState, "snapshot" | "humans" | "mode">, workerId: string): Message | null {
  let said: Message | null = null;
  let best = Infinity;
  for (const p of missionHandoffsOf(s)) {
    const l = p.link;
    if (l.from === workerId && l.label && p.local < SAY_END && p.local < best) { said = l.label; best = p.local; }
    else if (l.to === workerId && p.local >= DOCK_AT && p.local < ACK_END && p.local < best) { said = ackOf(l); best = p.local; }
  }
  return said;
}

/**
 * What `workerId` is saying right now, the one answer every bubble reader goes through (Nameplate.tsx draws the
 * bubble, NameplateProjector.tsx lays it out, progressBar/ProgressBars.tsx steps aside for it): the encounter's
 * own line first, else the mission handoff line. Pass `pose` when the caller already has it. Nobody speaks until
 * the intro is done (intro-2 review): the tour tells its story in its captions, and a bubble beside a caption
 * (the section shot's "Đây là 3 việc cần anh chị quyết định.") read as two voices at once.
 */
export function speechOf(s: AppState, workerId: string, pose: WorkerPose | null | undefined = undefined): Message | null {
  if (s.intro !== "done") return null;
  const p = pose === undefined ? poseNow(s, workerId) : pose;
  return p?.speech ?? handoffSpeech(s, workerId);
}
