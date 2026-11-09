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
import { floorOf, floorY, type FloorIndex, type FloorRect } from "@/engine/levels";
import { OFFICE } from "@/engine/presets";
import { selectMission, type AppState, type Commission } from "@/engine/store";
import { DW_MID_M, localYawTo, midPose, SEATED_HEAD_Z, toWorld, trackBlocked, workPose, workerAnchor, type Pose } from "./anchors";
import { atriumOpening, fixtureRect, fixturesOn, rectContains } from "./building/plan";
import { closeupOf, columnAcross, framesHead, isAway, liveLens, obstaclesOn, screenOf, type Lens } from "./cameraShots";
import { poseNow } from "./encounters";
import { blockedAt, fromSeat, monitorBox, PLANT_SPOTS, sightClear, type Box, type P2 } from "./floorplan";
import { findPerson, isHuman, peopleOf, type Person } from "./people";
import { headHidden } from "./sightline";
import { stripAcrossFace, workHidden } from "./deskShot";
import { liveAnchor } from "./liveAnchor";
import { tallBoxesOn } from "./intro/clearance";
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
/** A two-shot over a line longer than this (m) holds its subject in the foreground at about LONG_SUBJECT_M (m), not both ends far off. */
const LONG_LINE_M = 9;
/** final-fix review ("no focal character on the long handoff"): 6 → 5 m, the receiver the one large figure, still at a DW's mid distance or more. */
const LONG_SUBJECT_M = 5;
/**
 * A long line's pick also counts the bystanders the frame would cut at its bottom edge (final-fix review: two figures cropped
 * at the bottom, the "Giao việc" pill on one): a head of someone else within CROP_NEAR_M, in the frame's lower CROP_SHARE,
 * costs CROP_COST (m) each.
 */
const CROP_NEAR_M = 7;
const CROP_SHARE = 0.3;
const CROP_COST = 4;
/**
 * …and the ones that would take the eye from the subject (final-fix review, follow view: "no focal person"): someone else's
 * head on screen nearer the lens than the subject by FOCUS_MARGIN_M or more costs FOCUS_COST (m) each, at most FOCUS_MAX
 * counted, so together they never outweigh one figure cut at the bottom edge (CROP_COST).
 */
const [FOCUS_MARGIN_M, FOCUS_COST, FOCUS_MAX] = [0.4, 1, 3];
/** Aims along a long line, as a share of it from its middle (further towards either end than a short line's). */
const LONG_SLIDES = [0, 0.1, -0.1, 0.2, -0.2, 0.3, -0.3, 0.4, -0.4];
/** How much a long line's pick weighs the subject's distance from the middle of the frame (per frame width) against its distance (m). */
const LONG_CENTRE_WEIGHT = 8;
/** …and a spot that sees the subject from behind costs this much more (m): taken only when no other holds both ends. */
const LONG_BACK_COST = 20;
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
 * A two-shot's eye and aim over the floor (m). final-look review: from a near-level eye (2.1 m, aimed at 1.2 m) a third
 * of the follow view was ceiling; from 2.45 m aimed at the desks the frame holds the people and their desks, with the
 * windows, and the ceiling is a band over them. A handoff's aim sits a little higher, on the packet's flight.
 */
const PAIR_EYE_M = 2.45;
const PAIR_LOOK_M = 1.05;
const HANDOFF_LOOK_M = 1.25;
/** A long line's spot with a column across the action (cameraShots.columnAcross) costs this much more: taken only when nothing else holds it. */
const COLUMN_COST = 20;
/** Over a long line the aim drops to the desks (m over the floor): the far end is small and the ceiling over it took a third of the frame. */
const LONG_LOOK_M = 0.95;
/** …and no higher than this over a long line: the view stays a person's, not a crane's (and the tour's down-look under 20°). */
const HANDOFF_EYE_MAX_M = 2.9;

/** Nothing may stand this near the lens (m, in plan) in the lower part of the picture (intro-2 review: a cabinet and a booth 1–3 m from the lens filled the bottom of the result frame)… */
const FORE_M = 3;
/** …sampled at these heights over the floor (m): every obstacle at its foot, a desk's top and a counter's, a tall one (a booth, a shelf, a column) up to a standing head too… */
const FORE_LOW_Y = [0.05, 0.75, 1.05];
const FORE_TALL_Y = [0.05, 0.75, 1.05, 1.6, 2.3];
/** …in the lowest third of the picture. */
const FORE_SHARE = 1 / 3;
/** A shot's own subjects' desks and chairs (within this of their seat, m) are what it is about, not foreground. */
const SUBJECT_DESK_M = 1.3;

/**
 * True when no obstacle (a desk, a counter, a credenza, a sofa, a plant: the plan boxes the shots steer round; and
 * the floor's tall things, clearance.tallBoxesOn) stands within FORE_M of the lens in the lower third of the
 * picture, the subjects' own desks apart. Each box is sampled over its footprint at its heights over the floor at
 * `base`; nothing stands over the atrium's void.
 */
export function foregroundClear(pose: Pose, boxes: readonly Box[], lens: Lens, subjects: readonly P2[], base: number, dressing = false): boolean {
  const [cx, , cz] = pose.position;
  const low = lens.height * (1 - FORE_SHARE);
  const floor = floorOf(base + 0.1);
  const open = atriumOpening(floor);
  const seen = (b: Box, heights: readonly number[]): boolean => {
    if (Math.hypot(b.x - cx, b.z - cz) - Math.hypot(b.hx, b.hz) > FORE_M) return false;
    if (subjects.some(([x, z]) => Math.hypot(b.x - x, b.z - z) < SUBJECT_DESK_M)) return false;
    if (open && rectContains(open, b.x, b.z)) return false;
    const c = Math.cos(b.yaw);
    const s = Math.sin(b.yaw);
    for (const u of [-1, -0.5, 0, 0.5, 1]) {
      for (const v of [-1, 0, 1]) {
        // Box-local (x along its width, z along its depth) to world, the inverse of floorplan's nearBox rotation.
        const lx = u * b.hx;
        const lz = v * b.hz;
        const x = b.x + lx * c + lz * s;
        const z = b.z - lx * s + lz * c;
        if (Math.hypot(x - cx, z - cz) > FORE_M) continue;
        for (const y of heights) {
          const at = screenOf(lens, pose, [x, base + y, z]);
          if (at && at[0] >= 0 && at[0] <= lens.width && at[1] >= low && at[1] <= lens.height) return true;
        }
      }
    }
    return false;
  };
  return !boxes.some((b) => seen(b, FORE_LOW_Y)) && !tallBoxesOn(floor).some((b) => seen(b, FORE_TALL_Y)) && !(dressing && dressingInFront(pose, lens, subjects, base, floor, open));
}

/**
 * Further out than FORE_M, the room's dressing still may not fill the lower part of the picture in front of the people
 * (final-look review: a follow shot whose lower half was a planter, a plant and a whiteboard, the workers small behind
 * them): no fixture of the floor (whiteboards, planters, shelves, sofas…) and no plant stands nearer the lens than the
 * nearest subject less FORE_GAP_M, within FORE_FAR_M, in the lower FORE_FAR_SHARE of the frame.
 */
const FORE_FAR_M = 8;
const FORE_GAP_M = 1.0;
const FORE_FAR_SHARE = 0.45;
const DRESSING_Y = [0.3, 0.9, 1.5];
const PLANT_Y = [0.6, 1.4, 2.1];
const dressingMemo = new Map<number, Box[]>();
function dressingOn(floor: FloorIndex): Box[] {
  let d = dressingMemo.get(floor);
  if (!d) {
    d = fixturesOn(floor).map((f) => { const r = fixtureRect(f); return { x: (r.minX + r.maxX) / 2, z: (r.minZ + r.maxZ) / 2, hx: (r.maxX - r.minX) / 2, hz: (r.maxZ - r.minZ) / 2, yaw: 0 }; });
    dressingMemo.set(floor, d);
  }
  return d;
}
function dressingInFront(pose: Pose, lens: Lens, subjects: readonly P2[], base: number, floor: FloorIndex, open: FloorRect | null): boolean {
  const [cx, , cz] = pose.position;
  if (!subjects.length) return false;
  const reach = Math.min(FORE_FAR_M, Math.min(...subjects.map(([x, z]) => Math.hypot(x - cx, z - cz))) - FORE_GAP_M);
  if (reach <= FORE_M) return false;
  const low = lens.height * (1 - FORE_FAR_SHARE);
  const hits = (x: number, z: number, heights: readonly number[]) => {
    const d = Math.hypot(x - cx, z - cz);
    if (d <= FORE_M || d > reach) return false;
    for (const y of heights) {
      const at = screenOf(lens, pose, [x, base + y, z]);
      if (at && at[0] >= 0 && at[0] <= lens.width && at[1] >= low && at[1] <= lens.height) return true;
    }
    return false;
  };
  for (const b of dressingOn(floor)) {
    if (Math.hypot(b.x - cx, b.z - cz) - Math.hypot(b.hx, b.hz) > reach) continue;
    if (open && rectContains(open, b.x, b.z)) continue;
    for (const u of [-1, 0, 1]) for (const v of [-1, 0, 1]) if (hits(b.x + u * b.hx, b.z + v * b.hz, DRESSING_Y)) return true;
  }
  for (const [x, , z] of PLANT_SPOTS) if (hits(x, z, PLANT_Y)) return true;
  return false;
}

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
function pairShot(a: P2, b: P2, dist: number, h: number, look: number, boxes: Box[], lens: Lens, face?: Person, bias = 0.5, base = 0, keep: readonly (readonly number[])[] = [], dressing = true, crowd: readonly (readonly number[])[] = []): Pose {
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
  // A long line (final-look review: across 15 m the balanced spot stood far back, both people small behind the room's
  // dressing): the beat's subject (`face`) at mid distance in the foreground, the other end readable further off.
  const faceEnd = face ? (Math.hypot(face.workstation.position[0] - a[0], face.workstation.position[2] - a[1]) <= Math.hypot(face.workstation.position[0] - b[0], face.workstation.position[2] - b[1]) ? a : b) : null;
  const longScore = (p: P2) => (faceEnd ? Math.abs(Math.hypot(p[0] - faceEnd[0], p[1] - faceEnd[1]) - LONG_SUBJECT_M) + score(p) / 10 : score(p));
  const rank = len > LONG_LINE_M ? longScore : score;
  const balanced = (list: P2[]) => list.reduce<P2 | null>((best, o) => (!best || rank(o) < rank(best) ? o : best), null);
  // Both heads where the viewer can read them: inside the stage's safe area (clear of the nav rail,
  // the top band and the docks, cameraShots.stageLens) with room for their tags, and unhidden (Gate 6B:
  // a sender at x ≈ 26 px of 1440 lost its tag under the rail). The aim may slide along the line
  // towards one end, and the spot step further back, before a shot gives that up.
  const ha: [number, number, number] = [a[0], headY, a[1]];
  const hb: [number, number, number] = [b[0], headY, b[1]];
  const unhidden = (p: P2) => !headHidden([p[0], height, p[1]], ha) && !headHidden([p[0], height, p[1]], hb);
  const far = FAR_DISTANCES.flatMap((k) => spots(k));
  // First with a clear foreground, the room's dressing too (nothing in front of the people in the
  // lower part of the picture: final-look), then with nothing low close in the lower third at any distance, then without;
  // first with `keep` too (where the ends will be over the beat), then the two ends alone.
  const tiers = [...(dressing ? [{ fore: true, dress: true, lists: [options, far] }] : []), { fore: true, dress: false, lists: [options, far] }, { fore: false, dress: false, lists: [options, far] }];
  // The follow camera's own choice (the tour, `dressing` off, keeps its planned spots: intro/tour.ts).
  const long = dressing && len > LONG_LINE_M && faceEnd !== null;
  const faceHead: [number, number, number] | null = faceEnd ? [faceEnd[0], headY, faceEnd[1]] : null;
  for (const { fore, dress, lists } of tiers) {
    for (const must of keep.length ? [[ha, hb, ...keep], [ha, hb]] : [[ha, hb]]) {
      // A long line: of every aim along it (further towards the subject too) and every spot, the one with the subject at
      // mid distance AND near the middle of the frame (final-look review: the near worker stood cut off at the frame's edge).
      if (long && faceHead) {
        let pick: { pose: Pose; cost: number } | null = null;
        for (const slide of LONG_SLIDES) {
          const aim: [number, number, number] = [mid[0] + (b[0] - a[0]) * slide, lookY, mid[1] + (b[1] - a[1]) * slide];
          const at = (p: P2): Pose => ({ position: [p[0], height, p[1]], target: aim });
          const readable = (p: P2) => clear(p) && unhidden(p) && must.every((q) => framesHead(lens, at(p), q)) && (!fore || foregroundClear(at(p), boxes, lens, [a, b], base, dress));
          for (const list of lists) for (const p of list.filter(readable)) {
            const sx = screenOf(lens, at(p), faceHead)?.[0] ?? 0;
            const subjectM = Math.hypot(faceHead[0] - p[0], faceHead[2] - p[1]);
            let cropped = 0;
            let stealing = 0;
            for (const q of crowd) {
              const d = Math.hypot(q[0] - p[0], q[2] - p[1]);
              if (d > CROP_NEAR_M && d > subjectM) continue;
              const on = screenOf(lens, at(p), q);
              if (!on || on[0] < 0 || on[0] > lens.width) continue;
              if (d <= CROP_NEAR_M && on[1] >= lens.height * (1 - CROP_SHARE)) cropped++;
              else if (d < subjectM - FOCUS_MARGIN_M && on[1] >= 0) stealing++;
            }
            const cost = longScore(p) + LONG_CENTRE_WEIGHT * Math.abs(sx / lens.width - 0.5) + (seesFace(p) ? 0 : LONG_BACK_COST) + (columnAcross(lens, at(p), must, base) ? COLUMN_COST : 0) + CROP_COST * cropped + FOCUS_COST * Math.min(stealing, FOCUS_MAX);
            if (!pick || cost < pick.cost) pick = { pose: at(p), cost };
          }
        }
        if (pick) return pick.pose;
        continue;
      }
      for (const slide of AIM_SLIDES) {
        const aim: [number, number, number] = [mid[0] + (b[0] - a[0]) * slide, lookY, mid[1] + (b[1] - a[1]) * slide];
        const at = (p: P2): Pose => ({ position: [p[0], height, p[1]], target: aim });
        const readable = (p: P2) => clear(p) && unhidden(p) && must.every((q) => framesHead(lens, at(p), q)) && (!fore || foregroundClear(at(p), boxes, lens, [a, b], base, dress));
        for (const list of lists) {
          const ok = list.filter(readable);
          // Of the spots that hold it all, first one with no column across the action (cameraShots.columnAcross, final-fix:
          // a pillar centre frame between the two, the work passing behind it).
          const open = ok.filter((p) => !columnAcross(lens, at(p), must, base));
          const best = balanced(open.filter(seesFace)) ?? balanced(open) ?? balanced(ok.filter(seesFace)) ?? balanced(ok);
          if (best) return at(best);
        }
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

/** One person at work, with their pod lead in frame when the lead sits close; else a plain medium shot, from three-quarter front instead when that one has something low close in the foreground. */
export function teamShot(s: AppState, worker: Person, boxes: Box[], lens: Lens = liveLens(s)): Pose {
  const pose = poseNow(s, worker.id);
  if (pose && isAway(worker, pose)) return closeupOf(worker, s);
  const lead = !isHuman(worker) ? findPerson(s, worker.supervisorId) : undefined;
  const a = seat(worker);
  const alone = () => {
    const plain = atWork(worker, boxes, pose?.look);
    return foregroundClear(plain, boxes, lens, [a], baseOf(worker)) ? plain : frontShot(s, worker, null, boxes, lens) ?? plain;
  };
  if (!lead || Math.hypot(lead.workstation.position[0] - a[0], lead.workstation.position[2] - a[1]) > LEAD_NEAR_M) return alone();
  const len = Math.hypot(lead.workstation.position[0] - a[0], lead.workstation.position[2] - a[1]);
  if (floorIndexOf(lead) !== floorIndexOf(worker)) return alone();
  const pair = pairShot(a, seat(lead), Math.max(DW_MID_M, len * 1.5), PAIR_EYE_M, PAIR_LOOK_M, boxes, lens, worker, 0.35, baseOf(worker));
  // The digital worker is the beat's subject: a spot that came nearer than mid distance to them is a close-up, so the plain shot instead.
  const head = liveAnchor(s, worker).head;
  return Math.hypot(pair.position[0] - head[0], pair.position[1] - head[1], pair.position[2] - head[2]) < DW_MID_M ? alone() : pair;
}

/** One person at work alone: a digital worker at mid distance (anchors.midPose, DW_MID_M), a person from a little further back than a close-up. */
const atWork = (p: Person, boxes: Box[], look?: readonly [number, number] | null): Pose => (isHuman(p) ? workPose(p, boxes, look) : midPose(p, boxes, look));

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
 * where they will be over the next few seconds, when any spot allows it. `dressing`: first look for a spot with no room
 * dressing in front of the people (foregroundClear's far rule); the intro tour, whose length is planned to the second, keeps
 * its own spots (intro/tour.ts).
 */
export function handoffShot(from: Person, to: Person, boxes: Box[], lens: Lens, s?: AppState, dressing = true): Pose {
  const af = s ? headsOver(s, from) : [workerAnchor(from).head];
  const bt = s ? headsOver(s, to) : [workerAnchor(to).head];
  const a = af[0];
  const b = bt[0];
  const len = Math.hypot(b[0] - a[0], b[2] - a[2]);
  // Everyone else on the floor, for a long line's crop count (pairShot CROP_*): where they sit, at head height.
  const floor = floorIndexOf(to);
  const crowd = s && len > LONG_LINE_M ? peopleOf(s).filter((p) => p.id !== from.id && p.id !== to.id && floorIndexOf(p) === floor).map((p) => workerAnchor(p).head) : [];
  return pairShot([a[0], a[2]], [b[0], b[2]], Math.max(5.5, len * 0.82), Math.min(HANDOFF_EYE_MAX_M, PAIR_EYE_M + len * 0.04), len > LONG_LINE_M ? LONG_LOOK_M : HANDOFF_LOOK_M, boxes, lens, to, 0.5, baseOf(to), [...af, ...bt, ...routeKept(s, from, to)], dressing, crowd);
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

/** A mid shot of one person at their desk (intro-2 review: "the viewer must clearly see a person making the decision"): from three-quarter front, this far round from their facing (degrees; never behind the monitor, which a view under ~25° off the axis looks through)… */
const FRONT_ANGLES_DEG = [40, 52, 30, 64];
/** …this far from their head (m), the nearest that holds the face, the hands and the desk… */
const FRONT_M = [3.3, 2.9, 3.8];
/** …at a standing person's eye height, looking at the hands and the face together (m over the floor). */
const FRONT_EYE_M = 1.75;
const FRONT_LOOK: [number, number, number] = [0, 1.1, 0.45];

/**
 * One person at their desk, seen where they are at that moment (liveAnchor): their face from three-quarter front,
 * readable inside the lens's safe area, unhidden, with a clear foreground; `other` (the colleague asking, say) in the
 * frame too when a spot allows it. Null when no spot holds the subject so.
 */
function frontShot(s: AppState, subject: Person, other: Person | null, boxes: Box[], lens: Lens): Pose | null {
  const head = liveAnchor(s, subject).head;
  const with2 = other ? liveAnchor(s, other) : null;
  const base = baseOf(subject);
  const target = toWorld(subject, FRONT_LOOK);
  const own = [monitorBox(subject)];
  const floor = floorIndexOf(subject);
  const neighbours = peopleOf(s).filter((p) => p.id !== subject.id && floorIndexOf(p) === floor);
  // A digital worker at mid distance at the least (DW_MID_M): the uniform, its LEDs and the badge, not the face.
  const dists = isHuman(subject) ? FRONT_M : FRONT_M.map((d) => d - Math.min(...FRONT_M) + DW_MID_M + 0.2);
  // Best first (deskShot.ts): the work in their hands in view, a clear foreground, no monitor strip across the face; each
  // is given up only when no spot has it. Inside the best rank, a spot that also frames `other` wins.
  let best: { rank: number; pose: Pose; pair: boolean } | null = null;
  for (const d of dists) {
    for (const deg of FRONT_ANGLES_DEG) {
      for (const side of [1, -1]) {
        const a = (deg * Math.PI) / 180;
        const [x, z] = fromSeat(subject, side * Math.sin(a) * d, SEATED_HEAD_Z + Math.cos(a) * d);
        if (Math.abs(x) > OFFICE.width / 2 - INSET || Math.abs(z) > OFFICE.depth / 2 - INSET || blockedAt(x, z, boxes, 0.4)) continue;
        const pose: Pose = { position: [x, base + FRONT_EYE_M, z], target };
        if (trackBlocked(pose, head[0], head[2]) || headHidden(pose.position, head) || !sightClear([x, z], [head[0], head[2]], own, 0.03, 1) || !framesHead(lens, pose, head)) continue;
        const rank = (foregroundClear(pose, boxes, lens, [seat(subject)], base) ? 0 : 4) + (workHidden(pose, subject) ? 2 : 0) + (stripAcrossFace(lens, pose, head, neighbours) ? 1 : 0);
        const pair = !!with2 && with2.floor === floor && framesHead(lens, pose, with2.head) && !headHidden(pose.position, with2.head);
        if (!best || rank < best.rank || (rank === best.rank && pair && !best.pair)) best = { rank, pose, pair };
      }
    }
  }
  return best?.pose ?? null;
}

/** The approver at the gate, readable and turned to the camera, the asking worker in frame if a spot allows; the subject sits away from the card. */
export function approvalShot(s: AppState, worker: Person, approver: Person | undefined, cardSide: -1 | 0 | 1, boxes: Box[], lens: Lens = liveLens(s)): Pose {
  const subject = approver ?? worker;
  const a = seat(subject);
  const b = seat(worker);
  const len = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const together = approver && len <= 7 && floorIndexOf(approver) === floorIndexOf(worker);
  const base = (approver && frontShot(s, approver, worker, boxes, lens))
    ?? (together ? pairShot(a, b, Math.max(4.6, len * 1.4), 2.1, 1.2, boxes, lens, approver, 0.4, baseOf(approver)) : atWork(subject, boxes, poseNow(s, subject.id)?.look));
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
