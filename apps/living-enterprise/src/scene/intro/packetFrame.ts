/**
 * A handoff filmed for the work itself (review, intro 04: "the centre of the frame holds nothing specific"; the two-shot held
 * both ends but the camera stood at one of them, so the packet was a far speck for most of its flight). The tour's frame for a
 * packet between two colleagues on one floor: of the spots from which both people, and the packet's whole route, are in the
 * picture with a clear foreground, the one that keeps the packet's flight in the middle of the picture, spread across it from
 * one colleague to the other, the nearer of them large, the columns off the action and no bystander as large as they are.
 * The route is the one the store draws (packets/where.ts), at the mission moment the shot is about. Pure. Null when no spot holds
 * it (the caller keeps the follow camera's two-shot).
 */
import type { Vec3 } from "@/domain/types";
import { floorOf, floorY } from "@/engine/levels";
import { EYE_M as GLIDE_EYE_M, shaftExit } from "../introPath";
import type { AppState } from "@/engine/store";
import { OFFICE } from "@/engine/presets";
import { DW_MID_M, localYawTo, trackBlocked, type Pose } from "../anchors";
import { framesHead, screenOf, type Lens } from "../cameraShots";
import { workHidden } from "../deskShot";
import { atriumOpening, rectContains } from "../building/plan";
import { blockedAt, COLUMN_XY, type Box, type P2 } from "../floorplan";
import { foregroundClear } from "../followCamera";
import { liveAnchor } from "../liveAnchor";
import { packetPoint, type PacketRoute } from "../packets/route";
import { missionHandoffsOf } from "../packets/timeline";
import { routeOf } from "../packets/where";
import { peopleOf, type Person } from "../people";
import { headHidden } from "../sightline";

/** Multiples of the distance at which the two ends just fill the safe width, side-on. */
const REACH = [0.5, 0.65, 0.85, 1, 1.15, 1.35];
/** Swing from side-on towards the line's own axis (radians). */
const SWINGS = [0, 0.15, -0.15, 0.3, -0.3, 0.45, -0.45, 0.6, -0.6, 0.8, -0.8, 1.05, -1.05, 1.3, -1.3];
/** The eye over the floor (m), first the two-shot's own, and the height it looks at (m): the packet flies at about this. */
const EYES = [2.45, 2.2, 2.75, 3];
const LOOK_M = 1.2;
/** Where the flight is sampled, along its route (the first and last stretch are the rise and the dock, at the two desks). */
const FLIGHT = [0.15, 0.3, 0.5, 0.7, 0.85];
/** A frame stands this far inside the outer walls: the way to it, rounded by the track, stays clear of them. */
const INSET_M = 1.8;
/** A frame stands on the floor, this far clear of the atrium's void: hanging over it, the glide would never reach eye level on its way there. */
const VOID_M = 1.5;
/** …and this far from where the camera leaves the atrium's column, so the glide on the floor stays a glide and its turn does not start in the rise. */
const FROM_SHAFT_M = 7;
/** The mission moments, ahead of the frame's own (ms), at which someone who walks over to hand the work in person is kept in frame too. */
const AHEAD_MS = [2000, 4000];
/**
 * Weights of the pick (see `cost`). Someone must be large: the nearer colleague within NEAR_M (a side-on frame of a 15 m line stood
 * 15-20 m back, the two a pair of dots and the columns in between: review of the first try, tmp/le-fix2). Over a long line the
 * frame is then along it, the far colleague small and the work coming down the middle of the picture to the near one.
 */
const CENTRE_WEIGHT = 3;
const NEAR_M = 6.5;
const NEAR_WEIGHT = 0.6;
const FAR_M = 11;
const FAR_WEIGHT = 0.04;
/** Someone else on screen as large as the nearer colleague (within RIVAL_SHARE of their distance): the review's "larger bystanders". */
const RIVAL_SHARE = 1.15;
const RIVAL_WEIGHT = 5;
const NEARER_WEIGHT = 5;
/** Spots on a ring round each colleague (m), besides those round the middle of the line: one of the two large, the other in the same picture. */
const RINGS_M = [4.6, 5.2, 6, 7, 8];
const BEARINGS = 48;
const FACE_RAD = (105 * Math.PI) / 180;
const CUT_WEIGHT = 1.2;
/** Nearer than a digital worker's mid distance (anchors DW_MID_M) costs; so does seeing the receiver from behind. */
const TOO_NEAR_WEIGHT = 1;
const BACK_COST = 5;
/** The receiver behind their own monitor (deskShot.workHidden), and how far out of the middle half of the picture they stand (per half width): the large figure reads whole, not cut at the frame's edge. */
const HIDDEN_COST = 1.5;
const RECEIVER_WEIGHT = 5;
const WHOLE_EDGE = 0.25;
/**
 * A column between the lens and the far end: across a long line side-on there is nearly always one in the picture (of 11 000 spots
 * for the hero arrival, 80 % of those that frame both ends), and refusing them all sends the camera back to one end, the packet a far
 * speck. So it costs, by how much of the action it hides: most in the middle half of the picture, and more when close.
 */
const COLUMN_MIDDLE_COST = 1.4;
const COLUMN_SIDE_COST = 0.3;
const COLUMN_CLOSE_M = 7;
const COLUMN_CLOSE_COST = 1;

const flightOf = (route: PacketRoute): Vec3[] => FLIGHT.map((u) => {
  const p = packetPoint(route, u, 1, 0, { x: 0, y: 0, z: 0 });
  return [p.x, p.y, p.z];
});

interface Input { heads: [Vec3, Vec3]; later: Vec3[]; flight: Vec3[]; base: number; seats: P2[]; others: Vec3[]; boxes: Box[]; lens: Lens; clear: (p: Vec3) => boolean; faces: (p: Vec3) => boolean; hidden: (pose: Pose) => boolean }

/** How far the flight stays from the picture's centre, 0 at the centre, 1 at the edge; Infinity when any of it leaves the picture. */
function offCentre(lens: Lens, pose: Pose, flight: readonly Vec3[]): number {
  const { l, t, r, b } = lens.safe;
  const [cx, cy] = [(l + r) / 2, (t + b) / 2];
  let sum = 0;
  for (const q of flight) {
    const at = screenOf(lens, pose, q);
    if (!at || at[0] < l || at[0] > r || at[1] < t || at[1] > b) return Infinity;
    sum += Math.hypot((at[0] - cx) / ((r - l) / 2), (at[1] - cy) / ((b - t) / 2));
  }
  return sum / flight.length;
}

/** What the columns standing in front of the action cost this pose. */
function columnsCost(lens: Lens, pose: Pose, far: number, base: number): number {
  const [cx, , cz] = pose.position;
  let c = 0;
  for (const [x, z] of COLUMN_XY) {
    const d = Math.hypot(x - cx, z - cz);
    if (d >= far) continue;
    const at = screenOf(lens, pose, [x, base + 1.4, z]);
    if (!at || at[0] < 0 || at[0] > lens.width) continue;
    c += Math.abs(at[0] - lens.width / 2) < lens.width / 4 ? COLUMN_MIDDLE_COST : COLUMN_SIDE_COST;
    if (d < COLUMN_CLOSE_M) c += COLUMN_CLOSE_COST;
  }
  return c;
}

/** How far a head stands out of the middle half of the picture, per half width of the picture. */
function edge(lens: Lens, pose: Pose, head: Vec3): number {
  const at = screenOf(lens, pose, head);
  return at ? Math.max(0, Math.abs(at[0] / lens.width - 0.5) * 2 - 0.5) : 1;
}

function cost(input: Input, pose: Pose): number {
  const { heads: [a, b], flight, others, lens } = input;
  const off = offCentre(lens, pose, flight);
  if (off === Infinity) return Infinity;
  const [cx, , cz] = pose.position;
  const [da, db] = [Math.hypot(a[0] - cx, a[2] - cz), Math.hypot(b[0] - cx, b[2] - cz)];
  // The frame is about the one the work is coming to: as in the follow view (followLong.ts), they are the large figure, turned to the lens.
  const near = db;
  let nearer = 0;
  let cut = 0;
  let rival = 0;
  for (const q of others) {
    const d = Math.hypot(q[0] - cx, q[2] - cz);
    if (d >= near * RIVAL_SHARE) continue;
    const at = screenOf(lens, pose, q);
    if (!at || at[0] < 0 || at[0] > lens.width) continue;
    if (d < near && at[1] > lens.safe.b - 60 && at[1] < lens.safe.b + 260) cut++;
    else if (d < near && at[1] <= lens.safe.b) nearer++;
    else if (at[1] <= lens.safe.b) rival++;
  }
  return CENTRE_WEIGHT * off + NEAR_WEIGHT * Math.max(0, near - NEAR_M) + FAR_WEIGHT * Math.max(0, Math.max(da, db) - FAR_M)
    + TOO_NEAR_WEIGHT * Math.max(0, DW_MID_M - near) + (input.faces(pose.position) ? 0 : BACK_COST) + (input.hidden(pose) ? HIDDEN_COST : 0) + RECEIVER_WEIGHT * edge(lens, pose, b) + NEARER_WEIGHT * nearer + RIVAL_WEIGHT * rival + CUT_WEIGHT * cut + columnsCost(lens, pose, Math.max(da, db), input.base);
}

function pick(input: Input): Pose | null {
  const { heads: [a, b], later, flight, base, seats, boxes, lens, clear } = input;
  const mid: P2 = [(a[0] + b[0]) / 2, (a[2] + b[2]) / 2];
  const len = Math.hypot(b[0] - a[0], b[2] - a[2]) || 1;
  const [nx, nz] = [-(b[2] - a[2]) / len, (b[0] - a[0]) / len];
  const halfView = Math.tan((lens.fovDeg * Math.PI) / 360) * (lens.width / lens.height) * ((lens.safe.r - lens.safe.l) / lens.width);
  const across = Math.max(DW_MID_M, (len / 2 + 0.6) / halfView);
  const midFlight = flight[Math.floor(flight.length / 2)];
  const aims: P2[] = [[(mid[0] + midFlight[0]) / 2, (mid[1] + midFlight[2]) / 2], mid, [midFlight[0], midFlight[2]], [(midFlight[0] + b[0]) / 2, (midFlight[2] + b[2]) / 2]];
  const must = [a, b, ...later];
  const floor = floorOf(base + 0.1);
  const open = atriumOpening(floor);
  const exit = floor > 0 ? shaftExit(floor) : null;
  const spots: P2[] = [];
  for (const side of [1, -1]) for (const w of SWINGS) for (const k of REACH) {
    const [sx, sz] = [nx * side, nz * side];
    spots.push([mid[0] + (sx * Math.cos(w) - sz * Math.sin(w)) * across * k, mid[1] + (sx * Math.sin(w) + sz * Math.cos(w)) * across * k]);
  }
  for (const h of [a, b]) for (const r of RINGS_M) for (let i = 0; i < BEARINGS; i++) spots.push([h[0] + Math.sin((i / BEARINGS) * 2 * Math.PI) * r, h[2] + Math.cos((i / BEARINGS) * 2 * Math.PI) * r]);
  const best = (requireLater: boolean, dressing: boolean, whole = false): Pose | null => {
    let found: { pose: Pose; c: number } | null = null;
    for (const [x, z] of spots) {
      if (Math.abs(x) > OFFICE.width / 2 - INSET_M || Math.abs(z) > OFFICE.depth / 2 - INSET_M || blockedAt(x, z, boxes, 0.4) || (open && rectContains(open, x, z, VOID_M)) || (exit && Math.hypot(x - exit[0], z - exit[2]) < FROM_SHAFT_M)) continue;
      // The way to a frame comes along the floor at eye level (intro/tour.ts): the spot is clear down there too.
      if (!clear([x, base + GLIDE_EYE_M, z])) continue;
      for (const eye of EYES) {
        const position: Vec3 = [x, base + eye, z];
        if (!clear(position) || headHidden(position, a) || headHidden(position, b)) continue;
        for (const [ax, az] of aims) {
          const pose: Pose = { position, target: [ax, base + LOOK_M, az] };
          if (trackBlocked(pose, ax, az)) continue;
          if (!(requireLater ? must : [a, b]).every((h) => framesHead(lens, pose, h))) continue;
          if (whole && (!input.faces(position) || edge(lens, pose, b) > WHOLE_EDGE)) continue;
          const c = cost(input, pose);
          if (c === Infinity || (found && c >= found.c)) continue;
          if (!foregroundClear(pose, boxes, lens, seats, base, dressing)) continue;
          found = { pose, c };
        }
      }
    }
    return found?.pose ?? null;
  };
  // First with the receiver turned to the lens and well inside the picture.
  return best(true, true, true) ?? best(false, true, true) ?? best(true, true) ?? best(false, true) ?? best(true, false) ?? best(false, false);
}

const memo = new WeakMap<object, Map<string, Pose | null>>();

/** The frame for the packet `from` is sending `to` in state `s` (its flight under way); null when it has no packet to film, or no spot holds it. */
export function packetFrame(s: AppState, from: Person, to: Person, boxes: Box[], lens: Lens, clear: (p: Vec3) => boolean): Pose | null {
  const packet = missionHandoffsOf(s).find((p) => p.link.from === from.id && p.link.to === to.id);
  const route = packet ? routeOf(s, packet) : null;
  if (!route || route.shaft) return null;
  const people = peopleOf(s);
  let byKey = memo.get(people);
  if (!byKey) { byKey = new Map(); memo.set(people, byKey); }
  const key = `${from.id}|${to.id}|${s.missionId}|${s.tMs}|${lens.width}x${lens.height}|${lens.fovDeg}`;
  const hit = byKey.get(key);
  if (hit !== undefined) return hit;
  const [ha, hb] = [liveAnchor(s, from).head, liveAnchor(s, to).head];
  const floor = floorOf(hb[1]);
  const later = AHEAD_MS.flatMap((dt) => [liveAnchor({ ...s, tMs: s.tMs + dt }, from).head, liveAnchor({ ...s, tMs: s.tMs + dt }, to).head]);
  const others = people.filter((p) => p.id !== from.id && p.id !== to.id).map((p) => liveAnchor(s, p)).filter((q) => q.floor === floor).map((q) => q.head);
  const seat = (p: Person): P2 => [p.workstation.position[0], p.workstation.position[2]];
  const pose = pick({ heads: [ha, hb], later, flight: flightOf(route), base: floorY(floor), seats: [seat(from), seat(to)], others, boxes, lens, clear, faces: (p) => Math.abs(localYawTo(to, p)) < FACE_RAD, hidden: (q) => workHidden(q, to) });
  byKey.set(key, pose);
  return pose;
}
