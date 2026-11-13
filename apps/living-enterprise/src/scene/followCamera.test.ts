/**
 * Gate 6B e2e (scene.spec.ts "work packets…"): the follow camera's two-shot put the hero handoff's
 * sender at x ≈ 26 px of 1440, under the nav rail, and its name tag was hidden. Every same-floor
 * handoff of every demo mission must now hold both heads inside the stage's safe area (clear of the
 * nav rail, the header + KPI + pods band, the timeline and the walk dock, with room for a tag), at
 * the shot and at every lean the rig takes towards the travelling packet. Checked with a real
 * THREE camera, independently of the shot code's own projection.
 */
import { afterEach, describe, expect, it } from "vitest";
import * as THREE from "three";
import { DEFAULT_SPEED, useStore } from "@/engine/store";
import { OFFICE } from "@/engine/presets";
import { CEILING_CLEAR, floorY } from "@/engine/levels";
import { BOTTOM_INSET, MARGIN, PANEL_W, PODS_BAND_H, RAIL_W, TOP_BAND_BOTTOM, WALK_DOCK_H } from "@/ui/shell/layout";
import { DW_MID_M, workerAnchor, type Pose } from "./anchors";
import { closeupOf, columnAcross, obstaclesOn, PANEL_SHIFT, stageLens } from "./cameraShots";
import type { PacketWas } from "./CameraRigPacket";
import { followSmoothTime, travellingAim } from "./followLong";
import { stateAt } from "./intro/moments";
import { floorIndexOf, followKey, followShot, foregroundClear, handoffShot, onePersonShot } from "./followCamera";
import { liveAnchor } from "./liveAnchor";
import { findPerson, peopleOf } from "./people";
import { LONG_LINE_M, travellingPacket } from "./packets/timeline";
import { packetWorld } from "./packets/where";

const W = 1440;
const H = 900;
const store = () => useStore.getState();

/** Screen px of a world point for a camera at `pose`, as the stage draws it (fov 48, the panel's view offset). */
function screen(pose: Pose, p: readonly number[], panelOpen = false): [number, number] {
  const cam = new THREE.PerspectiveCamera(48, W / H, 0.25, 1000);
  if (panelOpen) cam.setViewOffset(W, H, PANEL_SHIFT, 0, W, H);
  cam.position.set(...(pose.position as [number, number, number]));
  cam.lookAt(...(pose.target as [number, number, number]));
  cam.updateMatrixWorld();
  const v = new THREE.Vector3(p[0], p[1], p[2]).project(cam);
  return [(v.x * 0.5 + 0.5) * W, (0.5 - v.y * 0.5) * H];
}

/** Inside the safe area, straight from the shell's layout constants. */
function safe([x, y]: [number, number], panelOpen = false): boolean {
  const right = W - MARGIN - (panelOpen ? PANEL_W : 0);
  return x > MARGIN + RAIL_W && x < right && y > TOP_BAND_BOTTOM + PODS_BAND_H && y < H - BOTTOM_INSET - WALK_DOCK_H;
}

/** Every handoff from a digital worker, both ends on one floor, of every mission the store plays (the hero mission included). */
function handoffs() {
  const humans = new Set(store().humans.map((h) => h.id));
  const out: { mission: string; t: number; from: string; to: string }[] = [];
  for (const m of store().missions) for (const e of m.events) {
    if (e.type !== "handoff" || humans.has(e.from)) continue;
    const a = findPerson(store(), e.from);
    const b = findPerson(store(), e.to);
    if (a && b && floorIndexOf(a) === floorIndexOf(b)) out.push({ mission: m.id, t: e.t, from: e.from, to: e.to });
  }
  return out;
}

afterEach(() => { store().setPanelOpen(false); store().reset(); });

/** Exhaustive sweeps over every same-floor handoff of every mission (2–3 s alone): the timeout of this file's other sweep. */
const SWEEP_MS = 30_000;

describe("the follow two-shot frames both ends inside the safe area", () => {
  const all = handoffs();

  it("has same-floor handoffs to check, the hero mission's among them", () => {
    expect(all.length).toBeGreaterThan(0);
    expect(all.some((h) => h.mission === store().missions[0].id && h.from === "w_coordinator")).toBe(true);
  });

  for (const panelOpen of [false, true]) {
    // With the panel open the frame is 412 px narrower: a long line may not fit, but the receiver (the beat's subject) always reads.
    it(`holds ${panelOpen ? "the receiver" : "both heads"} clear of the rail, the bands and the docks (panel ${panelOpen ? "open" : "closed"})`, () => {
      const lens = stageLens(W, H, panelOpen);
      const bad: string[] = [];
      for (const h of all) {
        const a = findPerson(store(), h.from)!;
        const b = findPerson(store(), h.to)!;
        const shot = handoffShot(a, b, obstaclesOn(store(), floorIndexOf(a)), lens);
        for (const p of panelOpen ? [b] : [a, b]) {
          const at = screen(shot, workerAnchor(p).head, panelOpen);
          if (!safe(at, panelOpen)) bad.push(`${h.mission} ${h.from}>${h.to}: ${p.id} at ${at.map((v) => v.toFixed(0)).join(",")}`);
        }
      }
      expect(bad).toEqual([]);
    });
  }

  it("keeps both live heads inside, at the shot and while the aim leans towards the travelling packet", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let checked = 0;
    for (const h of all) {
      store().selectMission(h.mission);
      store().startMission(h.mission);
      store().pause();
      useStore.setState({ intro: "done" });
      // The first moment this handoff's packet is the one travelling (another may still be on its way).
      let t0 = -1;
      for (let t = h.t; t < h.t + 6000 && t0 < 0; t += 200) {
        store().seek(t);
        const p = travellingPacket(store());
        if (p && p.link.from === h.from && p.link.to === h.to) t0 = t;
      }
      if (t0 < 0) continue;
      checked++;
      const key = `handoff|${h.from}|${h.to}`;
      // The shot as placed when the beat starts, and as placed after a seek into it (the e2e seeks to +3 s).
      for (const from of [t0, Math.max(t0, h.t + 3000)]) {
        store().seek(from);
        if (travellingPacket(store())?.link.from !== h.from) continue;
        const shot = followShot(store(), key, 0, lens)!;
        const was: { current: PacketWas | null } = { current: null };
        const aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
        // Over the next 2 s of the beat: where the shot promises to keep both ends.
        for (let t = from; t <= from + 2000; t += 400) {
          store().seek(t);
          const live = travellingPacket(store())?.link.from === h.from;
          const view = live && travellingAim(store(), shot, 0.4, was, aim, lens) ? aim : shot;
          for (const id of [h.from, h.to]) {
            const at = screen(view, liveAnchor(store(), findPerson(store(), id)!).head);
            if (!safe(at)) bad.push(`${h.mission} ${key} shot@+${from - h.t} t+${t - h.t}: ${id} at ${at.map((v) => v.toFixed(0)).join(",")}`);
          }
        }
      }
    }
    console.log(`live heads checked on ${checked} of ${all.length} same-floor handoffs`);
    expect(checked).toBeGreaterThan(all.length / 2);
    expect(bad).toEqual([]);
  }, SWEEP_MS);
});

// KINDS (2026-11-08): an automation worker is a station and never gets up, so a handoff from or to one is
// a packet between two seated ends. The two-shot then held only the two heads, and the packet's aisle route
// swung out of the frame (e2e scene.spec "work packets…": the card at NDC x 1.004). The shot keeps the route
// too, for every handoff: the travelling packet is drawn inside the frame at every moment of its flight.
describe("the travelling packet stays in the frame", () => {
  const all = handoffs();
  const isStation = (id: string) => { const p = findPerson(store(), id); return !!p && "kind" in p && p.kind === "automation"; };

  it("from the moment it leaves until it docks, through the rig's lean towards it, stations included", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let checked = 0;
    let stations = 0;
    const where = { x: 0, y: 0, z: 0 };
    for (const h of all) {
      store().selectMission(h.mission);
      store().startMission(h.mission);
      store().pause();
      useStore.setState({ intro: "done" });
      let t0 = -1;
      for (let t = h.t; t < h.t + 6000 && t0 < 0; t += 200) {
        store().seek(t);
        const p = travellingPacket(store());
        if (p && p.link.from === h.from && p.link.to === h.to) t0 = t;
      }
      if (t0 < 0) continue;
      const key = `handoff|${h.from}|${h.to}`;
      for (const from of [t0, Math.max(t0, h.t + 3000)]) {
        store().seek(from);
        if (travellingPacket(store())?.link.from !== h.from) continue;
        checked++;
        if (isStation(h.from) || isStation(h.to)) stations++;
        const shot = followShot(store(), key, 0, lens)!;
        const was: { current: PacketWas | null } = { current: null };
        const aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
        for (let t = from; t <= from + 2000; t += 400) {
          store().seek(t);
          const p = travellingPacket(store());
          if (!p || p.link.from !== h.from) continue;
          const view = travellingAim(store(), shot, 0.4, was, aim, lens) ? aim : shot;
          if (!packetWorld(store(), p, where)) continue;
          const [x, y] = screen(view, [where.x, where.y, where.z]);
          if (x <= 0 || x >= W || y <= 0 || y >= H) bad.push(`${h.mission} ${key} shot@+${from - h.t} t+${t - h.t}: packet at ${x.toFixed(0)},${y.toFixed(0)}`);
        }
      }
    }
    console.log(`packets checked: ${checked} shots over ${all.length} handoffs, ${stations} with a station at one end`);
    expect(checked).toBeGreaterThan(all.length);
    expect(stations).toBeGreaterThan(0);
    expect(bad).toEqual([]);
  }, SWEEP_MS);
});

// intro-2 review: the result frame of the intro had a counter 1–3 m from the lens over a third of the bottom of the
// picture. The two-shot now refuses a spot with anything low that close in the lower third: put a counter across the
// view 2.7 m in front of each same-floor handoff's shot, and the shot moves to a spot whose foreground is clear,
// checked on the counter's top with a real THREE camera.
describe("the two-shot keeps a clear foreground", () => {
  const all = handoffs();
  const COUNTER = { hx: 1.75, hz: 0.28, top: 1.05 };

  it("moves off a spot with a counter close in the lower third of the picture", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let moved = 0;
    for (const h of all) {
      const a = findPerson(store(), h.from)!;
      const b = findPerson(store(), h.to)!;
      const f = floorIndexOf(a);
      const base = floorY(f);
      const boxes = obstaclesOn(store(), f);
      const seats: [number, number][] = [a, b].map((p) => [p.workstation.position[0], p.workstation.position[2]]);
      const shot = handoffShot(a, b, boxes, lens);
      const fx = shot.target[0] - shot.position[0];
      const fz = shot.target[2] - shot.position[2];
      const l = Math.hypot(fx, fz) || 1;
      const counter = { x: shot.position[0] + (fx / l) * 2.7, z: shot.position[2] + (fz / l) * 2.7, hx: COUNTER.hx, hz: COUNTER.hz, yaw: Math.atan2(fx, fz) };
      const withCounter = [...boxes, counter];
      // The injection really clutters the old spot (else this case proves nothing).
      if (foregroundClear(shot, withCounter, lens, seats, base)) continue;
      moved++;
      const next = handoffShot(a, b, withCounter, lens);
      const c = Math.cos(counter.yaw);
      const s = Math.sin(counter.yaw);
      for (const u of [-1, -0.5, 0, 0.5, 1]) for (const v of [-1, 0, 1]) {
        const p = [counter.x + u * counter.hx * c + v * counter.hz * s, base + COUNTER.top, counter.z - u * counter.hx * s + v * counter.hz * c];
        if (Math.hypot(p[0] - next.position[0], p[2] - next.position[2]) > 3) continue;
        const [x, y] = screen(next, p);
        if (x >= 0 && x <= W && y >= (H * 2) / 3 && y <= H) bad.push(`${h.mission} ${h.from}>${h.to}: counter at ${x.toFixed(0)},${y.toFixed(0)}`);
      }
    }
    expect(moved).toBeGreaterThan(all.length / 3);
    expect(bad).toEqual([]);
  }, SWEEP_MS);
});

// final-look (owner 2026-11-09: no higher-quality model for now; the cameras keep from dwelling on faces): a shot that stays
// on a digital worker (the close-up preset, the mobilising sweep, the follow camera's beat on one worker at work, and the
// tour, which uses the same shots) stands at mid distance, never a face close-up. Every digital worker of the roster, at
// rest and at a moment of every mission they work in.
describe("a camera that dwells on a digital worker stays at mid distance", () => {
  it("closeupOf, the mobilising beat and the follow camera's worker beat stand at least DW_MID_M from the head", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let checked = 0;
    // At rest every digital worker; then each mission's step owners at their step, when the camera is on them.
    const moments: [string, number, string[] | null][] = [["", 0, null], ...store().missions.flatMap((m) => m.steps.map((x): [string, number, string[]] => [m.id, m.events.find((e) => e.type === "step.started" && e.stepId === x.id)?.t ?? 0, [x.workerId]]))];
    for (const [mission, t, ids] of moments) {
      if (mission) { store().startMission(mission); store().pause(); store().seek(t + 1500); useStore.setState({ intro: "done" }); }
      for (const w of store().workers.filter((x) => !ids || ids.includes(x.id))) {
        const head = liveAnchor(store(), w).head;
        const shots: [string, Pose | null][] = [["closeup", closeupOf(w, store())], ["mobilize", followShot(store(), `mobilize|${w.id}`, 0, lens)], ["worker", followShot(store(), `worker|${w.id}`, 0, lens)]];
        for (const [name, shot] of shots) {
          if (!shot) continue;
          checked++;
          const d = Math.hypot(shot.position[0] - head[0], shot.position[1] - head[1], shot.position[2] - head[2]);
          if (d < DW_MID_M - 0.05) bad.push(`${mission || "rest"} ${name} ${w.id}: ${d.toFixed(2)} m`);
        }
      }
    }
    expect(checked).toBeGreaterThan(store().workers.length * 3);
    expect(bad.slice(0, 12)).toEqual([]);
  }, 30_000);
});

// final-fix review (intro 04): a pillar centre frame between the two people of a handoff, the work passing behind it and a
// progress bar drawn on it. The two-shot now prefers a spot with no column across the action (cameraShots.columnAcross).
describe("the two-shot keeps the columns out of the action", () => {
  const lens = stageLens(W, H, false);
  const across = (shot: Pose, a: ReturnType<typeof findPerson>, b: ReturnType<typeof findPerson>) =>
    columnAcross(lens, shot, [workerAnchor(a!).head, workerAnchor(b!).head], floorY(floorIndexOf(a!)));

  it("says a column stands across when it is in front, between the two on the screen; not beside them, nor behind them", () => {
    // Columns stand at x ±10 (floorplan COLUMN_XY). A camera at z 12 looking down -z at two heads either side of x 10, z 0.
    const pose: Pose = { position: [10, 2.5, 12], target: [10, 1.2, 0] };
    expect(columnAcross(lens, pose, [[8, 1.3, -2], [12, 1.3, -2]], 0)).toBe(true);
    // Both heads well to one side of the column: it does not stand between them.
    expect(columnAcross(lens, pose, [[13, 1.3, 8], [15, 1.3, 8]], 0)).toBe(false);
    // The heads nearer than the column (it stands behind them).
    expect(columnAcross(lens, { position: [10, 2.5, 12], target: [10, 1.2, 8] }, [[8, 1.3, 9], [12, 1.3, 9]], 0)).toBe(false);
  });

  it("of the demo's same-floor handoffs, few keep a column across: the tour's and the follow camera's own picks", () => {
    const all = handoffs();
    let follow = 0;
    let tour = 0;
    for (const h of all) {
      const a = findPerson(store(), h.from);
      const b = findPerson(store(), h.to);
      const boxes = obstaclesOn(store(), floorIndexOf(a!));
      if (across(handoffShot(a!, b!, boxes, lens), a, b)) follow++;
      if (across(handoffShot(a!, b!, boxes, lens, undefined, false), a, b)) tour++;
    }
    // Measured before the rule: 13 of the 32 in both. A long line across the floor has no spot without one.
    expect(all.length).toBeGreaterThan(20);
    expect(follow).toBeLessThanOrEqual(9);
    expect(tour).toBeLessThanOrEqual(8);
  });
});

// final-fix review (look/follow, the long handoff): two bystanders cut by the bottom edge, the "Giao việc" pill on one.
describe("a long handoff's follow shot cuts nobody at the bottom edge", () => {
  it("leaves no one else's head within 7 m in the lower 30 % of the frame, for every long same-floor handoff", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    let long = 0;
    for (const m of store().missions) for (const e of m.events) {
      if (e.type !== "handoff") continue;
      const a = findPerson(store(), e.from);
      const b = findPerson(store(), e.to);
      if (!a || !b || floorIndexOf(a) !== floorIndexOf(b)) continue;
      const ha = workerAnchor(a).head;
      const hb = workerAnchor(b).head;
      if (Math.hypot(ha[0] - hb[0], ha[2] - hb[2]) <= 9) continue;
      long++;
      const s = { ...store(), missionId: m.id, tMs: e.t + 500 };
      const shot = handoffShot(a, b, obstaclesOn(s, floorIndexOf(a)), lens, s);
      for (const p of [...s.workers, ...s.humans]) {
        if (p.id === a.id || p.id === b.id || floorIndexOf(p) !== floorIndexOf(a)) continue;
        const h = workerAnchor(p).head;
        if (Math.hypot(h[0] - shot.position[0], h[2] - shot.position[2]) > 7) continue;
        const [x, y] = screen(shot, h);
        if (x >= 0 && x <= W && y >= H * 0.7 && y <= H * 1.05) bad.push(`${m.id} ${e.from}>${e.to}: ${p.id} at ${x.toFixed(0)},${y.toFixed(0)}`);
      }
    }
    expect(long).toBeGreaterThan(5);
    expect(bad).toEqual([]);
  });

  // final-fix review (follow view): "no focal person", the largest figure a bystander. Fewer bystanders on screen stand
  // nearer the lens than the receiver (the beat's subject) than they did before the focus rule (pairShot FOCUS_*).
  it("keeps the receiver the nearest figure on screen as far as it can: few bystanders stand nearer the lens", () => {
    const lens = stageLens(W, H, false);
    let nearer = 0;
    for (const m of store().missions) for (const e of m.events) {
      if (e.type !== "handoff") continue;
      const a = findPerson(store(), e.from);
      const b = findPerson(store(), e.to);
      if (!a || !b || floorIndexOf(a) !== floorIndexOf(b)) continue;
      const ha = workerAnchor(a).head;
      const hb = workerAnchor(b).head;
      if (Math.hypot(ha[0] - hb[0], ha[2] - hb[2]) <= 9) continue;
      const s = { ...store(), missionId: m.id, tMs: e.t + 500 };
      const shot = handoffShot(a, b, obstaclesOn(s, floorIndexOf(a)), lens, s);
      const subjectM = Math.hypot(hb[0] - shot.position[0], hb[2] - shot.position[2]);
      for (const p of [...s.workers, ...s.humans]) {
        if (p.id === a.id || p.id === b.id || floorIndexOf(p) !== floorIndexOf(a)) continue;
        const h = workerAnchor(p).head;
        if (Math.hypot(h[0] - shot.position[0], h[2] - shot.position[2]) >= subjectM - 0.4) continue;
        const [x, y] = screen(shot, h);
        if (x >= 0 && x <= W && y >= 0 && y <= H) nearer++;
      }
    }
    expect(nearer).toBeLessThanOrEqual(FOCUS_TEST_MAX);
  });
});

// Review (look/follow): "no focal person, 5-6 near-equal figures, about 40 % of the frame is ceiling".
describe("a long handoff's follow shot has one focal person and little ceiling", () => {
  const lens = stageLens(W, H, false);
  const longs = () => store().missions.flatMap((m) => m.events.flatMap((e) => {
    if (e.type !== "handoff") return [];
    const a = findPerson(store(), e.from);
    const b = findPerson(store(), e.to);
    if (!a || !b || floorIndexOf(a) !== floorIndexOf(b)) return [];
    const [ha, hb] = [workerAnchor(a).head, workerAnchor(b).head];
    if (Math.hypot(ha[0] - hb[0], ha[2] - hb[2]) <= 9) return [];
    const s = { ...store(), missionId: m.id, tMs: e.t + 500 };
    return [{ id: `${m.id} ${e.from}>${e.to}`, a, b, hb, s, shot: handoffShot(a, b, obstaclesOn(s, floorIndexOf(a)), lens, s) }];
  }));

  it("leaves at most a quarter of the frame to the ceiling", () => {
    const bad: string[] = [];
    let checked = 0;
    for (const { id, a, shot } of longs()) {
      const base = floorY(floorIndexOf(a));
      // The ceiling's far line along the view, 25 m on: everything above it on the screen is ceiling.
      const [fx, fz] = [shot.target[0] - shot.position[0], shot.target[2] - shot.position[2]];
      const l = Math.hypot(fx, fz) || 1;
      const [, y] = screen(shot, [shot.position[0] + (fx / l) * 25, base + CEILING_CLEAR, shot.position[2] + (fz / l) * 25]);
      checked++;
      if (y / H > 0.25) bad.push(`${id}: ${(y / H * 100).toFixed(0)} %`);
    }
    expect(checked).toBeGreaterThan(5);
    expect(bad.length, bad.join("; ")).toBeLessThanOrEqual(LONG_CEILING_OVER_MAX);
  });

  it("draws the receiver at least 15 % larger than any other figure on screen, on most of them", () => {
    let focal = 0;
    let all = 0;
    for (const { a, b, hb, s, shot } of longs()) {
      all++;
      const subjectM = Math.hypot(hb[0] - shot.position[0], hb[2] - shot.position[2]);
      const rival = [...s.workers, ...s.humans].some((p) => {
        if (p.id === a.id || p.id === b.id || floorIndexOf(p) !== floorIndexOf(a)) return false;
        const h = workerAnchor(p).head;
        const [x, y] = screen(shot, h);
        return x >= 0 && x <= W && y >= 0 && y <= H && Math.hypot(h[0] - shot.position[0], h[2] - shot.position[2]) * LARGER < subjectM;
      });
      if (!rival) focal++;
    }
    expect(focal / all).toBeGreaterThanOrEqual(FOCAL_SHARE_MIN);
  });
});

// The second review of the same frame: the measure above read 14 % where the eye read 25-29 %, for it stopped 25 m on and took the
// shot's aim, while the rig leans the aim towards the packet (it lifted the view by up to 6°) and the ceiling runs to the far wall.
// This one takes the frame the rig draws, at every moment of the flight, and the ceiling's line where the view meets the wall: 32 % for
// the hero handoff, as the eye read it, before the receiver's shot (followLong.ts).
describe("a long handoff, in the frame the rig draws over the whole flight", () => {
  const lens = stageLens(W, H, false);
  const s0 = store();
  const flights = s0.missions.flatMap((m) => m.events.flatMap((e) => {
    if (e.type !== "handoff") return [];
    const [a, b] = [findPerson(s0, e.from), findPerson(s0, e.to)];
    if (!a || !b || floorIndexOf(a) !== floorIndexOf(b)) return [];
    const [ha, hb] = [workerAnchor(a).head, workerAnchor(b).head];
    if (Math.hypot(ha[0] - hb[0], ha[2] - hb[2]) <= LONG_LINE_M) return [];
    for (let t = e.t; t < e.t + 6000; t += 200) {
      const at = { ...stateAt(s0, m, t), intro: "done" as const };
      const p = travellingPacket(at);
      if (p?.link.from === e.from && p.link.to === e.to) return [{ id: `${m.id} ${e.from}>${e.to}`, m, t, a, b, at, shot: followShot(at, `handoff|${e.from}|${e.to}`, 0, lens)! }];
    }
    return [];
  }));
  /** Where the ceiling meets the wall the view runs into, in five columns of the picture: the lowest of them, as a share of the height. */
  const ceilingShare = (pose: Pose, base: number) => {
    const [cx, , cz] = pose.position;
    const yaw = Math.atan2(pose.target[0] - cx, pose.target[2] - cz);
    let line = 0;
    for (const off of [-0.5, -0.25, 0, 0.25, 0.5]) {
      const [dx, dz] = [Math.sin(yaw + off), Math.cos(yaw + off)];
      const d = Math.min(dx ? (Math.sign(dx) * OFFICE.width / 2 - cx) / dx : Infinity, dz ? (Math.sign(dz) * OFFICE.depth / 2 - cz) / dz : Infinity);
      line = Math.max(line, screen(pose, [cx + dx * d, base + CEILING_CLEAR, cz + dz * d])[1]);
    }
    return line / H;
  };
  const headsOnScreen = (view: Pose, st: typeof s0, skip: readonly string[], floor: number) => peopleOf(st).filter((p) => !skip.includes(p.id) && floorIndexOf(p) === floor).map((p) => liveAnchor(st, p).head).filter((h) => {
    const [x, y] = screen(view, h);
    return x >= 0 && x <= W && y >= 0 && y <= H;
  });

  it("has them to check", () => expect(flights.length).toBeGreaterThanOrEqual(20));

  it("leaves at most 15 % of the frame to the ceiling, at the shot and at every lean", () => {
    const bad: string[] = [];
    for (const { id, m, t, a, b, shot } of flights) {
      const base = floorY(floorIndexOf(a));
      const was: { current: PacketWas | null } = { current: null };
      const aim: Pose = { position: [0, 0, 0], target: [0, 0, 0] };
      for (let dt = 0; dt < 7000; dt += 400) {
        const q = { ...stateAt(s0, m, t + dt), intro: "done" as const };
        if (travellingPacket(q)?.link.to !== b.id) continue;
        const view = travellingAim(q, shot, 0.4, was, aim, lens) ? aim : shot;
        const share = ceilingShare(view, base);
        if (share > CEILING_MAX) bad.push(`${id} +${dt}: ${(share * 100).toFixed(1)} %`);
      }
    }
    expect(bad).toEqual([]);
  });

  it("has one focal person: the receiver, at a digital worker's mid distance, and nobody else drawn as large on nearly all of them", () => {
    let focal = 0;
    let far = 0;
    for (const { a, b, at, shot } of flights) {
      const head = liveAnchor(at, b).head;
      const d = (h: readonly number[]) => Math.hypot(h[0] - shot.position[0], h[1] - shot.position[1], h[2] - shot.position[2]);
      far += d(head);
      if (!headsOnScreen(shot, at, [a.id, b.id], floorIndexOf(b)).some((h) => d(h) < d(head) * 1.15)) focal++;
    }
    expect(focal / flights.length).toBeGreaterThanOrEqual(FOCAL_FLIGHT_MIN);
    expect(far / flights.length).toBeLessThanOrEqual(FOCAL_MEAN_M);
  });

  // The rig's own smoothing (camera-controls' critically damped spring, AUTO_SMOOTH_TIME) over every shot of every mission: the receiver's
  // shot moves the camera no faster than the old two-shot: its peaks were 26.4 m/s and 358°/s, measured with its code; the longest moves now slow down (followSmoothTime).
  it("moves no faster than the two-shot it replaced", () => {
    const dt = 1 / 30;
    let T = 1.3;
    let peak = 0;
    let turn = 0;
    for (const m of s0.missions) {
      let [key, shot, cam, aim, was]: [string | null, Pose | null, number[], number[], number[] | null] = [null, null, [], [], null];
      const [vp, vt] = [[0, 0, 0], [0, 0, 0]];
      for (let t = 0; t < m.durationMs; t += dt * 1000 * DEFAULT_SPEED) {
        const st = { ...stateAt(s0, m, t), intro: "done" as const };
        const k = followKey(st, 0);
        if (k && k !== key) {
          key = k;
          const next = /^(handoff|worker|approval)/.test(k) ? followShot(st, k, 0, lens) : null;
          if (next) { shot = next; T = cam.length ? followSmoothTime(Math.hypot(next.position[0] - cam[0], next.position[1] - cam[1], next.position[2] - cam[2]), 1.3) : 1.3; if (!cam.length) { cam = [...next.position]; aim = [...next.target]; } }
        }
        if (!shot) continue;
        const [x0, z0] = [cam[0], cam[2]];
        for (let i = 0; i < 3; i++) {
          cam[i] = damp(cam[i], shot.position[i], vp, i, T, dt);
          aim[i] = damp(aim[i], shot.target[i], vt, i, T, dt);
        }
        peak = Math.max(peak, Math.hypot(cam[0] - x0, cam[2] - z0) / dt);
        const l = Math.hypot(aim[0] - cam[0], aim[1] - cam[1], aim[2] - cam[2]) || 1;
        const u = [(aim[0] - cam[0]) / l, (aim[1] - cam[1]) / l, (aim[2] - cam[2]) / l];
        if (was) turn = Math.max(turn, (Math.acos(Math.min(1, u[0] * was[0] + u[1] * was[1] + u[2] * was[2])) / dt) * (180 / Math.PI));
        was = u;
      }
    }
    expect(peak).toBeLessThanOrEqual(21);
    expect(turn).toBeLessThanOrEqual(240);
  }, SWEEP_MS);
});

// Film review (the day replay at 5 s): a low camera on a worker, a neighbour's head cut off at the bottom edge.
describe("a shot asked for one person", () => {
  it("frames them, at a digital worker's mid distance, and cuts no one at the frame's bottom edge", () => {
    const lens = stageLens(W, H, false);
    const bad: string[] = [];
    for (const w of store().workers) {
      const shot = onePersonShot(store(), w, lens);
      const head = liveAnchor(store(), w).head;
      const d = Math.hypot(shot.position[0] - head[0], shot.position[1] - head[1], shot.position[2] - head[2]);
      if (d < DW_MID_M - 0.05) bad.push(`${w.id}: ${d.toFixed(2)} m`);
      if (!safe(screen(shot, head))) bad.push(`${w.id}: not framed`);
      for (const p of peopleOf(store())) {
        if (p.id === w.id || floorIndexOf(p) !== floorIndexOf(w)) continue;
        const h = liveAnchor(store(), p).head;
        const [x, y] = screen(shot, h);
        if (Math.hypot(h[0] - shot.position[0], h[2] - shot.position[2]) < 7 && x >= 0 && x <= W && y >= H * 0.8 && y <= H * 1.05) bad.push(`${w.id}: ${p.id} cut at ${x.toFixed(0)},${y.toFixed(0)}`);
      }
    }
    expect(bad.length, bad.slice(0, 8).join("; ")).toBeLessThanOrEqual(ONE_PERSON_CUT_MAX);
  }, SWEEP_MS);
});

/** One axis of a critically damped spring, as camera-controls steps it. */
function damp(cur: number, goal: number, vel: number[], i: number, T: number, dt: number): number {
  const w = 2 / T;
  const x = w * dt;
  const e = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x);
  const ch = cur - goal;
  const tmp = (vel[i] + w * ch) * dt;
  vel[i] = (vel[i] - w * tmp) * e;
  return goal + (ch + tmp) * e;
}

const LARGER = 1 / 1.15;
const ONE_PERSON_CUT_MAX = 0;
/** Long handoffs that may keep more ceiling than a quarter (the far head under the top band otherwise), and the share with one focal figure, measured with the rule. */
const LONG_CEILING_OVER_MAX = 0;
/** Raised from 0.4 with the receiver's shot (followLong.ts), to what it measures. */
const FOCAL_SHARE_MIN = 0.85;
/** Bystanders nearer than the receiver, summed over every long handoff: 76 before the focus rule, 44 with it (final-fix), at most this with the receiver's shot. */
const FOCUS_TEST_MAX = 2;
/** The review's bar over the same flights; the share of them with nobody else drawn within 15 % of the receiver, and their mean distance (m, 8.1 with the two-shot, whose share with nobody nearer at all was 0.45). */
const CEILING_MAX = 0.15;
const FOCAL_FLIGHT_MIN = 0.9;
const FOCAL_MEAN_M = 5.5;
