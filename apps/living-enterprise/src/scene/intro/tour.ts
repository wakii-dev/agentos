/**
 * The intro tour as a data-driven shot list (owner 2026-11-08: "intro vào phải wow từ cái nhìn đầu tiên,
 * dạo cty các góc cinematic, sẵn demo công việc flow chạy như nào luôn"). One plan per playing of the
 * intro, from the store's state and the selected mission:
 *
 *   tower → entry (outside to the lobby, no cut) → [rise up the atrium] → glide at eye level through the
 *   floor where the work starts → the mission's own moments (story.ts: the work arriving, passing between
 *   colleagues, the approver deciding, the flow going on, the result) → pull back out of the front to all
 *   floors at work → push in and settle on the overview, where the orbit rig takes over at rest.
 *
 * Every shot's subject comes from the mission's events and the people on the floor, framed by the follow
 * camera's own shots (followCamera.ts: handoffShot, approvalShot, teamShot) for the state the store will
 * be in at that mission time. The mission runs on the store's clock at the tour's speed (the walking
 * speed, DEFAULT_SPEED): the plan says when the attract loop starts it and, as the presentation does,
 * where it is moved forward to reach a moment (`cues`, forward only, placed mid-way between two shots).
 * Nothing is drawn that the store does not hold. The camera is one C2 track (spline.ts) through the
 * shots' keys and the clear ways between them (routes.ts).
 */
import type { Mission, Vec3 } from "@/domain/types";
import { floorOf, floorY, type FloorIndex, type FloorRect } from "@/engine/levels";
import type { AppState } from "@/engine/store";
import type { Pose } from "../anchors";
import type { P2 } from "../floorplan";
import { HALF_D, HALF_W } from "../building/plan";
import { obstaclesOn } from "../cameraShots";
import { approvalShot, foregroundClear, handoffShot, teamShot } from "../followCamera";
import { findPerson, isHuman, type Person } from "../people";
import { ENTRANCE_T, EXTERIOR_KEYS, EYE_M, LOBBY_AIM, LOBBY_EYE, OVERVIEW_KEY, PASS_M, SECTION_KEY, shaftAt, shaftExit, type CamKey } from "../introPath";
import { cameraBlocked, tallRects } from "./clearance";
import { stateAt, tourLens, worldOf } from "./moments";
import { packetFrame } from "./packetFrame";
import { insidePlate, segmentClear, transitVia, type Space } from "./routes";
import { glideCorners, towardPeople } from "./glide";
import { buildTrack, type Track } from "./spline";
import { storyOf, type StoryBeat, type StoryKind } from "./story";
import { calmAim, covered, dense, dodged, INDOOR_M_PER_S, dirOf, dist, lerp3, moveSeconds, pathLen, slerpDir, timeShare, turnOf, TURN_RAD_PER_S, unit, wayKeys } from "./ways";

export type Beat = "tower" | "entry" | "rise" | "glide" | StoryKind | "pullback" | "section" | "overview";

export interface Shot {
  beat: Beat;
  start: number;
  end: number;
  fov: number;
  from: Pose;
  to: Pose;
  /** Who the shot is about (ids from the mission's events); empty for the architecture shots. */
  people: string[];
  /** The mission moment it is about (mission ms), or null. */
  at: number | null;
}

/** On the mission clock: the attract loop starts the selected mission, or the clock is moved forward to `tMs`. */
export interface MissionCue { at: number; kind: "start" | "seek"; tMs: number }

export type CaptionId = "entry" | "glide" | "arrival" | "approval" | "result";
export interface TourCaption { id: CaptionId; from: number; to: number; people: string[] }

export interface TourPlan {
  duration: number;
  missionId: string | null;
  /** Mission ms per real ms while the tour plays. */
  speed: number;
  shots: Shot[];
  cues: MissionCue[];
  captions: TourCaption[];
  keys: CamKey[];
  pos: Track;
  tgt: Track;
  fov: Track;
  /** Planned mission time at tour second `t` (null before the mission starts, or with no mission). */
  missionAt(t: number): number | null;
  beatAt(t: number): Beat;
}

export interface TourInput {
  state: AppState;
  /** The mission the tour films; null films the building only (Live Mode, no mission). */
  mission: Mission | null;
  speed: number;
  view: { width: number; height: number };
}

/** The tour stays inside this many seconds; optional moments are left out until it does. */
export const TOUR_MAX_S = 50;
/** Then, if it must, the moves between the shots are sped up by these factors in turn (at most 40 % quicker; never the shots). */
const HURRY = [1.1, 1.2, 1.3, 1.4] as const;
const TOWER_END = EXTERIOR_KEYS[1].t;
/** Mean pace of the move from the lobby to the first frame (up the atrium, then the glide at eye level), and its bounds. */
const GLIDE_M_PER_S = 3.6;
const INTERIOR_S: [number, number] = [5.0, 9.6];
const TRANSIT_S: [number, number] = [1.4, 6.5];
/** Outside the building the camera may move faster (nothing close to it): m/s on the way out and back in. */
const OUTDOOR_M_PER_S = 11;
const PULLBACK_S: [number, number] = [3.0, 8.5];
const SECTION_HOLD_S = 1.0;
/** At least this long between two captions. */
const CAPTION_GAP_S = 0.3;
const PUSH_IN_S: [number, number] = [3.0, 5.0];
/** A moment reached at most this late (real s) is caught by a slower transit; later than that, the clock is moved on. */
const ABSORB_S = 1.2;
/** A moment that has already passed by more than this (mission ms) when its shot opens is late. */
const LATE_MS = 2500;
const LENS: Record<StoryKind, number> = { arrival: 46, handoff: 46, approval: 44, continue: 46, result: 46 };
const GLIDE_FOV = 54;
/** The share of the glide's way from which its view turns onto the first frame: never later than the second, earlier for a larger turn, never earlier than the first. */
const END_BLEND: [number, number] = [0.35, 0.62];
/** With no mission to film, the glide heads for the first of these plan points that is clear. */
const GLIDE_ENDS: readonly (readonly [number, number])[] = [[0, 2.5], [-6, 2.5], [6, 2.5], [0, 4.2], [0, 8.5]];
/** A slow push within a shot: this share of the way to the target, at most this far. */
const DOLLY_SHARE = 0.06;
const DOLLY_MAX_M = 0.5;
/**
 * Rising out of the lobby the camera looks back across the floors towards this plan point (x, z). final-fix review (intro 02,
 * the lobby): towards (-2, -8), from the entrance's centre line, the stair's two flights took 46–48 % of the frame's width. Towards
 * (5.2, -8) the lounge island filled the lower right as the camera moved in. Grid search on the planned track (key x aim x lens x this
 * point), scored on the low furniture in the lower picture 0, 0.4 and 0.8 s after the entry, stair and lift bands at the edges
 * (intro/tour.test "the lobby beat keeps the stair at the side"): this keeps the island at the frame's lower right edge for the longest.
 */
const LOOK_BACK: readonly [number, number] = [-0.3, -8];
/** With the work on the ground floor the glide starts here (plan x, z): right of the stair's foot, the way on clear of its flight. */
const GROUND_GLIDE: readonly [number, number] = [0.4, 10.2];
/** In the lobby the view keeps the arrival frame's down-look (slope, introPath LOBBY_*), lifting to level over this rise (m above the lobby's eye). */
const LOBBY_SLOPE = (LOBBY_EYE[1] - LOBBY_AIM[1]) / Math.hypot(LOBBY_EYE[0] - LOBBY_AIM[0], LOBBY_EYE[2] - LOBBY_AIM[2]);
const LOBBY_LIFT_M: [number, number] = [0.4, 1.25];
/** The lobby's longer lens holds this long into the rise (s): widened at once, the stair's flights took a third of the frame. */
const LOBBY_LENS_S = 1.7;

const clamp = (v: number, [lo, hi]: readonly [number, number]) => Math.max(lo, Math.min(hi, v));
const floorOfPose = (p: Pose): FloorIndex => floorOf(p.position[1]);
const smooth = (a: number, b: number, x: number) => { const u = Math.max(0, Math.min(1, (x - a) / (b - a))); return u * u * (3 - 2 * u); };

/** Planning keeps the camera this much further from things than the clearance test asks (the track rounds what the plan draws)… */
const PLAN_MARGIN_M = 0.25;
/** …and this much further from people: a corridor of about a metre round a body, so the way bends round someone early and wide, never brushes past. */
const PEOPLE_CORRIDOR_M = 0.55;
const tallMemo = new WeakMap<readonly object[], Map<number, FloorRect[]>>();
/** Where the camera may be at a moment: clear of the furniture and of the people where they are then. */
function clearAt(s: AppState, m: Mission | null, tMs: number, corridor = PEOPLE_CORRIDOR_M): Space {
  const world = worldOf(m ? stateAt(s, m, tMs) : s);
  return {
    clear: (p) => cameraBlocked(p, world, PLAN_MARGIN_M, corridor) === null,
    tall: (floor, spare) => {
      const boxes = world.tall(floor);
      let bySpare = tallMemo.get(boxes);
      if (!bySpare) { bySpare = new Map(); tallMemo.set(boxes, bySpare); }
      let rects = bySpare.get(spare);
      if (!rects) { rects = tallRects(world, floor, spare); bySpare.set(spare, rects); }
      return rects;
    },
  };
}

/** How far from people the way bends where the floor allows: a head stays about 2 m from the lens (with clearance HEAD_CLEAR_M), out of the near plane's distortion. */
const NEAR_PLANE_CORRIDORS_M = [1.35, 0.95];
/** The mission ms ahead of the first moment the glide covers (at the tour's speed), sampled: someone walking the floor meanwhile is clear of the way too. */
const GLIDE_SPAN_MS = Array.from({ length: 14 }, (_, i) => i * 2000);
/** Where the camera may be over the glide up to mission time `tMs`: clear of the furniture and of the people wherever they are in that span. */
function clearDuring(s: AppState, m: Mission | null, tMs: number, corridor = PEOPLE_CORRIDOR_M): Space {
  const last = clearAt(s, m, tMs, corridor);
  if (!m) return last;
  const earlier = GLIDE_SPAN_MS.slice(1).filter((dt) => tMs - dt > 0).map((dt) => clearAt(s, m, tMs - dt, corridor));
  return { tall: last.tall, clear: (p) => last.clear(p) && earlier.every((e) => e.clear(p)) };
}

/**
 * The follow camera's frame for a story moment, for the state at its moment. A handoff between floors is
 * framed at the end on the floor the camera is on (`here`), so the tour does not cross the building for
 * it; with no floor yet, at the sender's, where the work starts.
 */
function poseOf(s: AppState, m: Mission, b: StoryBeat, width: number, height: number, here: FloorIndex | null): Pose | null {
  const lens = tourLens(width, height, LENS[b.kind]);
  const find = (id: string | undefined): Person | undefined => findPerson(s, id);
  const [a, c] = b.people.map(find);
  if (!a) return null;
  if (b.kind === "approval") {
    const at = stateAt(s, m, b.at - 1);
    return approvalShot(at, a, c, 0, obstaclesOn(at, floorOf((c ?? a).workstation.position[1] ?? 0)), lens);
  }
  // A handoff is framed with its packet on its way (both ends and the route in the lens).
  const at = stateAt(s, m, b.kind === "result" ? b.from : b.at + 2000);
  const fa = floorOf(a.workstation.position[1] ?? 0);
  if (!c) return teamShot(at, a, obstaclesOn(at, fa), lens);
  const fc = floorOf(c.workstation.position[1] ?? 0);
  if (fa !== fc) {
    const end = here === fc ? c : a;
    return teamShot(at, end, obstaclesOn(at, end === c ? fc : fa), lens);
  }
  // Work on its way: the frame is about the packet between the two (intro/packetFrame.ts); the result is about its people.
  const boxes = obstaclesOn(at, fa);
  const film = b.kind !== "result" && !isHuman(a) ? packetFrame(at, a, c, boxes, lens, clearAt(s, m, b.at).clear) : null;
  return film ?? handoffShot(a, c, boxes, lens, at, false);
}

/** The glide looks at the height of a seated person's head this far along its way (m). */
const SEATED_HEAD_M = 1.25;
const LOOK_AHEAD_M = 9;
/** How far the glide's view turns from the way ahead towards the people it passes. */
const PASSING_LOOK = 0.5;
/**
 * A slow push towards the target inside a shot, when the way is clear and the frame it ends on keeps the clear foreground
 * the shot was chosen with (`keeps`): a push of half a metre brought a desk into the lower third of a two-shot.
 */
function dolly(p: Pose, { clear }: Space, keeps: (q: Pose) => boolean = () => true): Pose {
  const d = dist(p.position, p.target);
  const step = Math.min(DOLLY_MAX_M, d * DOLLY_SHARE);
  const to = lerp3(p.position, p.target, step / (d || 1));
  const pushed: Pose = { position: to, target: p.target };
  return segmentClear(p.position, to, clear) && keeps(pushed) ? pushed : p;
}

/** The test a story shot's frame keeps through its push: nothing low close in the lower third (followCamera.foregroundClear). */
function keepsForeground(s: AppState, m: Mission, b: StoryBeat, view: { width: number; height: number }): (q: Pose) => boolean {
  const seats = b.people.map((id) => findPerson(s, id)).filter((q): q is Person => !!q).map((q): P2 => [q.workstation.position[0], q.workstation.position[2]]);
  const lens = tourLens(view.width, view.height, LENS[b.kind]);
  return (q) => {
    const f = floorOfPose(q);
    return foregroundClear(q, obstaclesOn(stateAt(s, m, b.at), f), lens, seats, floorY(f));
  };
}

/** Within this far of the building's floor plate the camera keeps the indoor pace (through a pane of the front wall, at walking speed). */
const FACADE_M = 3.6;
const nearPlate = (p: Vec3) => Math.abs(p[0]) < HALF_W + FACADE_M && Math.abs(p[2]) < HALF_D + FACADE_M && p[1] > -0.5 && p[1] < floorY(3);
/** Seconds per metre on a way into or out of the building: the indoor pace in and near it, faster outside. */
const outdoorPace = (p: Vec3, q: Vec3) => (nearPlate(p) && nearPlate(q) ? 1 / INDOOR_M_PER_S : 1 / OUTDOOR_M_PER_S);

/** How long a move into or out of the building takes at those paces. */
function outSeconds(a: Vec3, via: readonly Vec3[], b: Vec3, range: readonly [number, number]): number {
  const pts = [a, ...via, b];
  let s = 0;
  for (let i = 1; i < pts.length; i++) s += dist(pts[i - 1], pts[i]) * outdoorPace(pts[i - 1], pts[i]);
  return clamp(s, range);
}

const key = (t: number, p: Pose, fov: number, rest = false): CamKey => ({ t, pos: p.position, tgt: p.target, fov, rest });
/** A shot's two keys: a straight, steady push from `from` to `to` over the shot (the track's velocity there is the push's). */
function shotKeys(start: number, end: number, from: Pose, to: Pose, fov: number, restAtEnd = false): [CamKey, CamKey] {
  const d = end - start;
  const vel: Vec3 = [(to.position[0] - from.position[0]) / d, (to.position[1] - from.position[1]) / d, (to.position[2] - from.position[2]) / d];
  return [{ ...key(start, from, fov), vel }, { ...key(end, to, fov, restAtEnd), vel: restAtEnd ? undefined : vel }];
}

interface Built { keys: CamKey[]; shots: Shot[]; cues: MissionCue[]; captions: TourCaption[]; duration: number; late: StoryBeat[] }

function build(input: TourInput, beats: StoryBeat[], hurry = 1): Built {
  const { state: s, mission: m, speed, view } = input;
  const rate = speed * 1000;
  const keys: CamKey[] = [...EXTERIOR_KEYS];
  const shots: Shot[] = [];
  const cues: MissionCue[] = [];
  const captions: TourCaption[] = [];
  const late: StoryBeat[] = [];
  const ext = EXTERIOR_KEYS;
  const entrance = ext[ext.length - 1];
  shots.push({ beat: "tower", start: 0, end: TOWER_END, fov: ext[0].fov, from: { position: ext[0].pos, target: ext[0].tgt }, to: { position: ext[1].pos, target: ext[1].tgt }, people: [], at: null });
  shots.push({ beat: "entry", start: TOWER_END, end: ENTRANCE_T, fov: entrance.fov, from: { position: ext[1].pos, target: ext[1].tgt }, to: { position: entrance.pos, target: entrance.tgt }, people: [], at: null });
  captions.push({ id: "entry", from: TOWER_END + 0.3, to: ENTRANCE_T + 0.6, people: [] });

  let here: FloorIndex | null = null;
  const poses = m ? beats.map((b) => { const p = poseOf(s, m, b, view.width, view.height, here); if (p) here = floorOfPose(p); return p; }) : [];
  const story = beats.map((b, i) => ({ b, pose: poses[i] })).filter((x): x is { b: StoryBeat; pose: Pose } => !!x.pose);
  const first = story[0];
  const firstFloor: FloorIndex = first ? floorOfPose(first.pose) : 0;
  const clearEarly = clearDuring(s, m, first?.b.from ?? 0);

  // One move from the lobby to the first moment's frame: up the atrium column to the floor where the work starts,
  // out over its balustrade, then a glide at eye level along the floor's aisles past the people at work, rising
  // only at the end into the frame (with no mission: on into the floor, wherever is clear).
  const F = firstFloor;
  const onFloor = (y: number): Vec3 => [0, floorY(F) + y, 0];
  const lookBack = (p: Vec3): Vec3 => {
    const flat = Math.hypot(LOOK_BACK[0] - p[0], LOOK_BACK[1] - p[2]);
    const up = smooth(LOBBY_EYE[1] + LOBBY_LIFT_M[0], LOBBY_EYE[1] + LOBBY_LIFT_M[1], p[1]);
    return unit([LOOK_BACK[0] - p[0], 0.3 * up - LOBBY_SLOPE * flat * (1 - up), LOOK_BACK[1] - p[2]]);
  };
  // A crane up in one arc: forward and up out of the lobby into the column, up it, easing back towards the exit at the top.
  const topY = floorY(F) + PASS_M + 0.1;
  const [rx, , rz] = shaftAt(0);
  const rise: Vec3[] = F > 0 ? [
    [rx, entrance.pos[1] + 0.6, entrance.pos[2] + (rz - entrance.pos[2]) * 0.35],
    // Level by here, before the slab line, where a look down would have the centre of the frame on the slab's edge.
    [rx, entrance.pos[1] + LOBBY_LIFT_M[1] + 0.05, entrance.pos[2] + (rz - entrance.pos[2]) * 0.62],
    [rx, (entrance.pos[1] + topY) / 2, rz + 0.5],
    [rx, topY, rz - 0.3],
    shaftExit(F),
  ] : [];
  const glideFrom: Vec3 = F > 0 ? shaftExit(F) : [GROUND_GLIDE[0], floorY(0) + EYE_M, GROUND_GLIDE[1]];
  const wander = GLIDE_ENDS.map(([x, z]): Vec3 => [x, onFloor(EYE_M)[1], z]).find((p) => clearEarly.clear(p)) ?? glideFrom;
  const glideEnd: Pose = first ? first.pose : { position: wander, target: [wander[0] * 0.5, floorY(F) + 1.2, wander[2] - 10] };
  // The people on the floor as the glide passes them (where they are when the work starts).
  const heads = worldOf(m && first ? stateAt(s, m, first.b.from) : s).people(F).map((q) => q.head);
  // Along the floor's aisles past the people at work, then on into the first frame.
  const corners = glideCorners(F, glideFrom, glideEnd.position, heads, clearEarly, clearDuring(s, m, first?.b.from ?? 0, NEAR_PLANE_CORRIDORS_M[1]).clear);
  // Eye level along the floor: eased down from the balustrade over the first metres, up into the frame over the last.
  const floorPts = dodged(dense(glideFrom, corners, glideEnd.position), clearEarly.clear, ...NEAR_PLANE_CORRIDORS_M.map((c) => clearDuring(s, m, first?.b.from ?? 0, c).clear));
  const floorLen = pathLen([glideFrom, ...floorPts, glideEnd.position]);
  let run = 0;
  const glidePts = floorPts.map((p, i): Vec3 => {
    run += dist(i ? floorPts[i - 1] : glideFrom, p);
    const up = smooth(1.5, 5.5, run);
    const down = smooth(floorLen - 4.5, floorLen, run);
    const y = (glideFrom[1] * (1 - up) + onFloor(EYE_M)[1] * up) * (1 - down) + glideEnd.position[1] * down;
    return [p[0], y, p[2]];
  });
  const via = F > 0 ? [...rise, ...glidePts] : [glideFrom, ...glidePts];
  const total = pathLen([entrance.pos, ...via, glideEnd.position]);
  const exitShare = F > 0 ? pathLen([entrance.pos, ...rise]) / total : 0;
  const moveEnd = ENTRANCE_T + clamp(total / GLIDE_M_PER_S / hurry, INTERIOR_S);
  const firstKey = key(moveEnd, glideEnd, first ? LENS[first.b.kind] : GLIDE_FOV);
  const endDir = dirOf(firstKey);
  // The view turns onto the first frame over the end of the glide, starting early enough for the turn to stay a calm
  // pan (its peak 1.5 times its mean under the ease): from the way's own heading on the last leg to the frame's aim.
  const lastLeg = unit([glideEnd.position[0] - (glidePts[glidePts.length - 1] ?? glideFrom)[0], 0, glideEnd.position[2] - (glidePts[glidePts.length - 1] ?? glideFrom)[2]]);
  const endTurn = Math.acos(Math.max(-1, Math.min(1, lastLeg[0] * endDir[0] + lastLeg[2] * endDir[2])));
  const turnFrom = covered(Math.max(0, 1 - (1.5 * endTurn) / TURN_RAD_PER_S / Math.max(1e-3, moveEnd - ENTRANCE_T)), "in-out");
  const endBlend = Math.max(END_BLEND[0], Math.min(END_BLEND[1], turnFrom));
  const interior = wayKeys(entrance, firstKey, via, "in-out", (share, p, next) => {
    // Rising: looking back across the floors. On the floor: along the way at head height, turned towards the
    // people it passes (owner brief: "past real people and digital workers"), then on to the first subject.
    // Level along the way, the eyes on the heads of the people at their desks a few metres on (not on the floor just ahead).
    const flat = unit([next[0] - p[0], 0, next[2] - p[2]]);
    const ahead = unit([flat[0], (floorY(F) + SEATED_HEAD_M - p[1]) / LOOK_AHEAD_M, flat[2]]);
    const near = towardPeople(p, ahead, heads);
    const onFloor = near ? slerpDir(ahead, near, PASSING_LOOK) : ahead;
    const along = share <= exitShare ? lookBack(p) : slerpDir(lookBack(p), onFloor, smooth(exitShare, exitShare + 0.3, share));
    return slerpDir(along, endDir, smooth(endBlend, 1, share));
  }).map((k) => ({ ...k, fov: Math.max(k.fov, k.t > ENTRANCE_T + LOBBY_LENS_S && k.t < moveEnd - 1.2 ? GLIDE_FOV : k.fov) }));
  keys.push(...interior);
  if (!first) keys.push(firstKey);
  const exitKey = F > 0 ? interior.find((k) => dist(k.pos, shaftExit(F)) < 1e-6) : undefined;
  const exitT = F > 0 ? exitKey?.t ?? ENTRANCE_T + (moveEnd - ENTRANCE_T) * timeShare(exitShare, "in-out") : ENTRANCE_T;
  if (F > 0) shots.push({ beat: "rise", start: ENTRANCE_T, end: exitT, fov: GLIDE_FOV, from: { position: entrance.pos, target: entrance.tgt }, to: { position: glideFrom, target: lerp3(glideFrom, [LOOK_BACK[0], glideFrom[1], LOOK_BACK[1]], 0.5) }, people: [], at: null });
  shots.push({ beat: "glide", start: exitT, end: moveEnd, fov: GLIDE_FOV, from: { position: glideFrom, target: glideFrom }, to: glideEnd, people: [], at: null });
  // A beat after the entry's caption has gone, even when the glide starts on the ground floor.
  const glideCaption = Math.max(exitT + 0.4, captions[0].to + CAPTION_GAP_S);
  if (moveEnd - 0.2 - glideCaption > 1.5) captions.push({ id: "glide", from: glideCaption, to: moveEnd - 0.2, people: [] });
  let last: CamKey = firstKey;

  // The mission's moments, each reached on the mission clock: first the timing (a moment reached late takes the time
  // from the shot before it, down to that shot's own moment), then the keys.
  let missionAt0: number | null = null;
  const plannedAt = (t: number): number | null => {
    if (missionAt0 === null || t < missionAt0) return null;
    let mt = (t - missionAt0) * rate;
    for (const c of cues) if (c.kind === "seek" && c.at <= t) mt = c.tMs + (t - c.at) * rate;
    return mt;
  };
  interface Timed { b: StoryBeat; pose: Pose; to: Pose; via: Vec3[]; start: number; end: number; min: number }
  const timed: Timed[] = [];
  let cursor = last.t;
  story.forEach(({ b, pose }, i) => {
    let start = cursor;
    let via: Vec3[] = [];
    if (i > 0) {
      // The way on starts where the shot before ended its push.
      const prev = timed[i - 1];
      const here = clearAt(s, m, b.from);
      via = dodged(dense(prev.to.position, transitVia(prev.to.position, pose.position, here), pose.position), here.clear, ...NEAR_PLANE_CORRIDORS_M.map((c) => clearAt(s, m, b.from, c).clear));
      const turn = turnOf({ pos: prev.to.position, tgt: prev.to.target }, { pos: pose.position, tgt: pose.target });
      start = cursor + Math.max(TRANSIT_S[0], moveSeconds(pathLen([prev.to.position, ...via, pose.position]), turn, TRANSIT_S, hurry));
      const gap = (b.from - (plannedAt(start) ?? 0)) / rate;
      if (gap > ABSORB_S) {
        const mid = (prev.end + start) / 2;
        cues.push({ at: mid, kind: "seek", tMs: b.from - (start - mid) * rate });
      } else if (gap > 0) start += gap;
      else if (gap < 0) {
        const back = Math.min(-gap, prev.end - prev.min);
        prev.end -= back;
        start -= back;
        if ((plannedAt(start) ?? 0) - b.from > LATE_MS) late.push(b);
      }
    } else {
      // The attract loop starts the mission so that the first moment comes as its shot opens.
      missionAt0 = Math.max(0.3, start - b.from / rate);
      cues.push({ at: missionAt0, kind: "start", tMs: 0 });
      if (b.from - (plannedAt(start) ?? 0) > ABSORB_S * rate) {
        const at = ENTRANCE_T - 0.6;
        cues.push({ at, kind: "seek", tMs: b.from - (start - at) * rate });
      }
    }
    timed.push({ b, pose, to: dolly(pose, clearAt(s, m, b.at), m ? keepsForeground(s, m, b, view) : undefined), via, start, end: start + b.dwell, min: start + Math.min(b.dwell, b.minDwell) });
    cursor = start + b.dwell;
  });
  timed.forEach(({ b, pose, to, via, start, end }, i) => {
    // The decision and the result are held still: the camera comes to rest on them.
    const [k0, k1] = shotKeys(start, end, pose, to, LENS[b.kind], b.kind === "approval" || b.kind === "result");
    keys.push(...(i > 0 ? wayKeys(last, k0, via) : []), k0, k1);
    shots.push({ beat: b.kind, start, end, fov: LENS[b.kind], from: pose, to, people: b.people, at: b.at });
    if (b.kind === "arrival" || b.kind === "approval") captions.push({ id: b.kind, from: start, to: end, people: b.people });
    last = k1;
  });

  // Out of the front to all floors at work, then in again to the overview.
  const resultShot = shots.find((x) => x.beat === "result");
  const clearEnd = clearAt(s, m, resultShot?.at ?? 0);
  const prevPose = shots[shots.length - 1].to;
  const outVia = transitVia(prevPose.position, SECTION_KEY.pos, clearEnd);
  const sectionFrom = key(last.t + Math.max(PULLBACK_S[0], outSeconds(prevPose.position, outVia, SECTION_KEY.pos, PULLBACK_S) / hurry), { position: SECTION_KEY.pos, target: SECTION_KEY.tgt }, SECTION_KEY.fov);
  keys.push(...wayKeys(last, sectionFrom, outVia, "in-out", undefined, outdoorPace), sectionFrom);
  shots.push({ beat: "pullback", start: last.t, end: sectionFrom.t, fov: SECTION_KEY.fov, from: prevPose, to: { position: SECTION_KEY.pos, target: SECTION_KEY.tgt }, people: [], at: null });
  const drift: Vec3 = [SECTION_KEY.pos[0] + 1.2, SECTION_KEY.pos[1] + 0.3, SECTION_KEY.pos[2] - 1.6];
  const sectionTo = key(sectionFrom.t + SECTION_HOLD_S, { position: drift, target: SECTION_KEY.tgt }, SECTION_KEY.fov);
  keys.push(sectionTo);
  shots.push({ beat: "section", start: sectionFrom.t, end: sectionTo.t, fov: SECTION_KEY.fov, from: { position: SECTION_KEY.pos, target: SECTION_KEY.tgt }, to: { position: drift, target: SECTION_KEY.tgt }, people: [], at: null });
  const inVia = transitVia(drift, OVERVIEW_KEY.pos, clearEnd);
  const overview = key(sectionTo.t + Math.max(PUSH_IN_S[0], outSeconds(drift, inVia, OVERVIEW_KEY.pos, PUSH_IN_S) / hurry), { position: OVERVIEW_KEY.pos, target: OVERVIEW_KEY.tgt }, OVERVIEW_KEY.fov, true);
  keys.push(...wayKeys(sectionTo, overview, inVia, "in-out", undefined, outdoorPace), overview);
  shots.push({ beat: "overview", start: sectionTo.t, end: overview.t, fov: OVERVIEW_KEY.fov, from: { position: drift, target: SECTION_KEY.tgt }, to: { position: OVERVIEW_KEY.pos, target: OVERVIEW_KEY.tgt }, people: [], at: null });
  if (resultShot?.at != null && missionAt0 !== null) {
    const done = timeOfMission(resultShot.at, missionAt0, cues, rate) ?? resultShot.start;
    captions.push({ id: "result", from: done, to: sectionTo.t, people: resultShot.people });
  }
  return { keys, shots, cues, captions, duration: overview.t, late };
}

/** The tour second at which the planned mission clock reaches `tMs` (a seek that jumps over it reaches it there). */
function timeOfMission(tMs: number, at0: number, cues: readonly MissionCue[], rate: number): number | null {
  let base = at0;
  let from = 0;
  for (const c of cues) {
    if (c.kind !== "seek") continue;
    const reach = base + (tMs - from) / rate;
    if (reach <= c.at) return reach;
    if (c.tMs >= tMs) return c.at;
    base = c.at;
    from = c.tMs;
  }
  return base + (tMs - from) / rate;
}

/** Keys at least this far apart in time (only coincident ones are dropped: the way's points all stay). */
const MIN_KEY_GAP_S = 1e-3;
/** The fastest the view turns from one key of a way to the next (35°/s; the track's peak between keys is a little more). */
const AIM_RAD_PER_S = (35 * Math.PI) / 180;

export function planTour(input: TourInput): TourPlan {
  const { state: s, mission: m, speed } = input;
  let beats = m && s.mode === "demo" ? storyOf(m, (id) => findPerson(s, id), speed) : [];
  let built = build(input, beats);
  // Over budget, or a moment the clock cannot reach in time: leave the optional moments out, the least wanted first.
  for (;;) {
    const lateOptional = built.late.find((b) => b.optional);
    const over = built.duration > TOUR_MAX_S;
    const drop = lateOptional ?? (over ? beats.filter((b) => b.optional).sort((a, b) => b.rank - a.rank)[0] : undefined);
    if (!drop) break;
    beats = beats.filter((b) => b !== drop);
    built = build(input, beats);
  }
  // Still over with every optional moment out: the moves between the shots go a little quicker (never the shots themselves).
  for (const hurry of HURRY) {
    if (built.duration <= TOUR_MAX_S) break;
    const quicker = build(input, beats, hurry);
    if (quicker.late.length > built.late.length) break;
    built = quicker;
  }
  const shotTimes = new Set(built.shots.filter((x) => x.at !== null || x.beat === "section" || x.beat === "overview").flatMap((x) => [x.start, x.end]));
  const kept = built.keys.filter((k, i, arr) => i === 0 || k.t - arr[i - 1].t >= MIN_KEY_GAP_S || i === arr.length - 1);
  // The ways between the shots turn the view no faster than a calm pan; the shots' own frames and the opening keep theirs.
  const keys = calmAim(kept, AIM_RAD_PER_S, (k) => !!k.vel || !!k.rest || k.t <= ENTRANCE_T || shotTimes.has(k.t));
  // Heights and the lens never overshoot a key (no dip into a desk or a slab); a shot's aim and lens are still while its camera pushes.
  const still = (k: CamKey, n: number) => (k.vel ? new Array<number>(n).fill(0) : undefined);
  const pos = buildTrack(keys.map((k) => ({ t: k.t, v: k.pos, rest: k.rest, vel: k.vel })), ["free", "monotone", "free"]);
  const tgt = buildTrack(keys.map((k) => ({ t: k.t, v: k.tgt, rest: k.rest, vel: still(k, 3) })), ["free", "monotone", "free"]);
  const fov = buildTrack(keys.map((k) => ({ t: k.t, v: [k.fov], rest: k.rest, vel: still(k, 1) })), ["monotone"]);
  const start = built.cues.find((c) => c.kind === "start");
  const rate = speed * 1000;
  return {
    duration: built.duration,
    missionId: m && start ? m.id : null,
    speed,
    shots: built.shots,
    cues: built.cues.sort((a, b) => a.at - b.at),
    captions: built.captions,
    keys,
    pos,
    tgt,
    fov,
    missionAt(t) {
      if (!start || t < start.at) return null;
      let mt = (t - start.at) * rate;
      for (const c of built.cues) if (c.kind === "seek" && c.at <= t) mt = Math.max(mt, c.tMs + (t - c.at) * rate);
      return m ? Math.min(m.durationMs, mt) : mt;
    },
    beatAt(t) {
      // Between two shots the camera is on its way to the next: the beat is the last one begun.
      let beat: Beat = built.shots[0].beat;
      for (const x of built.shots) if (x.start <= t) beat = x.beat;
      return beat;
    },
  };
}

export { insidePlate };
