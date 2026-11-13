/**
 * Office life (owner 2026-11-08: "free staff get up and move so the office feels alive"): colleagues, people and AI
 * digital workers, whom the running mission does not need now and then leave their desk, walk to the pantry for a
 * coffee, sit at a collaboration table with a laptop for a while, stand at a café table, look over a product display in the
 * lobby, or stop by a pod colleague's desk for a word, and come back. Demo Mode only and illustrative: it is no work item, no step, no packet, and it adds
 * nothing to any KPI, token, cost or value number. Live Mode has none of it.
 *
 * This file is the policy, pure and with no geometry; the scene turns it into routes and poses (scene/officeLife/**):
 *
 *   officeLifeBusy(mission)   everyone office life never moves: whoever the mission references (step owners, both ends
 *                             of a handoff, approvers: engine/projection.ts `missionActorIds`), the front desk and the
 *                             lobby's hosts and the workers its visits start (demo/lobby.ts)
 *   mayLeave(person, busy)    not busy, not OFFLINE, not an automation worker (it never leaves its chair), not the front desk
 *   lifeSeed(missionId)       the seed of a mission's office life; lifeUnit(seed, n, tag) a draw in [0, 1) from it
 *   OFFICE_LIFE               the timings, in real seconds at the default playback speed, and the limits per floor
 *
 * Deterministic like the lobby: the same mission, roster and time always give the same office, so replay, scrubbing and
 * reset show the same people in the same places. Nobody the mission needs ever leaves, so nobody has to be back for a step.
 */
import type { Mission } from "@/domain/types";
import { missionActorIds } from "@/engine/projection";
import { FRONT_DESK_ID, lobbyVisitsOf } from "./lobby";
import { hashOf } from "./rosterCast";

export const OFFICE_LIFE = {
  /** At most this many of a floor's people away from their desk at any moment (walking, standing or seated elsewhere). */
  maxAwayPerFloor: 5,
  /** Zones kept occupied all the time on each floor (two at a collaboration table, one at the café): the floor's minimum away. */
  lanesPerFloor: 3,
  /** Two people on one floor never begin to get up within this of each other: no shift change. */
  staggerS: 3.5,
  /** Whoever takes over a zone is settled this long before the one there gets up (and may come up to `earlyS` sooner). */
  overlapS: 3,
  earlyS: 30,
  /** A stay that cannot hand over is extended by this, at most `extendTries` times. */
  extendS: 4,
  extendTries: 8,
  /** How long people stay: seated at a collaboration table, standing at the café, a coffee at the counter, a word at a desk, a look at a display. */
  stayS: { seat: [55, 85], stand: [35, 55], coffee: [10, 16], chat: [7, 11], display: [9, 14] } as Readonly<Record<"seat" | "stand" | "coffee" | "chat" | "display", readonly [number, number]>>,
  /** Back at the desk, someone stays at least this long before leaving again. */
  cooldownS: 20,
  /** A short errand (a coffee, a word) may start about this often per floor, with this much seeded jitter. */
  errandEveryS: 8,
  errandJitterS: 5,
  /** No walk begins or ends within this of the mission's start or end: the idle and the finished office stand still. */
  marginS: 1.5,
  /** Nobody walks further than this for a coffee or a word (the floor is 48 m by 40 m), nor gets up for less than `minWalkM`. */
  maxWalkM: 36,
  minWalkM: 2,
} as const;

/** Everyone office life must never move in this mission. Memoised per mission. */
export function officeLifeBusy(mission: Mission): ReadonlySet<string> {
  const hit = busyMemo.get(mission);
  if (hit) return hit;
  const ids = new Set<string>(missionActorIds(mission));
  ids.add(FRONT_DESK_ID);
  for (const v of lobbyVisitsOf(mission)) {
    ids.add(v.workerId);
    if (v.hostId) ids.add(v.hostId);
  }
  busyMemo.set(mission, ids);
  return ids;
}
const busyMemo = new WeakMap<Mission, ReadonlySet<string>>();

/** May this person leave their desk for office life? (Any desk-holder: a digital worker or a person.) */
export function mayLeave(p: { id: string; baseState: string; kind?: string; seatRole?: string }, busy: ReadonlySet<string>): boolean {
  return !busy.has(p.id) && p.baseState !== "OFFLINE" && p.kind !== "automation" && p.seatRole === undefined;
}

export function lifeSeed(missionId: string): number {
  return hashOf(`living-enterprise/office-life/v1/${missionId}`);
}

/** A seeded draw in [0, 1) for (seed, n, tag). */
export function lifeUnit(seed: number, n: number, tag: number): number {
  return hashOf(`${seed}:${n}:${tag}`) / 4294967296;
}

/** A stay of `kind` in real seconds, seeded by (seed, n). */
export function stayOf(kind: keyof typeof OFFICE_LIFE.stayS, seed: number, n: number): number {
  const [lo, hi] = OFFICE_LIFE.stayS[kind];
  return lo + (hi - lo) * lifeUnit(seed, n, 11);
}
