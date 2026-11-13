/**
 * One outing of office life (demo/officeLife.ts): up from the desk, along an aisle route, settled at a spot for a stay,
 * and back the same way to sit down again. Its marks are mission ms and its pose is a PURE function of them, like
 * encounterPose.ts, so scrubbing in either direction at any speed lands on the same pose.
 *
 *   buildOuting(base, route, settledAt, upAt, rate)   the marks of an outing settled at its spot from `settledAt` to `upAt`
 *   outingPose(outing, tMs, rate, company)            where the person is and what they do (null: at their desk)
 *   hostPose(outing, tMs, rate)                       the colleague a chat visits, turned to the visitor
 *
 * Motion is calm and continuous: the walk eases in and out (WALK_RAMP_S) at the encounters' walking pace with the legs tied
 * to distance walked (STRIDE_M); the body faces the way it goes (through a corner, not snapped round it) and turns on the spot before sitting or setting off, a
 * turn taking longer the further it goes (TURN_RATE); getting up from the desk or sitting down onto a stool blends the
 * seated and standing clips through `stand` as at a desk, never faster than a walk carries the body sideways.
 * A stay may begin before the mission (t0 … settled = −∞: already there in the idle office) or outlast it (up … sat = +∞).
 */
import type { FloorIndex } from "@/engine/levels";
import { routePoint, type P2, type Route } from "../floorplan";
import { angleLerp, smooth, STAND_S, STRIDE_M, TURN_S, type Activity, type WorkerPose } from "../encounterPose";
import { STOOL_SEAT_Y, type Spot } from "./spots";

/** Seconds the walk takes to reach its pace, and to come to a stop. */
export const WALK_RAMP_S = 0.6;
/** A turn on the spot takes TURN_S for a quarter turn or less, and longer in proportion beyond: at most this, radians per second. */
export const TURN_RATE = Math.PI / 2 / TURN_S;
/** Getting up or sitting down moves the body at most this share of the walking pace (the clip peaks at 1.5× its mean). */
const SIDEWAYS_SHARE = 0.66;
/** Two people together at a table take turns to speak, this long each. */
export const TALK_TURN_S = 4;
/** A host looks up this long before the visitor stops at their desk (encounterPose LISTEN_LEAD_S is the same idea). */
export const HOST_LEAD_S = 1;

export type Purpose = "seat" | "stand" | "coffee" | "chat" | "display";

export interface Outing {
  /** "life:<missionId>:<floor>:<n>". */
  id: string;
  worker: string;
  floor: FloorIndex;
  purpose: Purpose;
  /** The zone lane it keeps occupied (0, 1, 2), or null for an errand. */
  lane: number | null;
  spot: Spot | null;
  /** A chat: the colleague visited at their desk, and their chair. */
  host: string | null;
  hostSeat: { x: number; z: number; yaw: number } | null;
  /** Their own desk chair: x, z, yaw. */
  seat: { x: number; z: number; yaw: number };
  /** Desk → approach, and the way back (the same aisles, reversed). */
  out: Route;
  back: Route;
  /** Where they are during the stay, facing `yaw`, looking at `look` when alone. */
  at: P2;
  yaw: number;
  look: P2 | null;
  /** Sits down at the spot (a stool) rather than standing there. */
  sit: boolean;
  /** Real metres per second. */
  pace: number;
  /** Mission ms: getting up from (and sitting back down at) the desk, sitting onto (and up from) the stool, the turns there. */
  riseMs: number; sitMs: number; turnInMs: number; turnOutMs: number;
  /** Marks, mission ms: up from the desk, standing, arrived, settled; getting up, setting off back, home, seated again. */
  t0: number; tStand: number; tArrive: number; tSettled: number;
  tUp: number; tLeave: number; tHome: number; tSat: number;
}

export function routeOf(points: P2[]): Route {
  const cum = [0];
  for (let i = 1; i < points.length; i++) cum.push(cum[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  return { points, cum, length: cum[cum.length - 1] };
}

export const reversed = (r: Route): Route => routeOf([...r.points].reverse());

/** Mission ms a walk of `length` takes at `pace` (real m/s), eased in and out. */
export function walkMs(length: number, pace: number, rate: number): number {
  const ramp = Math.min(WALK_RAMP_S, length / pace);
  return (length / pace + ramp) * rate;
}

/** Metres walked `dt` mission ms into a walk of `length`: a smooth start, the pace, a smooth stop. */
export function walkedAt(length: number, pace: number, rate: number, dt: number): number {
  const v = pace / rate;
  const a = Math.min(WALK_RAMP_S, length / pace) * rate;
  const total = length / v + a;
  const t = Math.max(0, Math.min(total, dt));
  if (a <= 0) return length;
  // The pace ramps up as a smoothstep: distance over the ramp is v·a·(x³ − x⁴/2), half of v·a at its end.
  const ramp = (x: number) => v * a * (x * x * x - (x * x * x * x) / 2);
  if (t < a) return ramp(t / a);
  if (t > total - a) return length - ramp((total - t) / a);
  return (v * a) / 2 + v * (t - a);
}

const turnBetween = (a: number, b: number) => Math.abs(Math.atan2(Math.sin(b - a), Math.cos(b - a)));
/** Mission ms to turn on the spot through `angle` radians. */
const turnMs = (angle: number, rate: number) => Math.max(TURN_S, angle / TURN_RATE) * rate;
/** Mission ms to get up (or sit down) while moving `distance` metres sideways, at `pace`. */
const riseMsOf = (distance: number, pace: number, rate: number) => Math.max(STAND_S, distance / (SIDEWAYS_SHARE * pace)) * rate;

export interface OutingBase {
  id: string; worker: string; floor: FloorIndex; purpose: Purpose; lane: number | null; spot: Spot | null; host: string | null; hostSeat: Outing["hostSeat"];
  seat: Outing["seat"]; at: P2; yaw: number; look: P2 | null; sit: boolean; pace: number;
}

/** The base of an outing (what it is, not when). */
export function baseOf(o: Outing): OutingBase {
  return { id: o.id, worker: o.worker, floor: o.floor, purpose: o.purpose, lane: o.lane, spot: o.spot, host: o.host, hostSeat: o.hostSeat, seat: o.seat, at: o.at, yaw: o.yaw, look: o.look, sit: o.sit, pace: o.pace };
}

/** How long the motions of `base` along `out` take (mission ms), from the person's own distances and turns. */
function motions(base: OutingBase, out: Route, rate: number) {
  const exit = out.points[0];
  const approach = out.points[out.points.length - 1];
  const riseMs = riseMsOf(Math.hypot(exit[0] - base.seat.x, exit[1] - base.seat.z), base.pace, rate);
  const sitMs = base.sit ? riseMsOf(Math.hypot(base.at[0] - approach[0], base.at[1] - approach[1]), base.pace, rate) : 0;
  const turnInMs = turnMs(turnBetween(facingAt(out, out.length), base.yaw), rate);
  // Standing, they may have turned to someone beside them: the turn back is timed for the whole way round.
  const turnOutMs = turnMs(base.sit ? turnBetween(base.yaw, facingAt(reversed(out), 0)) : Math.PI, rate);
  return { riseMs, sitMs, turnInMs, turnOutMs, walk: walkMs(out.length, base.pace, rate) };
}

/** Mission ms from getting up at the desk to being settled at the spot. */
export function leadMs(base: OutingBase, out: Route, rate: number): number {
  const m = motions(base, out, rate);
  return m.riseMs + m.walk + m.turnInMs + m.sitMs;
}

/**
 * The marks of an outing settled at its spot at `settledAt` and getting up at `upAt` (mission ms). `settledAt` −∞: already
 * there when the mission starts; `upAt` +∞: still there when it ends.
 */
export function buildOuting(base: OutingBase, out: Route, settledAt: number, upAt: number, rate: number): Outing {
  const m = motions(base, out, rate);
  const tSettled = settledAt;
  const tArrive = tSettled - m.turnInMs - m.sitMs;
  const tStand = tArrive - m.walk;
  const t0 = tStand - m.riseMs;
  const tUp = upAt;
  const tLeave = tUp + m.sitMs + m.turnOutMs;
  const tHome = tLeave + m.walk;
  const tSat = tHome + m.riseMs;
  return { ...base, out, back: reversed(out), riseMs: m.riseMs, sitMs: m.sitMs, turnInMs: m.turnInMs, turnOutMs: m.turnOutMs, t0, tStand, tArrive, tSettled, tUp, tLeave, tHome, tSat };
}

const lerp = (a: P2, b: P2, u: number): P2 => [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u];

/** Half the span a walker's facing is taken over: the way from 0.35 m behind to 0.35 m ahead, so a corner is turned through, not jumped. */
const FACING_HALF_M = 0.35;

/** Facing at `s` metres along a route: the direction from a little behind to a little ahead (continuous round corners). */
export function facingAt(route: Route, s: number): number {
  const a = Math.max(0, Math.min(route.length - 2 * FACING_HALF_M, s - FACING_HALF_M));
  const b = Math.min(route.length, a + 2 * FACING_HALF_M);
  const p = routePoint(route, a);
  const q = routePoint(route, b);
  return Math.hypot(q.x - p.x, q.z - p.z) > 1e-6 ? Math.atan2(q.x - p.x, q.z - p.z) : p.heading;
}

function pose(at: P2, yaw: number, stand: number, activity: Activity, stride: number | null, look: P2 | null, extra?: Pick<WorkerPose, "seatY" | "mug">): WorkerPose {
  return { x: at[0], z: at[1], yaw, stand, stride, activity, look, carrying: false, speech: null, callPartner: null, ...extra };
}

/** On a stool, from the moment they sit down onto it until they are up again: its height, so the hips sit on it (humanRigStanding.ts). */
const ON_STOOL = { seatY: STOOL_SEAT_Y } as const;
/** A coffee in hand for a stay at a pantry counter. */
const WITH_MUG = { mug: true } as const;

/**
 * Someone else at the same table during a stay. They turn to each other from `since` and back once `until` passes (the
 * first of the two to get up), over a turn each way, and talk by turns in between. `leads`: this one speaks first.
 */
export interface Company { at: P2; leads: boolean; since: number; until: number }

/** Mission ms of a stay `t − since` → talking or listening, by turns. */
const speaksAt = (t: number, since: number, leads: boolean, rate: number) => (Math.floor(Math.max(0, t - since) / (TALK_TURN_S * rate)) % 2 === 0) === leads;

/** Is the person away from their desk at `tMs` (between getting up and sitting down again)? */
export const awayAt = (o: Outing, tMs: number) => tMs >= o.t0 && tMs < o.tSat;
/** Are they at their spot, settled (not walking to or from it)? */
export const presentAt = (o: Outing, tMs: number) => tMs >= o.tSettled && tMs < o.tUp;

/** Facing during a standing stay: the spot's, turned towards company while there is some. Eased both ways. */
function stayYaw(o: Outing, tMs: number, rate: number, company: Company | null): number {
  if (!company) return o.yaw;
  const face = Math.atan2(company.at[0] - o.at[0], company.at[1] - o.at[1]);
  const turn = turnMs(turnBetween(o.yaw, face), rate);
  const w = smooth((tMs - Math.max(company.since, o.tSettled)) / turn) * (1 - smooth((tMs - company.until) / turn));
  return angleLerp(o.yaw, face, w);
}

/** The longest turn there is (mission ms): company is passed this long past its `until`. */
export const longestTurnMs = (rate: number) => turnMs(Math.PI, rate);

/**
 * PURE: the pose at `tMs`, or null when they are at their desk. `company`: who is with them at the table, passed from the
 * moment they turn to each other until a full turn after the first gets up.
 */
export function outingPose(o: Outing, tMs: number, rate: number, company: Company | null = null): WorkerPose | null {
  if (!awayAt(o, tMs)) return null;
  const seat: P2 = [o.seat.x, o.seat.z];
  const exit = o.out.points[0];
  const approach = o.out.points[o.out.points.length - 1];
  if (tMs < o.tStand) {
    const u = smooth((tMs - o.t0) / o.riseMs);
    return pose(lerp(seat, exit, u), angleLerp(o.seat.yaw, facingAt(o.out, 0), u), u, "rising", null, null);
  }
  if (tMs < o.tArrive) {
    const s = walkedAt(o.out.length, o.pace, rate, tMs - o.tStand);
    const p = routePoint(o.out, s);
    return pose([p.x, p.z], facingAt(o.out, s), 1, "walking", (s / STRIDE_M) * Math.PI * 2, null);
  }
  if (tMs < o.tSettled) {
    // Turn on the spot to face the table or the counter, then sit down onto the stool.
    if (tMs < o.tArrive + o.turnInMs) return pose(approach, angleLerp(facingAt(o.out, o.out.length), o.yaw, smooth((tMs - o.tArrive) / o.turnInMs)), 1, "listening", null, null);
    const u = smooth((tMs - o.tArrive - o.turnInMs) / o.sitMs);
    return pose(lerp(approach, o.at, u), o.yaw, 1 - u, "rising", null, null, ON_STOOL);
  }
  if (tMs < o.tUp) {
    if (o.sit) return pose(o.at, o.yaw, 0, "desk", null, null, ON_STOOL);
    // Head straight with the body throughout (look null) so it never snaps; at a desk visit, on the colleague.
    const talking = company !== null && tMs < company.until && speaksAt(tMs, Math.max(company.since, o.tSettled), company.leads, rate);
    const activity: Activity = o.host ? (Math.floor((tMs - o.tSettled) / (TALK_TURN_S * rate)) % 2 === 0 ? "talking" : "listening") : talking ? "talking" : "listening";
    return pose(o.at, stayYaw(o, tMs, rate, company), 1, activity, null, o.host ? o.look : null, o.purpose === "coffee" ? WITH_MUG : undefined);
  }
  if (tMs < o.tLeave) {
    if (o.sit && tMs < o.tUp + o.sitMs) {
      const u = smooth((tMs - o.tUp) / o.sitMs);
      return pose(lerp(o.at, approach, u), o.yaw, u, "rising", null, null, ON_STOOL);
    }
    const from = o.sit ? o.yaw : stayYaw(o, o.tUp, rate, company);
    return pose(approach, angleLerp(from, facingAt(o.back, 0), smooth((tMs - (o.tLeave - o.turnOutMs)) / o.turnOutMs)), 1, "listening", null, null);
  }
  if (tMs < o.tHome) {
    const s = walkedAt(o.back.length, o.pace, rate, tMs - o.tLeave);
    const p = routePoint(o.back, s);
    return pose([p.x, p.z], facingAt(o.back, s), 1, "walking", (s / STRIDE_M) * Math.PI * 2, null);
  }
  const u = smooth((tMs - o.tHome) / o.riseMs);
  return pose(lerp(exit, seat, u), angleLerp(facingAt(o.back, o.back.length), o.seat.yaw, u), 1 - u, "rising", null, null);
}

/**
 * The colleague a chat visits, at their desk: they look up as the visitor comes to a stop and back to their screen once the
 * visitor leaves, the gaze eased each way so the head never snaps (null outside that).
 */
export function hostPose(o: Outing, tMs: number, rate: number): WorkerPose | null {
  const seat = o.hostSeat;
  const lead = HOST_LEAD_S * rate;
  const turn = TURN_S * rate;
  if (!seat || tMs < o.tArrive - lead || tMs >= o.tUp + turn) return null;
  const ahead: P2 = [seat.x + Math.sin(seat.yaw) * 2, seat.z + Math.cos(seat.yaw) * 2];
  const w = smooth((tMs - (o.tArrive - lead)) / (lead + turn)) * (1 - smooth((tMs - o.tUp) / turn));
  // Seated, they listen (a seated "talking" gesture is a standing one: the arm held out level).
  return { x: seat.x, z: seat.z, yaw: seat.yaw, stand: 0, stride: null, activity: "listening", look: lerp(ahead, o.at, w), carrying: false, speech: null, callPartner: null };
}
