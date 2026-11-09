/**
 * Where everyone is at a moment of a mission, from the schedule (encounters.ts plans it): the shared
 * types, the timing of a handoff in person, and the PURE pose function. Split from encounters.ts
 * (Stage 6A: over the 500-line budget); encounters.ts re-exports everything here, so callers import
 * from one place.
 *
 *   poseAt(schedule, personId, tMs, reducedMotion) → WorkerPose   where they are and what they do
 */
import type { Message } from "@/i18n";
import { routePoint, type P2, type Route } from "./floorplan";

export const STAND_S = 0.9;
export const TALK_S = 4;
export const CALL_S = 5.5;
export const LISTEN_LEAD_S = 1.2;
export const HAND_S = 1.4;
export const STEP_IN_M = 0.4;
export const TURN_S = 0.5;
/** Metres per full gait cycle, measured from the walk clip's planted foot: tying the legs to distance is what stops feet sliding. */
export const STRIDE_M = 1.28;

/** Walking pace, real metres per second at the default playback speed. */
export const WALK_M_PER_S = 1.35;
/** AI workers move a little quicker and smoother than people (KINDS); still a walking pace. */
export const AI_WALK_M_PER_S = 1.6;
export const paceOf = (p: object): number => ("kind" in p && p.kind === "ai" ? AI_WALK_M_PER_S : WALK_M_PER_S);

export type Activity = "desk" | "rising" | "walking" | "talking" | "listening" | "calling" | "approval" | "presenting" | "receiving" | "reviewing" | "signing" | "handing" | "presiding";

export interface WorkerPose {
  x: number;
  z: number;
  /** World facing, same convention as workstation.rotationY: forward = (sin yaw, cos yaw). */
  yaw: number;
  /** 0 seated … 1 fully standing. */
  stand: number;
  /** Gait phase in radians while walking, else null. */
  stride: number | null;
  activity: Activity;
  /** World point (x, z) they are looking at, if any. */
  look: P2 | null;
  carrying: boolean;
  speech: Message | null;
  callPartner: string | null;
  /** The height of the seat sat on (m above the floor) when it is not a desk chair, such as an office-life stool; absent: a desk chair (humanRigStanding.ts `seatLift`). */
  seatY?: number;
  /** A coffee in hand (office life, at a pantry counter). */
  mug?: boolean;
  /** Seated on a platform this high (m): what they sit on and their head are raised by it (demo/namedPeople.ts). */
  plinthY?: number;
}

/** One person's outing: up from the chair, along the route, a stay at `spot`, back the same way. */
export interface Leg { t0: number; tStand: number; tArrive: number; tBack: number; tSat: number; route: Route; exit: P2; spot: P2 }

interface Base { from: string; to: string; stepId: string; label: Message; t0: number }
export interface WalkEncounter extends Base, Leg { kind: "walk"; tTalkEnd: number }
/** Both leave their desks and meet in the aisle: the document changes hands there. */
export interface MeetEncounter extends Base { kind: "meet"; tArrive: number; tTalkEnd: number; visitor: Leg; host: Leg }
export interface CallEncounter extends Base { kind: "call"; t1: number }
/** No time or nobody free: the sender says it from the desk, the colleague looks up. */
export interface BriefEncounter extends Base { kind: "brief"; t1: number }
/**
 * One end is an automation worker, which never leaves its chair (automation/station.ts): the work
 * travels as a packet of light (the packet layer draws it), and the person at the other end turns to it.
 */
export interface PacketEncounter extends Base { kind: "packet"; t1: number }
export type Encounter = WalkEncounter | MeetEncounter | CallEncounter | BriefEncounter | PacketEncounter;

/** Too far to bring it: a call to the approver if one is named, then waiting beside the desk, document in hand. */
export interface ApprovalSpan { worker: string; t0: number; t1: number; look: P2; side: P2; approver: string | null }

/** Taking a document to the approver in person: stands with it while they review, then back. */
export interface ApprovalVisit extends Leg { worker: string; approver: string; label: Message; tDecided: number; tHanded: number }

/** The approver at their desk: reading from the request until the decision, then signing. `byPacket`: asked by an automation worker, so no call, the page arrives on the desk. */
export interface ApproverSpan { approver: string; worker: string; t0: number; tDecided: number; tSigned: number; t1: number; byPacket: boolean }

/** A step going wrong, and who it belongs to. */
export interface Failure { worker: string; t: number }

export interface Schedule {
  encounters: Encounter[];
  approvals: ApprovalSpan[];
  visits: ApprovalVisit[];
  approvers: ApproverSpan[];
  failures: Failure[];
  /** How long after a failure it is the thing to look at. */
  reactMs: number;
  /** `station`: an automation worker, which never leaves its chair (automation/station.ts). */
  seats: Map<string, { x: number; z: number; yaw: number; offline: boolean; station: boolean }>;
  /** Mission-ms per real second at the speed this schedule was tuned for. */
  rate: number;
}

export const overlaps = (a0: number, a1: number, b0: number, b1: number) => a0 < b1 && b0 < a1;
export const smooth = (u: number) => { const x = Math.max(0, Math.min(1, u)); return x * x * (3 - 2 * x); };

export function angleLerp(a: number, b: number, u: number): number {
  const d = Math.atan2(Math.sin(b - a), Math.cos(b - a));
  return a + d * u;
}

export function towards(fromX: number, fromZ: number, p: P2): number {
  return Math.atan2(p[0] - fromX, p[1] - fromZ);
}

interface Stay { activity: Activity; look: P2; carrying: boolean; speech: Message | null }

/** Anyone on an outing, whatever its purpose: up, along the route, the stay, back and down. */
function legPose(leg: Leg, seat: { x: number; z: number; yaw: number }, t: number, rate: number, tLeave: number, carry: { out: boolean; back: boolean }, stay: Stay): WorkerPose {
  const pose = (x: number, z: number, yaw: number, stand: number, activity: Activity, stride: number | null, carrying: boolean, speech: Message | null, look: P2 | null): WorkerPose => (
    { x, z, yaw, stand, activity, stride, carrying, speech, look, callPartner: null }
  );
  if (t < leg.tStand) {
    const u = smooth((t - leg.t0) / (leg.tStand - leg.t0));
    return pose(seat.x + (leg.exit[0] - seat.x) * u, seat.z + (leg.exit[1] - seat.z) * u, angleLerp(seat.yaw, routePoint(leg.route, 0).heading, u), u, "rising", null, carry.out && u > 0.5, null, null);
  }
  if (t < leg.tArrive) {
    const s = ((t - leg.tStand) / (leg.tArrive - leg.tStand)) * leg.route.length;
    const p = routePoint(leg.route, s);
    return pose(p.x, p.z, p.heading, 1, "walking", (s / STRIDE_M) * Math.PI * 2, carry.out, null, null);
  }
  if (t < tLeave) {
    const arrive = routePoint(leg.route, leg.route.length).heading;
    const yaw = angleLerp(arrive, towards(leg.spot[0], leg.spot[1], stay.look), smooth(((t - leg.tArrive) / rate) / TURN_S));
    return pose(leg.spot[0], leg.spot[1], yaw, 1, stay.activity, null, stay.carrying, stay.speech, stay.look);
  }
  if (t < leg.tBack) {
    const s = leg.route.length * (1 - (t - tLeave) / (leg.tBack - tLeave));
    const p = routePoint(leg.route, s);
    const back = routePoint(leg.route, Math.max(0, s - 0.7));
    return pose(p.x, p.z, s < 0.75 ? seat.yaw : Math.atan2(back.x - p.x, back.z - p.z), 1, "walking", (s / STRIDE_M) * Math.PI * 2, carry.back, null, null);
  }
  const u = smooth((t - leg.tBack) / (leg.tSat - leg.tBack));
  return pose(leg.exit[0] + (seat.x - leg.exit[0]) * u, leg.exit[1] + (seat.z - leg.exit[1]) * u, seat.yaw, 1 - u, "rising", null, carry.back && u < 0.5, null, null);
}

/** The document changes hands halfway through a talk. */
const handed = (t: number, e: { tArrive: number; tTalkEnd: number }) => t >= e.tArrive + (e.tTalkEnd - e.tArrive) / 2;
const speaking = (t: number, e: { tArrive: number; tTalkEnd: number }) => t < e.tArrive + (e.tTalkEnd - e.tArrive) * 0.85;

/** PURE: the same arguments always give the same pose, whatever was asked for before. */
export function poseAt(schedule: Schedule, workerId: string, tMs: number, reducedMotion = false): WorkerPose {
  const seat = schedule.seats.get(workerId);
  if (!seat) throw new Error(`poseAt: unknown worker "${workerId}"`);
  const seated: WorkerPose = { x: seat.x, z: seat.z, yaw: seat.yaw, stand: 0, stride: null, activity: "desk", look: null, carrying: false, speech: null, callPartner: null };
  if (seat.offline || seat.station) return seated;
  const { rate } = schedule;

  for (const v of schedule.visits) {
    if (v.worker !== workerId || tMs < v.t0 || tMs >= v.tSat) continue;
    const approver = schedule.seats.get(v.approver);
    if (!approver) continue;
    if (reducedMotion) return tMs < v.tDecided ? { ...seated, activity: "listening", look: [approver.x, approver.z] } : seated;
    // Until the decision the document stays with the visitor, held out. Then it is the approver's to
    // sign and hand back, and the visitor leaves with it.
    const tSigned = v.tHanded - HAND_S * rate;
    const pose = legPose(v, seat, tMs, rate, v.tHanded, { out: true, back: true }, { activity: tMs >= tSigned ? "receiving" : "presenting", look: [approver.x, approver.z], carrying: tMs < v.tDecided, speech: tMs >= v.tDecided ? null : v.label });
    // A step in to take the page back, and a step away again before leaving.
    if (tMs >= tSigned && tMs < v.tHanded) {
      const u = smooth((tMs - tSigned) / (0.5 * rate)) * (1 - smooth((tMs - (v.tHanded - 0.35 * rate)) / (0.35 * rate)));
      const dx = approver.x - v.spot[0];
      const dz = approver.z - v.spot[1];
      const len = Math.hypot(dx, dz) || 1;
      pose.x += (dx / len) * STEP_IN_M * u;
      pose.z += (dz / len) * STEP_IN_M * u;
    }
    return pose;
  }
  for (const a of schedule.approvers) {
    if (a.approver !== workerId || tMs < a.t0 || tMs >= a.t1) continue;
    const asking = schedule.seats.get(a.worker);
    const visit = schedule.visits.find((v) => v.worker === a.worker && v.approver === a.approver && tMs >= v.t0 && tMs < v.tSat);
    const look: P2 | null = visit ? (tMs >= visit.tArrive ? [visit.spot[0], visit.spot[1]] : null) : asking && !a.byPacket ? [asking.x, asking.z] : null;
    const onCall = !visit && !a.byPacket && tMs < a.t0 + CALL_S * rate;
    const activity: Activity = tMs < a.tDecided ? "reviewing" : visit && tMs >= a.tSigned ? "handing" : "signing";
    // With the visitor there the page is in their hand; alone, the approver has it on the desk.
    return { ...seated, activity, look, carrying: tMs < a.tDecided && !visit, callPartner: onCall ? a.worker : null };
  }

  for (const e of schedule.encounters) {
    if (e.from !== workerId && e.to !== workerId) continue;
    const isSender = e.from === workerId;
    const other = schedule.seats.get(isSender ? e.to : e.from);
    if (!other) continue;

    if (e.kind === "walk" || e.kind === "meet") {
      if (reducedMotion) {
        // No walking: heads turn and the bubble shows, from the desks.
        const t1 = e.tArrive + TALK_S * rate;
        const t0 = e.tArrive;
        if (tMs >= t0 && tMs < t1) return { ...seated, activity: "listening", look: [other.x, other.z], speech: isSender ? e.label : null };
        continue;
      }
      if (e.kind === "meet") {
        const mine = isSender ? e.visitor : e.host;
        const theirs = isSender ? e.host : e.visitor;
        if (tMs < mine.t0 || tMs >= mine.tSat) continue;
        const has = handed(tMs, e);
        return legPose(mine, seat, tMs, rate, e.tTalkEnd, { out: isSender, back: !isSender }, {
          activity: isSender ? "talking" : "listening",
          look: theirs.spot,
          carrying: isSender ? !has : has,
          speech: isSender && speaking(tMs, e) ? e.label : null,
        });
      }
      if (isSender) {
        if (tMs >= e.t0 && tMs < e.tSat) {
          return legPose(e, seat, tMs, rate, e.tTalkEnd, { out: true, back: false }, { activity: "talking", look: [other.x, other.z], carrying: !handed(tMs, e), speech: speaking(tMs, e) ? e.label : null });
        }
      } else if (tMs >= e.tArrive - LISTEN_LEAD_S * rate && tMs < e.tTalkEnd) {
        const visitor = legPose(e, other, tMs, rate, e.tTalkEnd, { out: true, back: false }, { activity: "talking", look: [seat.x, seat.z], carrying: false, speech: null });
        return { ...seated, activity: "listening", look: [visitor.x, visitor.z], carrying: handed(tMs, e) };
      }
      continue;
    }

    if (tMs < e.t0 || tMs >= e.t1) continue;
    const u = (tMs - e.t0) / (e.t1 - e.t0);
    // A word from the desk, or work arriving from (or sent to) an automation worker as a packet: the person turns to it.
    if (e.kind === "brief" || e.kind === "packet" || reducedMotion) {
      return { ...seated, activity: "listening", look: [other.x, other.z], speech: isSender && u < 0.85 ? e.label : null };
    }
    return {
      ...seated,
      activity: "calling",
      callPartner: isSender ? e.to : e.from,
      speech: isSender && u < 0.7 ? e.label : null,
    };
  }

  for (const a of schedule.approvals) {
    if (a.worker !== workerId || tMs < a.t0 || tMs >= a.t1 + STAND_S * rate) continue;
    if (reducedMotion) return tMs < a.t1 ? { ...seated, activity: "approval", look: a.look } : seated;
    // With someone named to ask, the call comes first; then they get up to wait with it.
    const riseAt = a.approver ? Math.min(a.t0 + CALL_S * rate, a.t1 - STAND_S * rate) : a.t0;
    if (a.approver && tMs < riseAt) return { ...seated, activity: "calling", callPartner: a.approver, look: a.look };
    const rising = smooth((tMs - riseAt) / (STAND_S * rate));
    const sitting = tMs >= a.t1 ? smooth((tMs - a.t1) / (STAND_S * rate)) : 0;
    const u = rising * (1 - sitting);
    const face = towards(a.side[0], a.side[1], a.look);
    return {
      ...seated,
      x: seat.x + (a.side[0] - seat.x) * u,
      z: seat.z + (a.side[1] - seat.z) * u,
      yaw: angleLerp(seat.yaw, face, u),
      stand: u,
      activity: tMs < a.t1 ? "approval" : "rising",
      look: a.look,
      carrying: u > 0.5,
    };
  }
  return seated;
}

/** The encounter under way at tMs, if any (for the camera). */
export function encounterAt(schedule: Schedule, tMs: number): Encounter | null {
  let found: Encounter | null = null;
  for (const e of schedule.encounters) {
    const end = e.kind === "walk" || e.kind === "meet" ? e.tTalkEnd : e.t1;
    if (tMs >= e.t0 && tMs < end) found = e;
  }
  return found;
}

