/**
 * The "follow the workflow" camera (preset `follow-workflow`, owner 2026-11-07): while a mission
 * plays the rig stays on the work. The current step's worker in a medium shot that keeps their pod
 * lead in frame when the two sit close; on a handoff it pulls back to hold both ends while the work
 * packet travels (CameraRig leans the aim towards the packet, a little ahead of it), then settles on
 * the receiver when it docks; at an approval gate it frames the approver with room on the card's
 * side; when the mission completes it rises to a wide shot of the whole floor for the Value Reveal.
 * If the command slice's `store.commission` is mobilizing, it sweeps the named workers, one beat each.
 *
 * Pure except for the mobilizing clock: `followKey(state, now)` names the shot, `followShot` places it.
 */
import { floorOf, floorY } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { selectMission, type AppState, type Commission } from "@/engine/store";
import { localYawTo, trackBlocked, workPose, workerAnchor, type Pose } from "./anchors";
import { closeupOf, framesHead, isAway, liveLens, obstaclesOn, type Lens } from "./cameraShots";
import { poseNow } from "./encounters";
import { blockedAt, type Box, type P2 } from "./floorplan";
import { findPerson, isHuman, type Person } from "./people";
import { headHidden } from "./sightline";
import { liveAnchor } from "./liveAnchor";
import { missionHandoffsOf, travellingPacket } from "./packets/timeline";
import { routeOf } from "./packets/where";

/** Above the front of the floor, looking back over all five pods: the Value Reveal plays over this. */
export const WIDE_SHOT: Pose = { position: [0, 23, 34], target: [0, 0.4, -4] };
/** One beat per worker in the mobilizing sweep, real ms. */
export const MOBILIZE_BEAT_MS = 1400;
/** Lead this close to the worker shares the frame. */
const LEAD_NEAR_M = 4.6;
/** A packet that has docked keeps the camera on its receiver until this progress. */
const SETTLE_UNTIL = 0.8;
const INSET = 0.9;

let mobilizeSince: number | null = null;

/** Which worker the mobilizing sweep is on, by real time since the phase began; null once it has swept them all. */
export function mobilizeKey(c: Pick<Commission, "workerIds">, nowMs: number): string | null {
  const ids = c.workerIds;
  if (ids.length === 0) return null;
  mobilizeSince ??= nowMs;
  const i = Math.floor((nowMs - mobilizeSince) / MOBILIZE_BEAT_MS);
  return i < ids.length ? `mobilize|${ids[i]}` : null;
}

/** The shot the follow camera wants right now, as a key; null means hold where it is. */
export function followKey(s: AppState, nowMs: number): string | null {
  if (s.mode !== "demo" || s.intro !== "done") return null;
  const c = s.commission;
  if (c.phase === "mobilizing") {
    const k = mobilizeKey(c, nowMs);
    if (k) return k;
  } else mobilizeSince = null;
  if (s.playback === "finished" || s.snapshot.status === "finished") return "done";
  if (s.playback === "idle") return null;
  const travelling = travellingPacket(s);
  if (travelling) return `handoff|${travelling.link.from}|${travelling.link.to}`;
  // Docked: on the receiver for a while (the first to dock, so a fan-out does not jump about). Ambient traffic never takes the camera.
  // Mission handoffs whatever the work-flow toggle: a display switch never moves the camera.
  let settle: string | null = null;
  let oldest = -1;
  for (const p of missionHandoffsOf(s)) if (p.local < SETTLE_UNTIL && p.local > oldest) { oldest = p.local; settle = p.link.to; }
  if (settle) return `worker|${settle}`;
  const pending = s.snapshot.pendingApprovalStepId;
  if (pending) {
    const step = selectMission(s).steps.find((x) => x.id === pending);
    const approver = s.snapshot.steps[pending]?.approval?.approverId;
    if (step) return `approval|${step.workerId}|${approver ?? ""}`;
  }
  const step = selectMission(s).steps.find((x) => x.id === s.snapshot.currentStepId);
  return step ? `worker|${step.workerId}` : null;
}

const clamp = (v: number, lim: number) => Math.max(-lim + INSET, Math.min(lim - INSET, v));

/** Swing from side-on (0) round towards the line's own axis (±1.45 ≈ 83°): over one end's shoulder. */
const SWINGS = [0, 0.2, -0.2, 0.4, -0.4, 0.6, -0.6, 0.8, -0.8, 1.15, -1.15, 1.45, -1.45];
/** Multiples of the asked distance to try, side-on first at the asked distance. */
const DISTANCES = [1, 1.35, 0.75];
/** Further back, tried only when no spot at the asked distances keeps both heads in the safe area. */
const FAR_DISTANCES = [1.7, 2.1];
/** Where along the line the aim may sit, as a share of its length from the centre (towards b, then a), when the centre leaves an end under the chrome. */
const AIM_SLIDES = [0, 0.05, -0.05, 0.1, -0.1, 0.2, -0.2];
/** Half the horizontal field a two-shot may use for its ends: inside a 48° lens at 16:10 (±36°) with room for a name tag. */
const IN_FRAME_RAD = (35 * Math.PI) / 180;
/** Half the vertical field a two-shot may use for its ends: inside the 48° lens with room for a tag over the head. */
const IN_FRAME_V_RAD = (19 * Math.PI) / 180;
/** A seated head, for the sight-line test. */
const HEAD_M = 1.3;

/**
 * Two points in one frame: side-on to the line between them, `dist` back, from whichever side has
 * room, is not in or through the meeting room, and (when `face` is given) sees that person's face.
 * When the floor is too small for a side-on view of a long line, the spots swing round towards the
 * line's own axis (over one end's shoulder, the other end ahead) and nearer or further back; every
 * spot is first pulled inside the office. A spot wins when both heads land inside the stage's safe
 * area through the real lens (`lens`, cameraShots.framesHead), unhidden; only when none does is the
 * older test used (both ends within the lens's field). A clamped spot with one end out of frame is
 * never chosen while any spot holds both.
 */
function pairShot(a: P2, b: P2, dist: number, h: number, look: number, boxes: Box[], lens: Lens, face?: Person, bias = 0.5, base = 0, keep: readonly (readonly number[])[] = []): Pose {
  // Heights are over the floor the two sit on (three floors, Stage 6B).
  const height = base + h;
  const lookY = base + look;
  const headY = base + HEAD_M;
  const mid: P2 = [a[0] + (b[0] - a[0]) * bias, a[1] + (b[1] - a[1]) * bias];
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const nx = -(b[1] - a[1]) / len;
  const nz = (b[0] - a[0]) / len;
  const inside = (p: P2): P2 => [clamp(p[0], OFFICE.width / 2), clamp(p[1], OFFICE.depth / 2)];
  const spots = (k: number) => [1, -1].flatMap((side) => SWINGS.map((w): P2 => {
    const x = nx * side;
    const z = nz * side;
    return inside([mid[0] + (x * Math.cos(w) - z * Math.sin(w)) * dist * k, mid[1] + (x * Math.sin(w) + z * Math.cos(w)) * dist * k]);
  }));
  const options = DISTANCES.flatMap(spots);
  const target: [number, number, number] = [mid[0], lookY, mid[1]];
  const pose = (p: P2): Pose => ({ position: [p[0], height, p[1]], target });
  const seesFace = (p: P2) => !face || Math.abs(localYawTo(face, [p[0], 0, p[1]])) < (105 * Math.PI) / 180;
  // Both ends must be seen: inside the lens's horizontal field with a margin (the packet has to
  // leave on screen), and with no column in front of either end (a tag over nothing).
  const bearing = (p: P2, q: P2) => Math.atan2(q[0] - p[0], q[1] - p[1]);
  const inFrame = (p: P2, q: P2) => Math.abs(Math.atan2(Math.sin(bearing(p, q) - bearing(p, mid)), Math.cos(bearing(p, q) - bearing(p, mid)))) < IN_FRAME_RAD;
  // Up and down as well: an end right under the lens falls out of the bottom of the frame.
  const pitchTo = (p: P2, q: P2, y: number) => Math.atan2(y - height, Math.hypot(q[0] - p[0], q[1] - p[1]));
  const inFrameV = (p: P2, q: P2) => Math.abs(pitchTo(p, q, headY) - pitchTo(p, mid, lookY)) < IN_FRAME_V_RAD;
  const seesBoth = (p: P2) => inFrame(p, a) && inFrame(p, b) && inFrameV(p, a) && inFrameV(p, b)
    && !headHidden([p[0], height, p[1]], [a[0], headY, a[1]]) && !headHidden([p[0], height, p[1]], [b[0], headY, b[1]]);
  const clear = (p: P2) => !blockedAt(p[0], p[1], boxes, 0.4) && !trackBlocked(pose(p), mid[0], mid[1]);
  // Of the spots that hold both ends, the one that keeps the two figures most alike in size, then
  // the nearer (round 3: over-the-shoulder spots made one end a giant and the other a dot).
  const ends = (p: P2) => [Math.hypot(p[0] - a[0], p[1] - a[1]), Math.hypot(p[0] - b[0], p[1] - b[1])];
  const score = (p: P2) => { const [da, db] = ends(p); return Math.max(da, db) / Math.max(0.1, Math.min(da, db)) + Math.max(da, db) / 100; };
  const balanced = (list: P2[]) => list.reduce<P2 | null>((best, o) => (!best || score(o) < score(best) ? o : best), null);
  // Both heads where the viewer can read them: inside the stage's safe area (clear of the nav rail,
  // the top band and the docks, cameraShots.stageLens) with room for their tags, and unhidden (Gate 6B:
  // a sender at x ≈ 26 px of 1440 lost its tag under the rail). The aim may slide along the line
  // towards one end, and the spot step further back, before a shot gives that up.
  const ha: [number, number, number] = [a[0], headY, a[1]];
  const hb: [number, number, number] = [b[0], headY, b[1]];
  const unhidden = (p: P2) => !headHidden([p[0], height, p[1]], ha) && !headHidden([p[0], height, p[1]], hb);
  const far = FAR_DISTANCES.flatMap((k) => spots(k));
  // First with `keep` too (where the ends will be over the beat), then the two ends alone.
  for (const must of keep.length ? [[ha, hb, ...keep], [ha, hb]] : [[ha, hb]]) {
    for (const slide of AIM_SLIDES) {
      const aim: [number, number, number] = [mid[0] + (b[0] - a[0]) * slide, lookY, mid[1] + (b[1] - a[1]) * slide];
      const at = (p: P2): Pose => ({ position: [p[0], height, p[1]], target: aim });
      const readable = (p: P2) => clear(p) && unhidden(p) && must.every((q) => framesHead(lens, at(p), q));
      for (const list of [options, far]) {
        const ok = list.filter(readable);
        const best = balanced(ok.filter(seesFace)) ?? balanced(ok);
        if (best) return at(best);
      }
    }
  }
  // No spot holds both readable (a long line, a narrowed frame: the panel open): both ends in the
  // lens's field as before, and the subject (`face`, the beat's person) still readable if any spot allows.
  const subject = face ? (Math.hypot(face.workstation.position[0] - a[0], face.workstation.position[2] - a[1]) <= Math.hypot(face.workstation.position[0] - b[0], face.workstation.position[2] - b[1]) ? ha : hb) : null;
  const subjectReadable = (p: P2) => !!subject && seesFace(p) && framesHead(lens, pose(p), subject);
  const p = balanced(options.filter((o) => clear(o) && seesBoth(o) && subjectReadable(o))) ?? balanced(options.filter((o) => clear(o) && seesBoth(o) && seesFace(o)))
    ?? balanced(options.filter((o) => clear(o) && seesBoth(o)))
    ?? options.find(seesBoth) ?? options.find(clear) ?? options[0];
  return pose(p);
}

const seat = (p: Person): P2 => [p.workstation.position[0], p.workstation.position[2]];
/** The floor someone sits on, and its height. */
export const floorIndexOf = (p: Person) => floorOf(p.workstation.position[1] ?? 0);
const baseOf = (p: Person) => floorY(floorIndexOf(p));

/** One person at work, with their pod lead in frame when the lead sits close; else a plain medium shot. */
export function teamShot(s: AppState, worker: Person, boxes: Box[], lens: Lens = liveLens(s)): Pose {
  const pose = poseNow(s, worker.id);
  if (pose && isAway(worker, pose)) return closeupOf(worker, s);
  const lead = !isHuman(worker) ? findPerson(s, worker.supervisorId) : undefined;
  const a = seat(worker);
  if (!lead || Math.hypot(lead.workstation.position[0] - a[0], lead.workstation.position[2] - a[1]) > LEAD_NEAR_M) return workPose(worker, boxes, pose?.look);
  const len = Math.hypot(lead.workstation.position[0] - a[0], lead.workstation.position[2] - a[1]);
  if (floorIndexOf(lead) !== floorIndexOf(worker)) return workPose(worker, boxes, pose?.look);
  return pairShot(a, seat(lead), Math.max(4.4, len * 1.5), 2.1, 1.2, boxes, lens, worker, 0.35, baseOf(worker));
}

/** Mission ms ahead at which a handoff shot also wants both heads readable: the sender may rise and walk over to hand the work in person. */
const BEAT_AHEAD_MS = [2000, 4000];

/** Where a person's head is now and over the next moments of the beat (poses read only the mission and its clock). */
function headsOver(s: AppState, p: Person): [number, number, number][] {
  return [0, ...BEAT_AHEAD_MS].map((dt) => liveAnchor(dt ? { ...s, tMs: s.tMs + dt } : s, p).head);
}

/**
 * Both ends of a handoff, with the packet travelling between them: as close as holds both ends in
 * the lens (round 3: wider shots made both figures tiny; the two-shot wins). Given the state, the
 * ends are where the two are right now (the sender may be up from the desk), and the shot also keeps
 * where they will be over the next few seconds, when any spot allows it.
 */
export function handoffShot(from: Person, to: Person, boxes: Box[], lens: Lens, s?: AppState): Pose {
  const af = s ? headsOver(s, from) : [workerAnchor(from).head];
  const bt = s ? headsOver(s, to) : [workerAnchor(to).head];
  const a = af[0];
  const b = bt[0];
  const len = Math.hypot(b[0] - a[0], b[2] - a[2]);
  return pairShot([a[0], a[2]], [b[0], b[2]], Math.max(5.5, len * 0.82), 2.2 + len * 0.05, 1.5, boxes, lens, to, 0.5, baseOf(to), [...af, ...bt, ...routeKept(s, from, to)]);
}

/**
 * The aisle route of the packet travelling from `from` to `to`, as points the two-shot keeps in frame, at
 * the height the packet flies (KINDS: with a station at one end nobody gets up, and a shot holding only the
 * two seated heads let the route swing out of the frame). A straight leg between two points in frame stays
 * in frame, so the route's corners are enough. None when no such packet is on its way.
 */
function routeKept(s: AppState | undefined, from: Person, to: Person): [number, number, number][] {
  const p = s ? travellingPacket(s) : null;
  if (!s || !p || p.link.from !== from.id || p.link.to !== to.id) return [];
  const route = routeOf(s, p);
  return route ? route.plan.map(([x, z], i) => [x, route.ys?.[i] ?? route.cruiseY, z]) : [];
}

/** The approver at the gate, the asking worker beside them if near; the subject sits away from the card. */
export function approvalShot(s: AppState, worker: Person, approver: Person | undefined, cardSide: -1 | 0 | 1, boxes: Box[], lens: Lens = liveLens(s)): Pose {
  const subject = approver ?? worker;
  const a = seat(subject);
  const b = seat(worker);
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const together = approver && len <= 7 && floorIndexOf(approver) === floorIndexOf(worker);
  const base = together ? pairShot(a, b, Math.max(4.6, len * 1.4), 2.1, 1.2, boxes, lens, approver, 0.4, baseOf(approver)) : workPose(subject, boxes, poseNow(s, subject.id)?.look);
  if (cardSide === 0) return base;
  // Shift the aim towards the card's side: the subject then sits on the other side of the frame.
  const fx = base.target[0] - base.position[0];
  const fz = base.target[2] - base.position[2];
  const l = Math.hypot(fx, fz) || 1;
  const shift = 1.1 * cardSide;
  return { position: base.position, target: [base.target[0] + (fz / l) * shift, base.target[1], base.target[2] - (fx / l) * shift] };
}

/** The pose for a follow key, or null when the key cannot be placed (unknown person). */
export function followShot(s: AppState, key: string, cardSide: -1 | 0 | 1, lens: Lens = liveLens(s)): Pose | null {
  const [kind, a, b] = key.split("|");
  if (kind === "done") return WIDE_SHOT;
  const first = findPerson(s, a);
  if (!first) return null;
  if (kind === "mobilize") return closeupOf(first, s);
  if (kind === "handoff") {
    const second = findPerson(s, b);
    // Between floors no lens holds both ends: the receiver, where the work is going (the camera cranes there).
    if (second && floorIndexOf(second) !== floorIndexOf(first)) return teamShot(s, second, obstaclesOn(s, floorIndexOf(second)), lens);
    const boxes = obstaclesOn(s, floorIndexOf(first));
    return second ? handoffShot(first, second, boxes, lens, s) : teamShot(s, first, boxes, lens);
  }
  if (kind === "approval") {
    const approver = findPerson(s, b);
    return approvalShot(s, first, approver, cardSide, obstaclesOn(s, floorIndexOf(approver ?? first)), lens);
  }
  return teamShot(s, first, obstaclesOn(s, floorIndexOf(first)), lens);
}

/** Which half of the viewport the approval card is on, so the subject can keep clear of it. */
export function approvalCardSide(): -1 | 0 | 1 {
  if (typeof document === "undefined") return 0;
  const el = document.querySelector('[data-testid="approval-card"]');
  if (!el) return 0;
  const r = el.getBoundingClientRect();
  if (r.width === 0) return 0;
  return (r.left + r.right) / 2 >= window.innerWidth / 2 ? 1 : -1;
}
