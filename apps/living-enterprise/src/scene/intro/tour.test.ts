// @vitest-environment node
/**
 * The intro tour's shot list and its camera (owner 2026-11-08: a 40–50 s cinematic tour in which a real
 * Demo mission runs on the mission clock). For every scripted mission, for a mission whose work is done
 * by other people, and with no mission at all:
 *  - the shots come in the story's order, their subjects are the mission's own people, and each moment
 *    happens on the planned mission clock while its shot is on; the clock only ever moves forward, and
 *    never while a moment is on screen;
 *  - the camera is C2: sampled velocity and acceleration of its position, its view direction and its lens
 *    show no spike across any join of the track; it starts at rest on the tower and comes to rest on the
 *    orbit rig's overview;
 *  - it never goes through a wall, a slab, the furniture or a person, where they are at that moment;
 *  - it stays calm: the view never pans faster than a slow pan, and it never jolts indoors;
 *  - it never points at the floor: the tilt stays calm, and the centre of the frame is on the building or the room;
 *  - each moment's frame is on the floor of the people it is about.
 */
import { describe, expect, it } from "vitest";
import "../building/walkable";
import type { Mission, MissionEvent, Vec3 } from "@/domain/types";
import { CEILING_CLEAR, floorOf, floorY, type FloorIndex } from "@/engine/levels";
import { DEFAULT_SPEED, useStore, type AppState } from "@/engine/store";
import { liveAnchor } from "../liveAnchor";
import { findPerson, isHuman, peopleOf, type Person } from "../people";
import { ENTRANCE_T, EXTERIOR_KEYS, OVERVIEW_KEY } from "../introPath";
import { TOWER_D, TOWER_W } from "../WorldBackdrop";
import { localYawTo } from "../anchors";
import { framesHead, obstaclesOn, screenOf } from "../cameraShots";
import { FLIGHTS, FLIGHT_W, LIFT } from "../building/plan";
import { monitorBox, sightClear } from "../floorplan";
import { foregroundClear } from "../followCamera";
import { headHidden } from "../sightline";
import { cameraBlocked } from "./clearance";
import { LETTERBOX, stateAt, tourLens, worldOf } from "./moments";
import { insidePlate } from "./routes";
import { joinSpikes, sampled } from "./smoothness";
import { planTour, TOUR_MAX_S, type TourPlan } from "./tour";

const VIEW = { width: 1440, height: 900 };
const s0 = useStore.getState();
const plan = (mission: Mission | null, state: AppState = s0): TourPlan => planTour({ state: mission ? { ...state, missionId: mission.id } : state, mission, speed: DEFAULT_SPEED, view: VIEW });

/** The mission's people, in the order the events name them. */
function peopleIn(m: Mission): Set<string> {
  const ids = new Set<string>(m.steps.map((x) => x.workerId));
  for (const e of m.events) {
    if (e.type === "handoff") { ids.add(e.from); ids.add(e.to); }
    if (e.type === "approval.requested" && e.approverId) ids.add(e.approverId);
  }
  return ids;
}

/**
 * The same mission done by other people: every person swapped for another of the same sort (a person for a
 * person, a digital worker for one of the same kind), taken from the other floors first.
 */
function withOtherPeople(m: Mission, s: AppState): Mission {
  const used = peopleIn(m);
  const pool = peopleOf(s).filter((p) => !used.has(p.id)).sort((a, b) => floorOf(a.workstation.position[1] ?? 0) - floorOf(b.workstation.position[1] ?? 0));
  const sort = (p: Person) => (isHuman(p) ? "human" : p.kind);
  const map = new Map<string, string>();
  for (const id of used) {
    const p = findPerson(s, id)!;
    const i = pool.findIndex((q) => sort(q) === sort(p));
    expect(i, `a replacement for ${id}`).toBeGreaterThanOrEqual(0);
    map.set(id, pool[i].id);
    pool.splice(i, 1);
  }
  const to = (id: string) => map.get(id) ?? id;
  const events = m.events.map((e): MissionEvent => {
    if (e.type === "handoff") return { ...e, from: to(e.from), to: to(e.to) };
    if (e.type === "approval.requested" && e.approverId) return { ...e, approverId: to(e.approverId) };
    if (e.type === "approval.decided") return { ...e, by: to(e.by) };
    return e;
  });
  return { ...m, id: `${m.id}__others`, steps: m.steps.map((x) => ({ ...x, workerId: to(x.workerId) })), events };
}

const ORDER = /^tower entry (rise )?glide arrival (handoff )*approval (continue )?(handoff )*result pullback section overview$/;
/** The approver deciding: nearer than this to the lens (m), and at most this far round from their own facing (degrees). */
const DECIDER_NEAR_M = 4.2;
const DECIDER_FACE_DEG = 70;
const sub = (a: readonly number[], b: readonly number[]) => a.map((x, i) => x - b[i]);
const norm = (v: readonly number[]) => Math.hypot(...v);
const unit = (v: number[]) => { const l = norm(v) || 1; return v.map((x) => x / l); };

function checkMissionTour(p: TourPlan, m: Mission, s: AppState): void {
  const beats = p.shots.map((x) => x.beat).join(" ");
  expect(beats).toMatch(ORDER);
  expect(p.missionId).toBe(m.id);
  expect(p.duration).toBeGreaterThanOrEqual(40);
  expect(p.duration).toBeLessThanOrEqual(TOUR_MAX_S);
  for (let i = 1; i < p.shots.length; i++) {
    expect(p.shots[i].start, beats).toBeGreaterThanOrEqual(p.shots[i - 1].end - 1e-6);
    expect(p.shots[i].end).toBeGreaterThan(p.shots[i].start);
  }

  // The subjects are the mission's own people; the decision is filmed with its approver.
  const people = peopleIn(m);
  const story = p.shots.filter((x) => x.at !== null);
  for (const x of story) {
    expect(x.people.length, x.beat).toBeGreaterThan(0);
    for (const id of x.people) expect(people.has(id), `${x.beat}: ${id}`).toBe(true);
  }
  const approval = story.find((x) => x.beat === "approval")!;
  const requested = m.events.find((e): e is Extract<MissionEvent, { type: "approval.requested" }> => e.type === "approval.requested")!;
  expect(approval.people).toContain(requested.approverId);
  expect(approval.at).toBe(m.events.find((e) => e.type === "approval.decided")!.t);
  expect(story.find((x) => x.beat === "result")!.at).toBe(m.events.find((e) => e.type === "mission.completed")!.t);

  // The decision is seen being taken (intro-2 review): as it lands, the approver is in the picture between the
  // letterbox bars, near, turned to the camera (three-quarter front), unhidden and not behind their own monitor.
  if (requested.approverId) {
    let tDecided = approval.start;
    while (tDecided < approval.end && (p.missionAt(tDecided) ?? 0) < approval.at!) tDecided += 0.02;
    const cam = p.pos.sample(tDecided) as Vec3;
    const pose = { position: cam, target: p.tgt.sample(tDecided) as Vec3 };
    const approver = findPerson(s, requested.approverId)!;
    const head = liveAnchor(stateAt(s, m, approval.at!), approver).head;
    const facing = (Math.abs(localYawTo(approver, cam)) * 180) / Math.PI;
    expect(framesHead(tourLens(VIEW.width, VIEW.height, p.fov.sample(tDecided)[0]), pose, head), "approver in the picture").toBe(true);
    expect(headHidden(cam, head), "approver unhidden").toBe(false);
    expect(sightClear([cam[0], cam[2]], [head[0], head[2]], [monitorBox(approver)], 0.03, 1), "not behind the monitor").toBe(true);
    expect(norm(sub(cam, head)), "approver near").toBeLessThan(DECIDER_NEAR_M);
    expect(facing, "approver's face towards the camera").toBeLessThan(DECIDER_FACE_DEG);
  }

  // One clock, forward only: each moment happens while its shot is on, and the clock never jumps during one.
  for (const x of story) {
    const a = p.missionAt(x.start);
    const b = p.missionAt(x.end);
    expect(a, x.beat).not.toBeNull();
    expect(a!, x.beat).toBeLessThanOrEqual(x.at!);
    expect(b!, x.beat).toBeGreaterThanOrEqual(x.at!);
  }
  const seeks = p.cues.filter((c) => c.kind === "seek");
  for (const c of seeks) {
    for (const x of story) expect(c.at > x.start && c.at < x.end, `seek at ${c.at} inside ${x.beat}`).toBe(false);
    expect(c.tMs).toBeGreaterThan(p.missionAt(c.at - 1e-3) ?? 0);
  }
  expect(p.cues.filter((c) => c.kind === "start")).toHaveLength(1);
  let last = -1;
  for (let t = 0; t <= p.duration; t += 0.05) {
    const mt = p.missionAt(t);
    if (mt === null) { expect(last).toBe(-1); continue; }
    expect(mt).toBeGreaterThanOrEqual(last);
    last = mt;
  }

  // Each moment is framed on the floor of one of the people it is about, where they are then.
  for (const x of story) {
    const at = stateAt(s, m, p.missionAt((x.start + x.end) / 2)!);
    const floors = x.people.map((id) => liveAnchor(at, findPerson(s, id)!).floor);
    expect(floors, x.beat).toContain(floorOf(x.from.position[1]));
  }

  // …with a clear foreground: nothing low (a counter, a credenza, a desk) 1–3 m from the lens in the lower third.
  for (const x of story) {
    const f = floorOf(x.from.position[1]);
    const seats = x.people.map((id) => findPerson(s, id)!).map((q): [number, number] => [q.workstation.position[0], q.workstation.position[2]]);
    const boxes = obstaclesOn(stateAt(s, m, x.at!), f);
    for (const pose of [x.from, x.to]) expect(foregroundClear(pose, boxes, tourLens(VIEW.width, VIEW.height, x.fov), seats, floorY(f)), `${x.beat}: foreground`).toBe(true);
  }

  // Never inside anything, where everything is at that moment.
  const hits: string[] = [];
  const q: number[] = [];
  for (let t = 0; t <= p.duration; t += 1 / 30) {
    p.pos.sample(t, q);
    const mt = p.missionAt(t);
    const why = cameraBlocked([q[0], q[1], q[2]], worldOf(mt === null ? s : stateAt(s, m, mt)));
    if (why) hits.push(`${t.toFixed(2)} s (${p.beatAt(t)}): ${why}`);
  }
  expect(hits.slice(0, 5)).toEqual([]);

  // Captions: few, in order, apart, inside the tour.
  expect(p.captions.length).toBeLessThanOrEqual(6);
  for (let i = 0; i < p.captions.length; i++) {
    const c = p.captions[i];
    expect(c.to).toBeGreaterThan(c.from);
    expect(c.to).toBeLessThanOrEqual(p.duration + 1e-6);
    if (i) expect(c.from).toBeGreaterThanOrEqual(p.captions[i - 1].to - 1e-6);
  }
  expect(p.captions.map((c) => c.id)).toEqual(expect.arrayContaining(["arrival", "approval", "result"]));
}

// Film review (intro at 16 s): a distorted head cut off in the foreground of the glide, the camera skimming a worker.
describe("no head passes across the near plane of the tour's way", () => {
  it("keeps every head in the picture at least NEAR_HEAD_M from the lens indoors, the hero mission's further", () => {
    for (const m of s0.missions) {
      const s = { ...s0, missionId: m.id };
      const p = plan(m);
      let nearest = Infinity;
      let where = "";
      for (let t = ENTRANCE_T; t < p.duration; t += 0.1) {
        const pos = p.pos.sample(t) as Vec3;
        const mt = p.missionAt(t);
        const at = mt === null ? s : stateAt(s, m, mt);
        const pose = { position: pos, target: p.tgt.sample(t) as Vec3 };
        const lens = tourLens(VIEW.width, VIEW.height, p.fov.sample(t)[0]);
        for (const q of peopleOf(at)) {
          const a = liveAnchor(at, q);
          if (a.floor !== floorOf(pos[1])) continue;
          const on = screenOf(lens, pose, a.head);
          if (!on || on[0] < 0 || on[0] > VIEW.width || on[1] < VIEW.height * LETTERBOX || on[1] > VIEW.height * (1 - LETTERBOX)) continue;
          const d = norm(sub(a.head, pos));
          if (d < nearest) { nearest = d; where = `${q.id} at ${t.toFixed(1)} s (${p.beatAt(t)})`; }
        }
      }
      expect(nearest, `${m.id}: ${where}`).toBeGreaterThanOrEqual(m.id === s0.missions[0].id ? NEAR_HEAD_HERO_M : NEAR_HEAD_M);
    }
  }, 60_000);
});

/** Measured with the way's bends round people (ways.dodged, glide.glideCorners): 1.3 m at the worst before, on m_hr. */
const NEAR_HEAD_M = 1.4;
const NEAR_HEAD_HERO_M = 2.3;

function checkCamera(p: TourPlan): void {
  const pos = (t: number) => p.pos.sample(t);
  const dir = (t: number) => unit(sub(p.tgt.sample(t), p.pos.sample(t)));
  const fov = (t: number) => p.fov.sample(t);
  const joins = p.keys.slice(1, -1).map((k) => k.t);

  // C2: no spike in velocity or acceleration at any join, against the most they change anywhere else.
  for (const [name, at] of [["position", pos], ["view direction", dir], ["lens", fov]] as const) {
    const { dv, da, worstJoin } = joinSpikes(at, joins, 0, p.duration, 0.01);
    expect(dv, `${name} velocity at ${worstJoin}`).toBeLessThan(1.5);
    expect(da, `${name} acceleration at ${worstJoin}`).toBeLessThan(1.5);
  }

  // At rest on the tower, at rest on the overview with its lens.
  expect(norm(sub(pos(0), EXTERIOR_KEYS[0].pos))).toBeLessThan(1e-9);
  expect(norm(p.pos.velocity(0))).toBeLessThan(1e-9);
  expect(norm(sub(pos(p.duration), OVERVIEW_KEY.pos))).toBeLessThan(1e-9);
  expect(norm(sub(p.tgt.sample(p.duration), OVERVIEW_KEY.tgt))).toBeLessThan(1e-9);
  expect(fov(p.duration)[0]).toBeCloseTo(OVERVIEW_KEY.fov, 9);
  for (const tr of [p.pos, p.tgt, p.fov]) {
    expect(norm(tr.velocity(p.duration))).toBeLessThan(1e-9);
    expect(norm(tr.acceleration(p.duration))).toBeLessThan(1e-9);
  }

  // Calm: the view pans at most 65°/s; indoors the camera never jolts (60 m/s² is a 0.5 m swerve at walking pace).
  let pan = 0;
  let panAt = "";
  let jolt = 0;
  let joltAt = "";
  for (let t = 0.02; t < p.duration - 0.02; t += 0.02) {
    const turn = (norm(sampled(dir, t).v) * 180) / Math.PI;
    if (turn > pan) { pan = turn; panAt = `${t.toFixed(2)} s (${p.beatAt(t)})`; }
    const q = pos(t);
    if (t > ENTRANCE_T && insidePlate(q as Vec3)) {
      const a = norm(p.pos.acceleration(t));
      if (a > jolt) { jolt = a; joltAt = `${t.toFixed(2)} s (${p.beatAt(t)})`; }
    }
  }
  expect(pan, `pan at ${panAt}`).toBeLessThan(65);
  expect(jolt, `jolt at ${joltAt}`).toBeLessThan(60);

  // Never at the floor (the showcase render dived onto the carpet at 15.8–19.5 s): the view tilts at most
  // PITCH_DOWN_DEG down and PITCH_UP_DEG up, and the centre of the frame is on the building from outside (its
  // ray goes through the tower) and on the people and the room from inside (its ray meets the camera's own
  // floor no nearer than CENTRE_FLOOR_M: at eye level that is a desk row away, not the carpet at one's feet).
  const off: string[] = [];
  for (let t = 0; t <= p.duration; t += 0.02) {
    const q = pos(t) as Vec3;
    const d = dir(t);
    const pitch = (Math.asin(Math.max(-1, Math.min(1, d[1]))) * 180) / Math.PI;
    if (pitch < -PITCH_DOWN_DEG || pitch > PITCH_UP_DEG) off.push(`${t.toFixed(2)} s (${p.beatAt(t)}): pitch ${pitch.toFixed(1)}°`);
    if (insidePlate(q)) {
      const h = q[1] - floorY(floorOf(q[1]));
      const toFloor = d[1] < 0 ? h / -d[1] : Infinity;
      if (toFloor < CENTRE_FLOOR_M) off.push(`${t.toFixed(2)} s (${p.beatAt(t)}): centre on the floor ${toFloor.toFixed(1)} m ahead`);
    } else if (!rayHitsTower(q, d)) off.push(`${t.toFixed(2)} s (${p.beatAt(t)}): centre off the building`);
  }
  expect(off.slice(0, 5)).toEqual([]);
}

/** The calm tilt of the tour's view, degrees. */
const PITCH_DOWN_DEG = 20;
const PITCH_UP_DEG = 10;
/** Indoors, the centre of the frame meets the floor no nearer than this (m). */
const CENTRE_FLOOR_M = 6;
/** The HQ tower from the ground to its spire (IntroExterior), as a box. */
const TOWER_TOP_M = 125;
function rayHitsTower(o: Vec3, d: readonly number[]): boolean {
  const lo = [-TOWER_W / 2, 0, -TOWER_D / 2];
  const hi = [TOWER_W / 2, TOWER_TOP_M, TOWER_D / 2];
  let near = 0;
  let far = Infinity;
  for (let i = 0; i < 3; i++) {
    if (Math.abs(d[i]) < 1e-9) { if (o[i] < lo[i] || o[i] > hi[i]) return false; continue; }
    const a = (lo[i] - o[i]) / d[i];
    const b = (hi[i] - o[i]) / d[i];
    near = Math.max(near, Math.min(a, b));
    far = Math.min(far, Math.max(a, b));
  }
  return near <= far;
}

describe("the intro tour, for every scripted mission", () => {
  for (const m of s0.missions) {
    describe(m.id, () => {
      const p = plan(m);
      it("tells the mission's story on its own clock, with its own people, inside 40–50 s", () => checkMissionTour(p, m, { ...s0, missionId: m.id }));
      it("moves on one C2 track, calm, and settles on the overview", () => checkCamera(p));
    });
  }
});

describe("the intro tour, for a mission done by other people", () => {
  const m = withOtherPeople(s0.missions[0], s0);
  const state = { ...s0, missions: [...s0.missions, m] };
  const p = plan(m, state);
  it("is a valid tour of their work, framed on their floors", () => {
    checkMissionTour(p, m, { ...state, missionId: m.id });
    const filmed = new Set(p.shots.flatMap((x) => x.people));
    for (const id of filmed) expect(peopleIn(s0.missions[0]).has(id), id).toBe(false);
  });
  it("moves on one C2 track, calm, and settles on the overview", () => checkCamera(p));
});

describe("the intro tour with no mission (Live Mode)", () => {
  const p = plan(null, { ...s0, mode: "live" });
  it("tours the building alone: no mission, no clock cues, no mission captions", () => {
    expect(p.missionId).toBeNull();
    expect(p.cues).toEqual([]);
    expect(p.shots.map((x) => x.beat).join(" ")).toMatch(/^tower entry (rise )?glide pullback section overview$/);
    expect(p.captions.map((c) => c.id).every((id) => id === "entry" || id === "glide")).toBe(true);
    expect(p.missionAt(p.duration)).toBeNull();
  });
  it("moves on one C2 track, calm, and settles on the overview", () => checkCamera(p));
});

/**
 * The share of the frame's width (0..1) the stair's flights take at tour second `t`: each flight sampled across its width,
 * along its length, from its stringer to its handrail; a column of the frame counts when any slice of a flight spans it.
 */
function stairShare(p: TourPlan, t: number): number {
  const pos = p.pos.sample(t) as Vec3;
  const tgt = p.tgt.sample(t) as Vec3;
  const lens = tourLens(VIEW.width, VIEW.height, p.fov.sample(t)[0]);
  const cols = new Set<number>();
  for (const f of FLIGHTS) {
    const [y0, y1] = [floorY(f.from), floorY((f.from + 1) as FloorIndex)];
    for (let v = 0; v <= 1.0001; v += 0.02) {
      const xs: number[] = [];
      for (const u of [-0.5, 0, 0.5]) for (const h of [-0.3, 0, 1]) {
        const at = screenOf(lens, { position: pos, target: tgt }, [f.x + u * FLIGHT_W, y0 + (y1 - y0) * v + h, f.zBottom + (f.zTop - f.zBottom) * v]);
        if (at && at[1] >= 0 && at[1] <= VIEW.height) xs.push(Math.max(0, Math.min(VIEW.width - 1, at[0])));
      }
      if (xs.length < 2) continue;
      for (let c = Math.floor((Math.min(...xs) / VIEW.width) * 100); c <= Math.floor((Math.max(...xs) / VIEW.width) * 100); c++) cols.add(c);
    }
  }
  return cols.size / 100;
}

// final-fix review (intro 02, the lobby, captured at the entry's end + 0.4 s): the stair took the left third of the frame (46–48 %
// of its width from the entry key on, the camera on the entrance's centre line looking back past the stair's side). The camera
// comes in right of it and rises looking back past it: the stair stays a band at the left edge through the lobby.
describe("the lobby beat keeps the stair at the side", () => {
  it("leaves the stair at most a quarter of the frame's width, from the entry key until the camera is out of the lobby", () => {
    for (const m of s0.missions) {
      const p = plan(m);
      const entry = p.shots.find((x) => x.beat === "entry")!;
      for (let dt = 0; dt <= 1.6; dt += 0.2) expect(stairShare(p, entry.end + dt), `${m.id} at ${(entry.end + dt).toFixed(1)} s`).toBeLessThanOrEqual(0.25);
    }
  });

  // Round 2 (intro 02 at the entry's end + 0.4 s): coming in right of the stair, the glass lift beside the atrium took the
  // right third (64–100 % of the width), its panes doubling the floor in reflections. Both stay bands at the edges.
  it("leaves the glass lift at most a quarter of the frame's width over the same span", () => {
    for (const m of s0.missions) {
      const p = plan(m);
      const entry = p.shots.find((x) => x.beat === "entry")!;
      for (let dt = 0; dt <= 1.6; dt += 0.2) expect(liftShare(p, entry.end + dt), `${m.id} at ${(entry.end + dt).toFixed(1)} s`).toBeLessThanOrEqual(0.25);
    }
  });
});

/** The share of the frame's width (0..1) the ground floor's glass lift shaft takes at tour second `t` (its box, floor to ceiling). */
function liftShare(p: TourPlan, t: number): number {
  const pos = p.pos.sample(t) as Vec3;
  const tgt = p.tgt.sample(t) as Vec3;
  const lens = tourLens(VIEW.width, VIEW.height, p.fov.sample(t)[0]);
  const cols = new Set<number>();
  for (let u = 0; u <= 1.0001; u += 0.05) for (const [ax, az, bx, bz] of [[LIFT.minX, LIFT.minZ, LIFT.minX, LIFT.maxZ], [LIFT.minX, LIFT.maxZ, LIFT.maxX, LIFT.maxZ], [LIFT.maxX, LIFT.maxZ, LIFT.maxX, LIFT.minZ], [LIFT.minX, LIFT.minZ, LIFT.maxX, LIFT.minZ]]) {
    const xs: number[] = [];
    for (const y of [0.1, 1.5, CEILING_CLEAR - 0.1]) {
      const at = screenOf(lens, { position: pos, target: tgt }, [ax + (bx - ax) * u, y, az + (bz - az) * u]);
      if (at && at[1] >= 0 && at[1] <= VIEW.height && at[0] >= 0 && at[0] <= VIEW.width) xs.push(at[0]);
    }
    for (const x of xs) cols.add(Math.floor((x / VIEW.width) * 100));
  }
  if (!cols.size) return 0;
  return (Math.max(...cols) - Math.min(...cols) + 1) / 100;
}
