/**
 * A long handoff in the follow view has one focal person (reviews of look/follow: "no focal person", the colleagues small, the
 * large figures bystanders, about a third of the frame ceiling). The two-shot's spots ring the middle of the line, so across 15 m
 * they stand 7-12 m from anybody and desks full of bystanders stand nearer. Here the spots ring the receiver instead, at a digital
 * worker's mid distance or a little more, the view pitched down far enough that the ceiling stays a band, turned so the receiver
 * reads near the middle and the sender and the work's way in stay in frame behind them. Of those spots, the one on which no one
 * else on screen is drawn as large as the receiver. Pure. Null when no spot frames the receiver (the caller keeps the two-shot).
 */
import { OFFICE } from "@/engine/presets";
import type { AppState } from "@/engine/store";
import { DW_MID_M, localYawTo, trackBlocked, type Pose } from "./anchors";
import { columnAcross, framesHead, liveLens, screenOf, type Lens } from "./cameraShots";
import { packetAim, type PacketWas } from "./CameraRigPacket";
import { workHidden } from "./deskShot";
import { blockedAt, type Box } from "./floorplan";
import { liveAnchor } from "./liveAnchor";
import { travellingPacket } from "./packets/timeline";
import { findPerson, type Person } from "./people";
import { headHidden } from "./sightline";

type P3 = [number, number, number];
/** How far the spot stands from the receiver's head, in plan (m): from a digital worker's mid distance out. */
const RINGS_M = [DW_MID_M, 5, 5.6, 6.3, 7.1, 8, 9, 10];
const BEARINGS = 72;
/** How far the view looks down (degrees): the steepest first. At 15° and an eye of 2.9 m the ceiling's far line stands at 15 % of the frame. */
const PITCHES_DEG = [17, 19, 15.5];
/** How far off the receiver the view may turn to hold the far end and the way (degrees). */
const TURNS_DEG = [0, 5, -5, 10, -10, 15, -15, 20, -20, 25, -25, 30, -30];
/** Everyone else on screen stays this share smaller than the receiver. */
const FOCAL_MARGIN = 1.15;
const INSET_M = 0.9;
/** A head this far outside the frame still has a body in it (px): a figure cut at the edge is large too. */
const EDGE_PX = 110;
/** Costs, in metres of the receiver's distance. */
const RIVAL_COST = 30;
const CUT_COST = 18;
const BACK_COST = 9;
const COLUMN_COST = 7;
const CENTRE_WEIGHT = 7;
/** A composed frame holds its focal person within this share of the frame's width from its middle. */
const MIDDLE_SHARE = 0.27;
/** The aim's distance past the receiver along the view (m); and how far off a person's facing the camera still sees their face. */
const AIM_PAST_M = 2;
const FACE_RAD = (105 * Math.PI) / 180;
/** Bystanders within this of the lens, in the lower part of the frame, are cut by its bottom edge. */
const CUT_NEAR_M = 7;
const CUT_SHARE = 0.3;
/** A far figure closer than this to being as large as the receiver costs a little: fewer near-equal figures. */
const ALIKE_SHARE = 1.45;
const ALIKE_COST = 0.6;

export interface LongInput {
  /** Heads now: the sender's, the receiver's. */
  from: P3;
  to: P3;
  /** Where to keep in frame besides, if a spot allows: the two over the beat, the packet's route. */
  keep: readonly (readonly number[])[];
  route: readonly (readonly number[])[];
  /** Everyone else's head on the floor. */
  crowd: readonly (readonly number[])[];
  eye: number;
  base: number;
  boxes: Box[];
  lens: Lens;
  receiver: Person;
  /** Nothing in front of the people low in the picture (followCamera.foregroundClear): with the room's dressing too, or without. */
  clearForeground: (pose: Pose, dressing: boolean) => boolean;
}

/** What the people in frame cost a pose: anybody as large as the receiver above all. */
function crowdCost(pose: Pose, subjectM: number, { crowd, lens }: LongInput): { cost: number; rivals: number } {
  const [cx, cy, cz] = pose.position;
  let c = 0;
  let rivals = 0;
  for (const q of crowd) {
    const d = Math.hypot(q[0] - cx, q[1] - cy, q[2] - cz);
    if (d > subjectM * ALIKE_SHARE && d > CUT_NEAR_M) continue;
    const on = screenOf(lens, pose, q);
    if (!on || on[0] < -EDGE_PX || on[0] > lens.width + EDGE_PX || on[1] < 0 || on[1] > lens.height + EDGE_PX) continue;
    if (d < subjectM * FOCAL_MARGIN) { c += RIVAL_COST; rivals++; }
    else if (d <= CUT_NEAR_M && on[1] >= lens.height * (1 - CUT_SHARE)) c += CUT_COST;
    else c += ALIKE_COST;
  }
  return { cost: c, rivals };
}

/** Inside the stage's safe area: a far head's tag is nudged clear of the chrome (NameplateProjector), so it needs no room over it. */
function inSafe(lens: Lens, pose: Pose, p: readonly number[]): boolean {
  const at = screenOf(lens, pose, p);
  const { l, t, r, b } = lens.safe;
  return !!at && at[0] > l + 4 && at[0] < r - 4 && at[1] > t + 4 && at[1] < b - 4;
}

interface Spot { pose: Pose; cost: number; rivals: number; both: boolean; way: boolean; kept: boolean; centred: boolean; composed: boolean }

export function longHandoffShot(input: LongInput): Pose | null {
  const { from, to, keep, route, eye, base, boxes, lens, receiver, clearForeground } = input;
  const height = base + eye;
  const heads = [from, to];
  const spots: Spot[] = [];
  for (const r of RINGS_M) for (let i = 0; i < BEARINGS; i++) {
    const a = (i / BEARINGS) * 2 * Math.PI;
    const [x, z] = [to[0] + Math.sin(a) * r, to[2] + Math.cos(a) * r];
    if (Math.abs(x) > OFFICE.width / 2 - INSET_M || Math.abs(z) > OFFICE.depth / 2 - INSET_M || blockedAt(x, z, boxes, 0.4)) continue;
    const position: [number, number, number] = [x, height, z];
    if (headHidden(position, to) || trackBlocked({ position, target: [to[0], to[1], to[2]] }, to[0], to[2])) continue;
    const toYaw = Math.atan2(to[0] - x, to[2] - z);
    const subjectM = Math.hypot(to[0] - x, to[1] - height, to[2] - z);
    const face = Math.abs(localYawTo(receiver, position)) < FACE_RAD;
    const farSeen = !headHidden(position, from);
    // The aim sits on the view's line a little past the receiver: towards the work, whatever the turn.
    const reach = r + AIM_PAST_M;
    for (const pitch of PITCHES_DEG) for (const turn of TURNS_DEG) {
      const yaw = toYaw + (turn * Math.PI) / 180;
      const pose: Pose = { position, target: [x + Math.sin(yaw) * reach, height - reach * Math.tan((pitch * Math.PI) / 180), z + Math.cos(yaw) * reach] };
      if (!framesHead(lens, pose, to)) continue;
      const both = farSeen && inSafe(lens, pose, from);
      const way = route.every((q) => inSafe(lens, pose, q));
      const kept = keep.every((q) => inSafe(lens, pose, q));
      const sx = screenOf(lens, pose, to)?.[0] ?? 0;
      // The focal person reads as one: towards the middle of the picture, turned to the lens, their desk in view and not behind their own monitor.
      const centred = Math.abs(sx / lens.width - 0.5) < MIDDLE_SHARE;
      const composed = centred && face && !workHidden(pose, receiver);
      const people = crowdCost(pose, subjectM, input);
      const cost = subjectM - DW_MID_M + CENTRE_WEIGHT * Math.abs(sx / lens.width - 0.5) + (face ? 0 : BACK_COST)
        + (both && columnAcross(lens, pose, heads, base) ? COLUMN_COST : 0) + people.cost;
      spots.push({ pose, cost, rivals: people.rivals, both, way, kept, centred, composed });
    }
  }
  spots.sort((p, q) => p.cost - q.cost);
  // The one focal person and the far end first; then what the frame can give up, the least wanted first (the lean follows the way over a beat).
  const wants: ((q: Spot) => boolean)[] = [
    (q) => q.composed && q.both && q.way && q.kept && !q.rivals,
    (q) => q.composed && q.both && !q.rivals,
    (q) => q.centred && q.both && !q.rivals,
    (q) => q.both && q.way && q.kept && !q.rivals,
    (q) => q.both && q.way && !q.rivals,
    (q) => q.both && !q.rivals,
    (q) => q.both && q.way && q.kept,
    (q) => q.both && q.way,
    (q) => q.both,
    (q) => q.way && !q.rivals,
    () => true,
  ];
  for (const dressing of [true, false]) for (const want of wants) {
    const hit = spots.find((q) => want(q) && clearForeground(q.pose, dressing));
    if (hit) return hit.pose;
  }
  return spots[0]?.pose ?? null;
}

/**
 * The rig's lean towards the packet (CameraRigPacket.packetAim) with the shot's own down-look kept: the packet flies higher than the
 * aim, and a lean that followed it lifted the view by up to 6°, a third of the frame ceiling where the shot planned a sixth. If the
 * kept down-look loses a head the lean falls back towards the shot's own aim.
 */
function levelLean(shot: Pose, leaning: Pose, heads: readonly (readonly number[])[], lens: Lens, out: Pose): void {
  const [x, y, z] = shot.position;
  const slope = (y - shot.target[1]) / (Math.hypot(shot.target[0] - x, shot.target[2] - z) || 1);
  out.position = shot.position;
  for (const k of [1, 0.6, 0.3, 0]) {
    const [tx, tz] = [shot.target[0] + (leaning.target[0] - shot.target[0]) * k, shot.target[2] + (leaning.target[2] - shot.target[2]) * k];
    out.target[0] = tx;
    out.target[1] = y - Math.hypot(tx - x, tz - z) * slope;
    out.target[2] = tz;
    if (heads.every((h) => inSafe(lens, out, h))) return;
  }
}

/** A follow move's peak speed under the rig's spring is about 0.74 x its length / its smooth time; the longest moves slow to keep under this (m/s). */
const FOLLOW_PEAK_M_PER_S = 20;
/** How long the rig's spring takes over a follow move of this length (s): the operator's usual pace, a little slower across the whole floor. */
export function followSmoothTime(moveM: number, usual: number): number {
  return Math.max(usual, (0.74 * moveM) / FOLLOW_PEAK_M_PER_S);
}

const _lean: Pose = { position: [0, 0, 0], target: [0, 0, 0] };

/** The rig's aim while a packet travels (CameraRig.tsx): the lean, level. False when there is nothing to lean towards. */
export function travellingAim(s: AppState, shot: Pose, dt: number, was: { current: PacketWas | null }, out: Pose, lens: Lens = liveLens(s)): boolean {
  if (!packetAim(s, shot, dt, was, _lean, lens)) return false;
  const p = travellingPacket(s);
  const [a, b] = [findPerson(s, p?.link.from), findPerson(s, p?.link.to)];
  levelLean(shot, _lean, a && b ? [liveAnchor(s, a).head, liveAnchor(s, b).head] : [], lens, out);
  return true;
}
