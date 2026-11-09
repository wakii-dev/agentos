/**
 * What a mission handoff says through the existing speech-bubble layer (the name tag turns into a
 * bubble: Nameplate.tsx / NameplateProjector.tsx both read `speechOf` below). At departure the
 * sender says what is handed over (`label`), or the receiver says what is coming when the follow camera is on them and the
 * sender far off (`receiverInFrame`); on docking the receiver answers with a short acknowledgement. An encounter's own speech (a colleague walking over to talk) always wins: this is
 * only the fallback for the moments nobody is talking. Ambient traffic never speaks. Independent of
 * the work-flow toggle (owner: the bubbles of a mission handoff stay when packets are off). Demo Mode
 * only (timeline.ts answers nothing in Live Mode).
 */
import type { ActiveLink } from "@/domain/types";
import { floorOf } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import type { Message } from "@/i18n";
import { poseNow, type WorkerPose } from "../encounters";
import { findPerson } from "../people";
import { DOCK_AT, LONG_LINE_M, missionHandoffsOf, travellingPacket } from "./timeline";
import { ackOf, packetTitle } from "./title";

/** The sender's line shows for the first part of the flight (≈ 2 s at the default speed). */
export const SAY_END = 0.24;
/** The receiver's reply after docking (≈ 2 s at the default speed). */
export const ACK_END = DOCK_AT + 0.22;

/**
 * Is the follow camera on this handoff's receiver with the sender far off or on another floor (followLong.ts)? Then the line that
 * opens the handoff is the one in frame: the receiver's, not a bubble on a far speck (review, look/follow). Elsewhere, on another
 * preset or over a short line, both ends read and the sender speaks.
 */
function receiverInFrame(s: Pick<AppState, "workers" | "humans" | "camera" | "snapshot" | "mode">, l: ActiveLink): boolean {
  // The store's own answer (followCamera.followKey: the packet travelling), so a paused or seeked frame reads the same as a playing one.
  if (s.camera.preset !== "follow-workflow" || travellingPacket(s)?.link !== l) return false;
  const [a, b] = [findPerson(s, l.from)?.workstation.position, findPerson(s, l.to)?.workstation.position];
  if (!a || !b) return false;
  return floorOf(a[1] ?? 0) !== floorOf(b[1] ?? 0) || Math.hypot(a[0] - b[0], a[2] - b[2]) > LONG_LINE_M;
}

/** The receiver's line as the work sets off towards them: what is coming, in their own words. One object per label: a bubble reader compares by identity. */
const incoming = new WeakMap<Message, Message>();
function incomingLine(label: Message): Message {
  let m = incoming.get(label);
  if (!m) { m = { vi: `Em nhận: ${packetTitle(label, "vi")}`, en: `On it: ${packetTitle(label, "en")}` }; incoming.set(label, m); }
  return m;
}

/** The handoff line `workerId` is saying right now, if any. Newest handoff first. `onReceiver` says the handoff is filmed from its receiver. */
export function handoffSpeech(s: Pick<AppState, "snapshot" | "humans" | "mode">, workerId: string, onReceiver: (l: ActiveLink) => boolean = () => false): Message | null {
  let said: Message | null = null;
  let best = Infinity;
  for (const p of missionHandoffsOf(s)) {
    const l = p.link;
    if (p.local >= best) continue;
    if (p.local < SAY_END && l.label) {
      const speaker = onReceiver(l) ? l.to : l.from;
      if (speaker === workerId) { said = speaker === l.to ? incomingLine(l.label) : l.label; best = p.local; }
    } else if (l.to === workerId && p.local >= DOCK_AT && p.local < ACK_END) { said = ackOf(l); best = p.local; }
  }
  return said;
}

/**
 * What `workerId` is saying right now, the one answer every bubble reader goes through (Nameplate.tsx draws the
 * bubble, NameplateProjector.tsx lays it out, progressBar/ProgressBars.tsx steps aside for it): the encounter's
 * own line first, else the mission handoff line, and the far sender of a handoff filmed from its receiver says neither. Pass `pose` when the caller already has it. Nobody speaks until
 * the intro is done (intro-2 review): the tour tells its story in its captions, and a bubble beside a caption
 * (the section shot's "Đây là 3 việc cần anh chị quyết định.") read as two voices at once.
 */
export function speechOf(s: AppState, workerId: string, pose: WorkerPose | null | undefined = undefined): Message | null {
  if (s.intro !== "done") return null;
  const onReceiver = (l: ActiveLink) => receiverInFrame(s, l);
  // The far sender of a handoff filmed from its receiver says nothing while the work is on its way, not even an encounter's line.
  if (missionHandoffsOf(s).some((q) => q.link.from === workerId && q.local < DOCK_AT && onReceiver(q.link))) return null;
  const p = pose === undefined ? poseNow(s, workerId) : pose;
  return p?.speech ?? handoffSpeech(s, workerId, onReceiver);
}
