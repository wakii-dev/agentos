/**
 * Where the lobby's visitors are (spec R-22, the owner's Gate 6B bar "the lobby has nobody in it"): a pure
 * function of the mission clock. demo/lobby.ts says who comes and when (`lobbyAt`); this turns each visitor's
 * phase into a position and a posture on the aisles of the ground floor, as `WorkerPose` the rig already draws.
 *
 *   outside → the entrance gap → the stand in front of the reception counter → [papers: the Legal & Labour
 *   lead's desk] → back out through the gap
 *
 * Routes are found once per roster on the ground floor's obstacles (floorplan.findRoute), so nobody walks through
 * the counter, a desk or a sofa. Same mission time, same pose: replay, scrubbing and reset show the same lobby.
 */
import type { Department } from "@/domain/types";
import type { LobbyVisit, VisitorFrame } from "@/demo/lobby";
import { FRONT_DESK_SEAT } from "@/demo/lobby";
import { findRoute, floorObstacles, fromSeat, routePoint, type Box, type P2, type Route, type Seated } from "../floorplan";
import { STRIDE_M, type WorkerPose } from "../encounterPose";
import { HALF_D, RECEPTION } from "../building/plan";

/** Past the glass, where a visitor comes into sight; the entrance gap itself; and the stand at the counter. */
export const OUTSIDE: P2 = [0, HALF_D + 1.6];
export const ENTRANCE: P2 = [0, HALF_D - 0.6];
export const DESK_STAND: P2 = [FRONT_DESK_SEAT.position[0], RECEPTION.z + RECEPTION.d / 2 + 0.85];

export interface LobbyRoutes {
  /** Outside → the counter. */
  in: Route;
  /** The counter → the host's desk (papers only). */
  toHost: Route | null;
  /** Where the visitor stands at the host, and the host's desk they face. */
  hostSpot: P2 | null;
  hostAt: P2 | null;
  /** From where the visitor last stood → outside. */
  out: Route;
}

function routeOf(points: P2[]): Route {
  const cum = [0];
  for (let i = 1; i < points.length; i++) cum.push(cum[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  return { points, cum, length: cum[cum.length - 1] };
}

/** `a` then `b`, which starts where `a` ends. */
function join(a: Route, b: Route): Route {
  return routeOf([...a.points, ...b.points.slice(1)]);
}

/** The aisle route, or the straight line when there is none (a roster that blocks the way never hides the visitor). */
function aisle(from: P2, to: P2, boxes: Box[]): Route {
  return findRoute(from, to, boxes) ?? routeOf([from, to]);
}

const GAP = routeOf([OUTSIDE, ENTRANCE]);

/** Routes for one kind of visit: to the counter only, or on to a host. Pure of the obstacles. */
export function routesFor(boxes: Box[], host: Seated | null): LobbyRoutes {
  const inward = join(GAP, aisle(ENTRANCE, DESK_STAND, boxes));
  if (!host) return { in: inward, toHost: null, hostSpot: null, hostAt: null, out: join(aisle(DESK_STAND, ENTRANCE, boxes), routeOf([ENTRANCE, OUTSIDE])) };
  // Beside the host's chair, on their right, as a colleague with a page stands (encounters VISIT_SPOTS).
  const spot = fromSeat(host, 1.3, 0);
  const at = fromSeat(host, 0, 0);
  return {
    in: inward,
    toHost: aisle(DESK_STAND, spot, boxes),
    hostSpot: spot,
    hostAt: at,
    out: join(aisle(spot, ENTRANCE, boxes), routeOf([ENTRANCE, OUTSIDE])),
  };
}

const memo = new WeakMap<readonly Seated[], Map<string, LobbyRoutes>>();

/** The routes of `visit` on the ground floor's people (the host is looked up there); memoised per roster. */
export function lobbyRoutes(visit: Pick<LobbyVisit, "hostId">, people: readonly (Seated & { id: string })[], departments: Department[]): LobbyRoutes {
  let byKind = memo.get(people);
  if (!byKind) { byKind = new Map(); memo.set(people, byKind); }
  const key = visit.hostId ?? "";
  const hit = byKind.get(key);
  if (hit) return hit;
  const boxes = floorObstacles([...people], departments, 0);
  const routes = routesFor(boxes, visit.hostId ? people.find((p) => p.id === visit.hostId) ?? null : null);
  byKind.set(key, routes);
  return routes;
}

const walking = (route: Route, s: number, carrying: boolean): WorkerPose => {
  const p = routePoint(route, s);
  return { x: p.x, z: p.z, yaw: p.heading, stand: 1, stride: (s / STRIDE_M) * Math.PI * 2, activity: "walking", look: null, carrying, speech: null, callPartner: null };
};

const standing = (at: P2, toward: P2, activity: WorkerPose["activity"], carrying: boolean, speech: WorkerPose["speech"]): WorkerPose => ({
  x: at[0], z: at[1], yaw: Math.atan2(toward[0] - at[0], toward[1] - at[1]), stand: 1, stride: null, activity, look: toward, carrying, speech, callPartner: null,
});

/** The front desk's seat as a point to face. */
const DESK_AT: P2 = [FRONT_DESK_SEAT.position[0], FRONT_DESK_SEAT.position[2]];

/** The visitor's pose at this phase and progress. Pure. */
export function visitorPose(f: VisitorFrame, r: LobbyRoutes): WorkerPose {
  const papers = f.visit.hostId !== null;
  switch (f.phase) {
    case "arriving": return walking(r.in, f.progress * r.in.length, papers);
    case "at-desk":
      // The visitor speaks first, then listens to the answer.
      return f.progress < 0.5
        ? standing(DESK_STAND, DESK_AT, "talking", papers, f.visit.says)
        : standing(DESK_STAND, DESK_AT, "listening", papers, null);
    case "to-host": return walking(r.toHost ?? r.out, f.progress * (r.toHost ?? r.out).length, papers);
    case "with-host": {
      const spot = r.hostSpot ?? DESK_STAND;
      const at = r.hostAt ?? DESK_AT;
      // The page changes hands in the first half, then a word.
      return standing(spot, at, f.progress < 0.5 ? "handing" : "talking", f.progress < 0.4, null);
    }
    case "leaving": return walking(r.out, f.progress * r.out.length, false);
  }
}

/** What the front desk says to this visitor right now (their answer, in the second half of the stay), or null. */
export function deskReply(f: VisitorFrame): LobbyVisit["reply"] | null {
  return f.phase === "at-desk" && f.progress >= 0.5 ? f.visit.reply : null;
}
