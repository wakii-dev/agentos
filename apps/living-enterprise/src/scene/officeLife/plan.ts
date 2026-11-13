/**
 * The office's life over one mission (demo/officeLife.ts says who may leave and for how long; this plans where and when).
 *
 *   planOfficeLife(input) → OfficeLife     the mission's outings, planned a floor at a time when first asked for (index.ts memoises)
 *
 * Per floor, in passes, each outing checked against everything placed before it (book.ts `fits`):
 *  1. Zone lanes (OFFICE_LIFE.lanesPerFloor): one person at the floor's café and two at its collaboration tables, from before
 *     the mission starts to after it ends, so those zones are taken at every moment and the floor has its minimum away. A
 *     lane hands over: the next person is settled before the one there gets up (or that one stays a little longer); a zone
 *     still left empty for a while gets someone who covers the gap (fillGaps).
 *  2. Errands: a coffee at a pantry counter (people), a look at a product display, or a word at a pod colleague's desk
 *     (anyone free), on seeded slots.
 * Destinations come only from layout data (spots.ts) and the colleague's own desk; routes are the floor's aisle routes
 * (routes.ts: floorplan.ts bestRoute over floorObstacles: desks, chairs, walls, fixtures, the atrium) and stay on the walker's
 * floor and, on floors the tower in section cuts, on their side of the section line. Pure: no clock, no randomness.
 */
import type { Department, Mission } from "@/domain/types";
import { type FloorIndex, FLOORS } from "@/engine/levels";
import { AMBIENT_LINK_MS, AMBIENT_SLOT_MS, ambientAt } from "@/engine/ambient";
import { missionActorIds } from "@/engine/projection";
import { lifeSeed, lifeUnit, mayLeave, OFFICE_LIFE, officeLifeBusy, stayOf } from "@/demo/officeLife";
import { lobbyAt } from "@/demo/lobby";
import { hashOf } from "@/demo/rosterCast";
import { floorOfSeat, fromSeat, type Box, type P2, type Route, type Seated } from "../floorplan";
import { paceOf, poseAt, STAND_S, TURN_S, type Schedule } from "../encounterPose";
import { lobbyRoutes, visitorPose } from "../life/lobbyPose";
import { isHuman, type Person } from "../people";
import { BIN_MS, FloorBook } from "./book";
import { baseOf, buildOuting, leadMs, walkMs, type Company, type Outing, type OutingBase, type Purpose } from "./outing";
import { floorBoxes, toDesk, toSpot } from "./routes";
import { sideOf, spotsOn, type Spot } from "./spots";

export { floorBoxes } from "./routes";

export interface PlanInput { mission: Mission; people: readonly Person[]; departments: Department[]; schedule: Schedule }

/** One floor's office life over the mission. */
export interface FloorLife {
  floor: FloorIndex;
  outings: Outing[];
  byWorker: ReadonlyMap<string, Outing[]>;
  /** Chats by the colleague visited. */
  byHost: ReadonlyMap<string, Outing[]>;
  /** Who keeps whom company at a table, per standing outing id. */
  company: ReadonlyMap<string, Company[]>;
  /** Away from their desk, per BIN_MS of the mission (tests, debug). */
  away: Int16Array;
}

/**
 * The mission's office life, planned a floor at a time the first time a floor is asked for (a floor in view; the others
 * cost nothing until then). Each floor's plan depends only on the mission, the roster and the schedule, never on when it
 * was asked for, so it is the same plan whichever floor comes first.
 */
export interface OfficeLife {
  rate: number;
  /** The floor of everyone with a desk. */
  floorOf: ReadonlyMap<string, FloorIndex>;
  floor(f: FloorIndex): FloorLife;
  /** The floors planned so far. */
  planned(): FloorIndex[];
}

const S = (s: number, rate: number) => s * rate;
/** Spots tried per person and time: the nearest free few, out of the nearest SPOTS_KNOWN of the group (whose routes get cached). */
const SPOTS_PER_PERSON = 2;
const SPOTS_KNOWN = 3;
/** Full checks one search for a zone's next occupant may run before it gives up (the plan is built in the frame it is needed). */
const TRIES_PER_SEARCH = 60;
/** Hand-over times tried, in steps of this (real s). */
const HANDOVER_STEP_S = 2;
/** The id of an outing being tried (book.ts tells its own samples from others' by id). */
const CANDIDATE = "life:candidate";

const podOf = (p: Person) => ("supervisorId" in p && p.supervisorId) || p.id;
const seatOf = (p: Seated) => ({ x: p.workstation.position[0], z: p.workstation.position[2], yaw: p.workstation.rotationY });
const deskOf = (p: Seated): P2 => [p.workstation.position[0], p.workstation.position[2]];
const crow = (a: P2, b: P2) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/** Each digital worker's background handoffs (engine/ambient.ts, as the projection runs it), as mission-ms spans. */
function linkSpans(mission: Mission, people: readonly Person[]): Map<string, [number, number][]> {
  const out = new Map<string, [number, number][]>();
  const seen = new Set<string>();
  const busy = missionActorIds(mission);
  for (let t = 0; t <= mission.durationMs + AMBIENT_SLOT_MS; t += AMBIENT_SLOT_MS) {
    for (const l of ambientAt(t, people, busy).links) {
      if (seen.has(l.stepId)) continue;
      seen.add(l.stepId);
      const start = t - l.progress * AMBIENT_LINK_MS;
      for (const id of [l.from, l.to]) { const s = out.get(id) ?? []; s.push([start, start + AMBIENT_LINK_MS]); out.set(id, s); }
    }
  }
  return out;
}

/** Everyone the mission or the lobby has up and about on `floor`, noted on its book. */
function noteOthers(book: FloorBook, floor: FloorIndex, input: PlanInput): void {
  const { mission, people, schedule, departments } = input;
  const D = mission.durationMs;
  const byId = new Map(people.map((p) => [p.id, p]));
  const stand = S(STAND_S, schedule.rate);
  const spans: [string, number, number][] = [
    ...schedule.encounters.flatMap((e): [string, number, number][] => e.kind === "walk" ? [[e.from, e.t0, e.tSat]] : e.kind === "meet" ? [[e.from, e.visitor.t0, e.visitor.tSat], [e.to, e.host.t0, e.host.tSat]] : []),
    ...schedule.visits.map((v): [string, number, number] => [v.worker, v.t0, v.tSat]),
    ...schedule.approvals.map((a): [string, number, number] => [a.worker, a.t0, a.t1 + stand]),
  ];
  for (const [id, a, b] of spans) {
    const p = byId.get(id);
    if (!p || floorOfSeat(p) !== floor) continue;
    for (let t = Math.max(0, Math.ceil(a / BIN_MS) * BIN_MS); t <= Math.min(D, b); t += BIN_MS) {
      const pose = poseAt(schedule, id, t);
      if (pose.stand > 0.05) book.note(`mission:${id}`, t, pose.x, pose.z);
    }
  }
  if (floor !== 0) return;
  const ground = people.filter((p) => floorOfSeat(p) === 0);
  for (let t = 0; t <= D; t += BIN_MS) {
    for (const f of lobbyAt(mission, t).visitors) {
      const p = visitorPose(f, lobbyRoutes(f.visit, ground, departments));
      book.note(`lobby:${f.visit.id}`, t, p.x, p.z);
    }
  }
}

interface Ctx { mission: Mission; floor: FloorIndex; boxes: Box[]; book: FloorBook; seed: number; rate: number; D: number; placed: Outing[]; serial: { n: number } }

function baseFor(ctx: Ctx, p: Person, purpose: Purpose, lane: number | null, spot: Spot | null, host: Person | null, at: P2, yaw: number, look: P2 | null): OutingBase {
  return { id: CANDIDATE, worker: p.id, floor: ctx.floor, purpose, lane, spot, host: host?.id ?? null, hostSeat: host ? seatOf(host) : null, seat: seatOf(p), at, yaw, look, sit: spot?.kind === "seat", pace: paceOf(p) };
}

/** The outing settled at `settledAt` until `upAt` (either may be infinite), or null when a walk would cross the mission's edges. */
function shaped(ctx: Ctx, base: OutingBase, route: Route, settledAt: number, upAt: number): Outing | null {
  const margin = S(OFFICE_LIFE.marginS, ctx.rate);
  let o = buildOuting(base, route, settledAt, upAt, ctx.rate);
  if (Number.isFinite(o.tSettled) && (o.t0 < margin || o.tSettled > ctx.D - margin)) return null;
  // Getting back would run past the end: they are still there when the mission ends.
  if (Number.isFinite(o.tUp) && o.tSat > ctx.D - margin) o = buildOuting(base, route, settledAt, Infinity, ctx.rate);
  if (Number.isFinite(o.tUp) && o.tUp < margin) return null;
  return o;
}

/** Book it under its own id; returns it. */
function place(ctx: Ctx, o: Outing, id = `life:${ctx.mission.id}:${ctx.floor}:${ctx.serial.n++}`): Outing {
  const named = { ...o, id };
  ctx.book.add(named);
  ctx.placed.push(named);
  return named;
}

/** Try `o`; place it when everything allows. */
function tryPlace(ctx: Ctx, o: Outing | null): Outing | null {
  return o && ctx.book.fits(o) === null ? place(ctx, o) : null;
}

/** People in a seeded order (draw `n`), nearer to `to` first when given, and those `preferred` before the rest. */
function ordered(ctx: Ctx, people: Person[], to: P2[], n: number, preferred: (p: Person) => boolean = () => true): Person[] {
  const near = (p: Person) => (to.length ? Math.min(...to.map((s) => crow(s, deskOf(p)))) : 0);
  return people.map((p) => ({ p, k: (preferred(p) ? 0 : 1000) + near(p) + 6 * lifeUnit(ctx.seed, n, idHash(p.id)) })).sort((a, b) => a.k - b.k).map((e) => e.p);
}

const idHashes = new Map<string, number>();
const idHash = (id: string) => { let h = idHashes.get(id); if (h === undefined) { h = hashOf(id); idHashes.set(id, h); } return h; };

/** The spots of `group` open to `p` (side of the section line; a counter is for people's coffee), nearest first, and at a
 * collaboration table the stools with a laptop before the bare ones (a bare stool's typing hands rest on an empty table). */
function spotsFor(ctx: Ctx, p: Person, group: Spot[]): Spot[] {
  const side = sideOf(ctx.floor, p.workstation.position[2]);
  const desk = deskOf(p);
  const key = (s: Spot) => crow(s.at, desk) + (s.kind === "seat" && !s.laptop ? BARE_STOOL_M : 0);
  return group.filter((s) => (s.side === "any" || s.side === side) && (s.kind !== "counter" || isHuman(p))).sort((a, b) => key(a) - key(b));
}

/** How much further a stool with a laptop may be than a bare one and still come first (m). */
const BARE_STOOL_M = 6;

/** Roughly the span of an outing from `p`'s desk to `to` (crow's flight, a third longer), for the cheap checks. */
function roughSpan(ctx: Ctx, p: Person, to: P2, settled: number, up: number): [number, number] {
  const walk = walkMs(crow(deskOf(p), to) * 1.3, paceOf(p), ctx.rate) + S(STAND_S * 3 + TURN_S * 2, ctx.rate);
  return [settled - walk, up + walk];
}

/** Lane `lane`'s next occupant, settled at the first of `times` that admits one, getting up at `upAt(settled)` or, for a digital
 * worker with background work coming up, early enough to be back at the desk for it (never for less than MIN_STAY_S, nor
 * before `atLeast`). */
function nextOccupant(ctx: Ctx, people: Person[], group: Spot[], lane: number | null, n: number, times: number[], upAt: (settled: number) => number, atLeast = -Infinity): Outing | null {
  const minStay = S(MIN_STAY_S[group[0].kind === "seat" ? "seat" : "stand"], ctx.rate);
  // At the café people first (coffee, and no background work to be back for), at the collaboration tables digital workers
  // first (on a laptop), then anyone.
  const prefer = group[0].kind === "seat" ? (p: Person) => !isHuman(p) : isHuman;
  const order = ordered(ctx, people, group.map((s) => s.at), n, prefer).map((p) => ({ p, spots: spotsFor(ctx, p, group).slice(0, SPOTS_KNOWN) }));
  let budget = TRIES_PER_SEARCH;
  // First anyone who can stay the whole planned time, then those due back sooner (fewer hand-overs, fewer gaps).
  for (const whole of [true, false]) {
    for (const settled of times) {
      const planned = upAt(settled);
      for (const { p, spots } of order) {
        if (spots.length === 0) continue;
        // The person first, over the stay at the nearest of their spots: busy, or due back too soon, and no spot will do.
        const near = roughSpan(ctx, p, spots[0].at, settled, planned);
        // A walk there must begin after the mission does (the idle office stands still) and end before it ends.
        if (Number.isFinite(settled) && (near[0] < S(OFFICE_LIFE.marginS, ctx.rate) || settled > ctx.D - S(OFFICE_LIFE.marginS, ctx.rate))) continue;
        const back = near[1] - planned;
        const link = ctx.book.nextLink(p.id, Math.max(0, near[0]));
        const up = link < near[1] ? link - back - S(OFFICE_LIFE.marginS, ctx.rate) : planned;
        if ((whole && up < planned) || up < atLeast || (Number.isFinite(settled) && up - settled < minStay) || up <= S(OFFICE_LIFE.marginS, ctx.rate)) continue;
        if (!ctx.book.free(p.id, null, null, [near[0], up + back])) continue;
        let tried = 0;
        for (const spot of spots) {
          if (tried >= SPOTS_PER_PERSON) break;
          const rough = roughSpan(ctx, p, spot.at, settled, up);
          if (!ctx.book.spotFree(spot.id, rough)) continue;
          tried++;
          if (--budget < 0) return null;
          const route = toSpot(ctx.boxes, ctx.floor, p, spot);
          if (!route) continue;
          const o = tryPlace(ctx, shaped(ctx, baseFor(ctx, p, spot.kind === "seat" ? "seat" : "stand", lane, spot, null, spot.at, spot.yaw, spot.look), route, settled, up));
          if (o) return o;
        }
      }
    }
  }
  return null;
}

/** The shortest stay worth a walk to a zone (real s): a digital worker due back for background work sooner does not go. */
const MIN_STAY_S = { seat: 20, stand: 14 } as const;

/**
 * The floor's zone lanes: one at its café, two at its collaboration tables. A floor with two cafés (or two collaboration
 * zones) keeps the one with the most places: the zone in view, not a pantry tucked in a corner. A floor with no café keeps
 * its third lane at the stand tables of another zone than the collaboration tables, so the people spread over the floor
 * instead of crowding the zone the other two lanes hold.
 */
export function laneGroups(spots: Spot[]): Spot[][] {
  const largest = (list: Spot[]) => {
    const by = new Map<string, Spot[]>();
    for (const s of list) by.set(s.zoneId ?? "", [...(by.get(s.zoneId ?? "") ?? []), s]);
    return [...by.values()].sort((a, b) => b.length - a.length)[0] ?? [];
  };
  const collab = largest(spots.filter((s) => s.zone === "collab" && s.kind === "seat"));
  const cafe = largest(spots.filter((s) => s.zone === "cafe" && (s.kind === "counter" || s.kind === "stand")));
  const stands = spots.filter((s) => s.zone !== "cafe" && s.kind === "stand");
  const elsewhere = stands.filter((s) => s.zoneId !== collab[0]?.zoneId);
  return [cafe.length ? cafe : elsewhere.length ? elsewhere : stands, collab, collab].filter((g) => g.length > 0).slice(0, OFFICE_LIFE.lanesPerFloor);
}

/** The one there gets up at `upAt` instead, if that breaks nothing: the outing as it now stands, or null. */
function stayUntil(ctx: Ctx, o: Outing, upAt: number): Outing | null {
  ctx.book.remove(o);
  const longer = shaped(ctx, baseOf(o), o.out, o.tSettled, upAt);
  if (longer && ctx.book.fits(longer) === null) {
    ctx.placed.splice(ctx.placed.indexOf(o), 1);
    return place(ctx, longer, o.id);
  }
  ctx.book.add(o);
  return null;
}

/** A lane: who holds it now, or when to try again to start it. */
interface Lane { group: Spot[]; cur: Outing | null; retry: number }
/** A lane nobody could take is tried again this much later (real s). */
const LANE_RETRY_S = 6;
/** The idle office's people at a zone stay at least this long once the mission starts (real s). */
const FIRST_STAY_MIN_S = 26;

function planLanes(ctx: Ctx, people: Person[], spots: Spot[]): void {
  const rate = ctx.rate;
  const kindOf = (g: Spot[]) => (g[0].kind === "seat" ? "seat" : "stand") as "seat" | "stand";
  let n = 0;
  const upAt = (g: Spot[]) => (settled: number) => settled + S(stayOf(kindOf(g), ctx.seed, ++n), rate);
  const steps = (from: number, count: number, sign: 1 | -1) => Array.from({ length: count }, (_, j) => from + sign * S(j * HANDOVER_STEP_S, rate));
  const lanes: Lane[] = laneGroups(spots).map((group, i, all) => {
    // Already there in the idle office, each lane getting up at its own moment of a first stay, long enough for whoever takes
    // over to walk there from across the floor once the mission has started.
    const share = 0.5 + (0.5 * (i + lifeUnit(ctx.seed, 950 + i, 3))) / all.length;
    const first = Math.max(S(FIRST_STAY_MIN_S, rate), S(stayOf(kindOf(group), ctx.seed, 900 + i), rate) * share);
    const cur = nextOccupant(ctx, people, group, i, 1000 * i, [-Infinity], () => first);
    return { group, cur, retry: cur ? Infinity : S(OFFICE_LIFE.marginS + LANE_RETRY_S, rate) };
  });
  const due = (l: Lane) => (l.cur ? l.cur.tUp : l.retry);
  for (let guard = 0; guard < 600; guard++) {
    // The lane due first: its occupant gets up soonest, or it is empty and up for another try.
    let i = -1;
    for (let k = 0; k < lanes.length; k++) if (due(lanes[k]) < ctx.D && (i < 0 || due(lanes[k]) < due(lanes[i]))) i = k;
    if (i < 0) break;
    const lane = lanes[i];
    if (!lane.cur) {
      lane.cur = nextOccupant(ctx, people, lane.group, i, 1000 * i + ++n, steps(lane.retry, 4, 1), upAt(lane.group));
      lane.retry = lane.cur ? Infinity : lane.retry + S(LANE_RETRY_S, rate);
      continue;
    }
    let pred: Outing = lane.cur;
    const planned = pred.tUp;
    let next: Outing | null = null;
    for (let k = 0; k <= OFFICE_LIFE.extendTries; k++) {
      // Nobody could take over in time: the one there stays a little longer (each step tried afresh), if that breaks nothing.
      if (k > 0) pred = stayUntil(ctx, pred, planned + k * S(OFFICE_LIFE.extendS, rate)) ?? pred;
      if (!Number.isFinite(pred.tUp)) break;
      next = nextOccupant(ctx, people, lane.group, i, 1000 * i + ++n, steps(pred.tUp - S(OFFICE_LIFE.overlapS, rate), Math.floor(OFFICE_LIFE.earlyS / HANDOVER_STEP_S) + 1, -1), upAt(lane.group));
      if (next) break;
    }
    lane.cur = next;
    // Nobody in time: the lane is empty once the one there has left (the other lane may still hold the zone); try again then.
    if (!next) lane.retry = Number.isFinite(pred.tUp) ? pred.tLeave + S(2, rate) : Infinity;
  }
  fillGaps(ctx, people, lanes.map((l) => l.group));
}

/**
 * A zone left empty for a while (a lane could not hand over in time: everyone near was busy or due back) gets someone who
 * arrives before it empties and stays until a lane holds it again: the café and the collaboration tables are never bare.
 */
function fillGaps(ctx: Ctx, people: Person[], groups: Spot[][]): void {
  const rate = ctx.rate;
  const zones = [...new Set(groups.map((g) => g[0].zoneId))];
  for (const zoneId of zones) {
    if (zoneId === null) continue;
    const group = [...new Set(groups.filter((g) => g[0].zoneId === zoneId).flat())];
    for (let guard = 0; guard < 12; guard++) {
      const gap = firstGap(ctx, zoneId);
      if (!gap) break;
      const [a, b] = gap;
      const times = Array.from({ length: 16 }, (_, j) => a - S(OFFICE_LIFE.overlapS + j * HANDOVER_STEP_S, rate));
      const until = b + S(OFFICE_LIFE.overlapS, rate);
      if (!nextOccupant(ctx, people, group, null, 7000 + guard, times, (settled) => Math.max(until, settled + S(MIN_STAY_S[group[0].kind === "seat" ? "seat" : "stand"], rate)), until)) break;
    }
  }
}

/** The first stretch of the mission (mission ms) with nobody settled in the zone, or null. */
function firstGap(ctx: Ctx, zoneId: string): [number, number] | null {
  const there = ctx.placed.filter((o) => o.spot?.zoneId === zoneId).map((o): [number, number] => [o.tSettled, o.tUp]).sort((x, y) => x[0] - y[0]);
  let covered = 0;
  for (const [a, b] of there) {
    if (a > covered + BIN_MS) return [covered, Math.min(a, ctx.D)];
    covered = Math.max(covered, b);
    if (covered >= ctx.D) return null;
  }
  return covered < ctx.D ? [covered, ctx.D] : null;
}

type Errand = "coffee" | "chat" | "display";

function planErrands(ctx: Ctx, people: Person[], spots: Spot[]): void {
  const rate = ctx.rate;
  const counters = spots.filter((s) => s.kind === "counter");
  const displays = spots.filter((s) => s.kind === "display");
  const offset = lifeUnit(ctx.seed, ctx.floor, 21) * OFFICE_LIFE.errandEveryS;
  for (let j = 0; ; j++) {
    const t0 = S(OFFICE_LIFE.marginS + 2 + offset + j * OFFICE_LIFE.errandEveryS + lifeUnit(ctx.seed, 2000 + j, 22) * OFFICE_LIFE.errandJitterS, rate);
    if (t0 >= ctx.D) break;
    const u = lifeUnit(ctx.seed, 2000 + j, 23);
    const kind: Errand = u < 0.35 && counters.length ? "coffee" : u < 0.6 && displays.length ? "display" : "chat";
    const stay = S(stayOf(kind, ctx.seed, 4000 + j), rate);
    const roughly = (p: Person, to: P2): [number, number] => [t0, t0 + 2 * walkMs(crow(deskOf(p), to) * 1.3, paceOf(p), rate) + stay + S(4, rate)];
    const atSpot = (p: Person, group: Spot[]) => {
      let tried = 0;
      return spotsFor(ctx, p, group).some((spot) => {
        if (tried >= SPOTS_PER_PERSON || !ctx.book.free(p.id, null, spot.id, roughly(p, spot.at))) return false;
        tried++;
        const route = toSpot(ctx.boxes, ctx.floor, p, spot);
        if (!route) return false;
        const base = baseFor(ctx, p, kind, null, spot, null, spot.at, spot.yaw, spot.look);
        const settled = t0 + leadMs(base, route, rate);
        return tryPlace(ctx, shaped(ctx, base, route, settled, settled + stay)) !== null;
      });
    };
    const atDesk = (p: Person) => {
      const side = sideOf(ctx.floor, p.workstation.position[2]);
      const mates = people.filter((h) => h.id !== p.id && podOf(h) === podOf(p) && sideOf(ctx.floor, h.workstation.position[2]) === side);
      return mates.sort((a, b) => crow(deskOf(a), deskOf(p)) - crow(deskOf(b), deskOf(p))).slice(0, 2).some((host) => {
        if (!ctx.book.free(p.id, host.id, `host:${host.id}`, roughly(p, deskOf(host)))) return false;
        const way = toDesk(ctx.boxes, ctx.floor, p, host);
        if (!way) return false;
        const head = fromSeat(host, 0, 0.2);
        const face = Math.atan2(head[0] - way.spot[0], head[1] - way.spot[1]);
        const base = baseFor(ctx, p, "chat", null, null, host, way.spot, face, head);
        const settled = t0 + leadMs(base, way.route, rate);
        return tryPlace(ctx, shaped(ctx, base, way.route, settled, settled + stay)) !== null;
      });
    };
    const group = kind === "coffee" ? counters : displays;
    ordered(ctx, people, kind === "chat" ? [] : group.map((s) => s.at), 3000 + j).some((p) => (kind === "chat" ? atDesk(p) : atSpot(p, group)));
  }
}

/** Standing together at one table or counter: who keeps whom company, and from when to when. */
function companyOf(outings: Outing[], rate: number): Map<string, Company[]> {
  const out = new Map<string, Company[]>();
  const standing = outings.filter((o) => !o.sit && !o.host && o.spot);
  const turn = S(TURN_S, rate);
  for (const a of standing) {
    for (const b of standing) {
      if (a === b || a.spot!.fixture !== b.spot!.fixture) continue;
      const since = Math.max(a.tSettled, b.tSettled);
      const until = Math.min(a.tUp, b.tUp);
      if (until - since < 3 * turn) continue;
      const l = out.get(a.id) ?? [];
      l.push({ at: b.at, leads: a.id < b.id, since, until });
      out.set(a.id, l);
    }
  }
  return out;
}

function planFloor(input: PlanInput, floor: FloorIndex, links: () => Map<string, [number, number][]>): FloorLife {
  const { mission, people, departments, schedule } = input;
  const rate = schedule.rate;
  const busy = officeLifeBusy(mission);
  const book = new FloorBook(mission.durationMs, rate, links());
  noteOthers(book, floor, input);
  const free = people.filter((p) => floorOfSeat(p) === floor && mayLeave(p, busy) && sideOf(floor, p.workstation.position[2]) !== null);
  const boxes = floorBoxes(people, departments, floor);
  const seed = (lifeSeed(mission.id) ^ Math.imul(floor + 1, 0x9e3779b1)) >>> 0;
  const ctx: Ctx = { mission, floor, boxes, book, seed, rate, D: mission.durationMs, placed: [], serial: { n: 0 } };
  const spots = spotsOn(floor, boxes);
  planLanes(ctx, free, spots);
  planErrands(ctx, free, spots);
  const outings = ctx.placed;
  const byWorker = new Map<string, Outing[]>();
  const byHost = new Map<string, Outing[]>();
  for (const o of outings) {
    byWorker.set(o.worker, [...(byWorker.get(o.worker) ?? []), o]);
    if (o.host) byHost.set(o.host, [...(byHost.get(o.host) ?? []), o]);
  }
  return { floor, outings, byWorker, byHost, company: companyOf(outings, rate), away: book.awayCounts() };
}

export function planOfficeLife(input: PlanInput): OfficeLife {
  const floors = new Map<FloorIndex, FloorLife>();
  let links: Map<string, [number, number][]> | null = null;
  const linksOnce = () => (links ??= linkSpans(input.mission, input.people));
  return {
    rate: input.schedule.rate,
    floorOf: new Map(input.people.map((p) => [p.id, floorOfSeat(p)])),
    floor(f) {
      let fl = floors.get(f);
      if (!fl) { fl = planFloor(input, f, linksOnce); floors.set(f, fl); }
      return fl;
    },
    planned: () => FLOORS.filter((f) => floors.has(f)),
  };
}

/** Every outing of the mission on every floor (tests, debug: plans the floors not asked for yet). */
export const allOutings = (life: OfficeLife): Outing[] => FLOORS.flatMap((f) => life.floor(f).outings);

