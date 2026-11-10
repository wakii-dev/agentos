/**
 * The moments of a mission the intro tour films, read from the mission's own events and people (no
 * names, no per-mission branch): the work arriving at the team (the first handoff a digital worker
 * sends, so a work packet is seen leaving and docking), work passing between colleagues on the way,
 * the human-in-the-loop decision (the approver of the first approval that is decided), the flow going
 * on after it (the next handoff), and the result (the mission's completion, with the handoff that
 * brings it back). Each moment says from which mission time the camera wants to be on it and how long
 * it stays, in real seconds at the tour's playback speed. Pure.
 */
import type { Mission, MissionEvent } from "@/domain/types";
import { LINK_DURATION_MS } from "@/engine/projection";
import { floorOf } from "@/engine/levels";
import { DOCK_AT } from "../packets/timeline";
import { isHuman, type Person } from "../people";

export type StoryKind = "arrival" | "handoff" | "approval" | "continue" | "result";

export interface StoryBeat {
  kind: StoryKind;
  /** The event the beat is about, mission ms: the handoff, the decision, the completion. */
  at: number;
  /** The camera is on the beat from this mission time. */
  from: number;
  /** Real seconds the shot lasts at the tour's speed. */
  dwell: number;
  /** The least it may last when the next moment comes soon after: its own moment must still be seen. */
  minDwell: number;
  /** Who is in it: [sender, receiver] for a handoff, [worker, approver] for the decision, [sender, receiver] of the last handoff (or the last worker) for the result. */
  people: string[];
  stepId?: string;
  /** May be left out when the tour runs long; the others never are. */
  optional: boolean;
  /** Rank among the optional ones (lower is kept first). */
  rank: number;
}

/** Mission ms before a handoff the shot opens: the sender is seen at work, then the packet rises. */
export const HANDOFF_LEAD_MS = 1600;
/** Mission ms before the decision: the approver reads, signs and hands it back (encounters.ts). */
export const DECISION_LEAD_MS = 5000;
/** Mission ms after the decision the shot stays: the work moves on. */
export const DECISION_TAIL_MS = 6000;
/** …and at least this long: the page handed back. */
export const DECISION_MIN_TAIL_MS = 1600;
/** A handoff this soon after the decision is filmed in the decision's own shot… */
export const CONTINUE_WITHIN_MS = 14_000;
/** …which stays on until the work has been on its way this long (lifted off the worker's desk). */
export const LEAVE_MS = 2500;
/** The result shot opens at most this long before the completion, mission ms. */
export const RESULT_SPAN_MS = 12_000;
/** Real seconds a shot holds after its moment: a packet docked, the value landed. */
const SETTLE_S = 0.6;
const RESULT_HOLD_S = 1.2;

type Handoff = Extract<MissionEvent, { type: "handoff" }>;
type Lookup = (id: string) => Person | undefined;

const floorOfPerson = (p: Person) => floorOf(p.workstation.position[1] ?? 0);
const podOf = (p: Person) => (isHuman(p) ? p.id : p.supervisorId ?? p.id);

/** A handoff both of whose ends are on the floor plan; `packet` when a digital worker sends it (drawn as a work packet). */
function placed(e: Handoff, find: Lookup): { from: Person; to: Person; packet: boolean } | null {
  const from = find(e.from);
  const to = find(e.to);
  return from && to ? { from, to, packet: !isHuman(from) } : null;
}

export function storyOf(m: Mission, find: Lookup, speed: number): StoryBeat[] {
  const handoffs = m.events.filter((e): e is Handoff => e.type === "handoff");
  const docked = (DOCK_AT * LINK_DURATION_MS + HANDOFF_LEAD_MS) / speed / 1000;
  const handoffBeat = (e: Handoff, kind: StoryKind, optional: boolean, rank = 0): StoryBeat => ({
    kind, at: e.t, from: Math.max(0, e.t - HANDOFF_LEAD_MS), dwell: docked + SETTLE_S, minDwell: docked, people: [e.from, e.to], stepId: e.stepId, optional, rank,
  });
  const out: StoryBeat[] = [];
  /** Handoffs some beat already films. */
  const filmed = new Set<number>();

  const arrival = handoffs.find((e) => placed(e, find)?.packet);
  if (arrival) out.push(handoffBeat(arrival, "arrival", false));

  const requested = m.events.find((e): e is Extract<MissionEvent, { type: "approval.requested" }> => e.type === "approval.requested"
    && m.events.some((d) => d.type === "approval.decided" && d.stepId === e.stepId && d.t > e.t));
  const decided = requested && m.events.find((d): d is Extract<MissionEvent, { type: "approval.decided" }> => d.type === "approval.decided" && d.stepId === requested.stepId && d.t > requested.t);
  const step = requested && m.steps.find((s) => s.id === requested.stepId);
  if (requested && decided && step && find(step.workerId)) {
    const approver = requested.approverId && find(requested.approverId) ? requested.approverId : null;
    const from = Math.max(requested.t, decided.t - DECISION_LEAD_MS);
    // The work going on after the decision (owner brief: "a person approves; the flow continues"). When the next
    // handoff leaves soon after, the decision's shot stays on until the work has left the worker in frame; later
    // than that, it is a moment of its own.
    const next = handoffs.find((e) => e.t > decided.t && placed(e, find));
    const soon = !!next && next.t - decided.t <= CONTINUE_WITHIN_MS;
    const tail = soon ? next.t + LEAVE_MS : decided.t + DECISION_TAIL_MS;
    out.push({
      kind: "approval", at: decided.t, from, dwell: (tail - from) / speed / 1000, minDwell: (decided.t + DECISION_MIN_TAIL_MS - from) / speed / 1000,
      people: approver ? [step.workerId, approver] : [step.workerId], stepId: step.id, optional: false, rank: 0,
    });
    if (next && soon) filmed.add(next.t);
    // Its own moment is the first left out when the tour runs long (the decision's caption still says the work moves on).
    if (next && !soon) out.push(handoffBeat(next, "continue", true, -1));
  }

  const completed = m.events.find((e) => e.type === "mission.completed");
  if (completed) {
    const last = [...handoffs].reverse().find((e) => e.t <= completed.t && placed(e, find));
    const lastStep = [...m.steps].reverse().find((s) => find(s.workerId));
    const from = Math.max(0, last ? Math.max(last.t - HANDOFF_LEAD_MS, completed.t - RESULT_SPAN_MS) : completed.t - RESULT_SPAN_MS);
    const people = last ? [last.from, last.to] : lastStep ? [lastStep.workerId] : [];
    const dwell = (completed.t - from) / speed / 1000 + RESULT_HOLD_S;
    if (people.length) out.push({ kind: "result", at: completed.t, from, dwell, minDwell: dwell, people, optional: false, rank: 0 });
  }

  // Work on its way between colleagues, besides the beats above: between floors first, then between pods.
  const taken = new Set([...out.map((b) => b.at), ...filmed]);
  const end = out.find((b) => b.kind === "result")?.from ?? completed?.t ?? Infinity;
  const extra = handoffs
    .filter((e) => !taken.has(e.t) && e.t > (arrival?.t ?? -1) && e.t < end && placed(e, find)?.packet)
    .map((e) => {
      const p = placed(e, find)!;
      const rank = floorOfPerson(p.from) !== floorOfPerson(p.to) ? 0 : podOf(p.from) !== podOf(p.to) ? 1 : 2;
      return { e, rank };
    })
    .sort((a, b) => a.rank - b.rank || a.e.t - b.e.t);
  extra.forEach(({ e, rank }, i) => out.push(handoffBeat(e, "handoff", true, rank * 100 + i)));

  return out.sort((a, b) => a.from - b.from);
}
