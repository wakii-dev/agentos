// @vitest-environment node
/**
 * What the visual review asked of the tour's frames (intro 02, intro 04), measured from the geometry through the tour's own lens:
 *  - the work between two colleagues on one floor stays in the middle of the picture for its flight, both people in the picture,
 *    the nearer of them large;
 *  - the lobby's "step into the office" frame holds the company's name on the back wall with a clear sight line, little ceiling,
 *    and no low furniture filling the middle of the lower picture.
 */
import { BRAND_SIGNS } from "../companyBoard";
import { describe, expect, it } from "vitest";
import "../building/walkable";
import type { Vec3 } from "@/domain/types";
import { CEILING_CLEAR, floorOf } from "@/engine/levels";
import { DEFAULT_SPEED, useStore } from "@/engine/store";
import { framesHead, screenOf } from "../cameraShots";
import { fixtureRect, fixturesOn } from "../building/plan";
import { PLANT_SPOTS } from "../floorplan";
import { ENTRANCE_T, LOBBY_AIM, LOBBY_EYE, LOBBY_FOV } from "../introPath";
import { liveAnchor } from "../liveAnchor";
import { packetPoint } from "../packets/route";
import { missionHandoffsOf } from "../packets/timeline";
import { routeOf } from "../packets/where";
import { findPerson, peopleOf } from "../people";
import { stateAt, tourLens } from "./moments";
import { planTour } from "./tour";

const VIEW = { width: 1440, height: 900 };
const s0 = useStore.getState();

describe("a packet's frame", () => {
  const cases = s0.missions.flatMap((m) => {
    const s = { ...s0, missionId: m.id };
    const p = planTour({ state: s, mission: m, speed: DEFAULT_SPEED, view: VIEW });
    return p.shots.filter((x) => x.beat === "arrival" || x.beat === "handoff" || x.beat === "continue").flatMap((x) => {
      const at = stateAt(s, m, x.at! + 2000);
      const [a, b] = x.people.map((id) => findPerson(s, id)!);
      const packet = missionHandoffsOf(at).find((q) => q.link.from === a.id && q.link.to === b.id);
      const route = packet ? routeOf(at, packet) : null;
      if (!route || route.shaft || liveAnchor(at, a).floor !== liveAnchor(at, b).floor) return [];
      return [{ id: `${m.id} ${x.beat} ${a.id}>${b.id}`, x, at, a, b, route }];
    });
  });

  it("has same-floor flights to check, on every mission's arrival but the one whose work leaves the floor", () => {
    expect(cases.filter((c) => c.x.beat === "arrival").length).toBeGreaterThanOrEqual(s0.missions.length - 1);
  });

  it("keeps the flight inside the picture and near its middle, with both colleagues framed and one of them large", () => {
    const bad: string[] = [];
    for (const { id, x, at, a, b, route } of cases) {
      const lens = tourLens(VIEW.width, VIEW.height, x.fov);
      const [ha, hb] = [liveAnchor(at, a).head, liveAnchor(at, b).head];
      if (!framesHead(lens, x.from, ha) || !framesHead(lens, x.from, hb)) bad.push(`${id}: a colleague out of the picture`);
      const [cx, , cz] = x.from.position;
      const near = Math.min(Math.hypot(ha[0] - cx, ha[2] - cz), Math.hypot(hb[0] - cx, hb[2] - cz));
      if (near > MAX_NEAR_M) bad.push(`${id}: nearest colleague ${near.toFixed(1)} m`);
      for (const u of [0.25, 0.5, 0.75]) {
        const q = packetPoint(route, u, 1, 0, { x: 0, y: 0, z: 0 });
        const on = screenOf(lens, x.from, [q.x, q.y, q.z]);
        if (!on || Math.abs(on[0] - VIEW.width / 2) > VIEW.width * MID_W || Math.abs(on[1] - VIEW.height / 2) > VIEW.height * MID_H) bad.push(`${id}: at ${u} the packet at ${on?.map(Math.round).join(",")}`);
      }
    }
    expect(bad).toEqual([]);
  });
});

// Second review of intro 04: the page at the centre, but the colleagues small and larger bystanders. The receiver is the large figure.
describe("a packet's frame is about the receiver", () => {
  it("films every arrival but the one that leaves the floor from near them: within RECEIVER_MAX_M, nearly nobody else as large", () => {
    let rivals = 0;
    let n = 0;
    for (const m of s0.missions) {
      const s = { ...s0, missionId: m.id };
      const x = planTour({ state: s, mission: m, speed: DEFAULT_SPEED, view: VIEW }).shots.find((q) => q.beat === "arrival");
      if (!x) continue;
      const at = stateAt(s, m, x.at! + 2000);
      const [a, b] = x.people.map((id) => findPerson(s, id)!);
      const [ha, hb] = [liveAnchor(at, a), liveAnchor(at, b)];
      if (ha.floor !== hb.floor) continue;
      n++;
      const d = (h: readonly number[]) => Math.hypot(h[0] - x.from.position[0], h[1] - x.from.position[1], h[2] - x.from.position[2]);
      expect(d(hb.head), `${m.id} receiver`).toBeLessThanOrEqual(RECEIVER_MAX_M);
      const lens = tourLens(VIEW.width, VIEW.height, x.fov);
      for (const p of peopleOf(at)) {
        if (p.id === a.id || p.id === b.id) continue;
        const q = liveAnchor(at, p);
        const on = screenOf(lens, x.from, q.head);
        if (q.floor === hb.floor && on && on[0] >= 0 && on[0] <= VIEW.width && on[1] >= 0 && on[1] <= VIEW.height && d(q.head) < d(hb.head) * 1.15) rivals++;
      }
    }
    expect(n).toBeGreaterThanOrEqual(s0.missions.length - 1);
    expect(rivals).toBeLessThanOrEqual(ARRIVAL_RIVALS_MAX);
  });
});

/** Limits at what the receiver's frame measures; before it the nearer colleague was the subject, often the sender seen from behind. */
const RECEIVER_MAX_M = 7;
const ARRIVAL_RIVALS_MAX = 1;
/** The nearest colleague stands within this (m); the flight's middle stays within these shares of the picture from its centre. */
const MAX_NEAR_M = 9;
const MID_W = 0.32;
const MID_H = 0.2;

describe("the lobby's frame", () => {
  const pose = { position: LOBBY_EYE, target: LOBBY_AIM };
  const lens = tourLens(VIEW.width, VIEW.height, LOBBY_FOV);
  /** The company's board on the brand wall (companyBoard.ts BRAND_SIGNS, its face), and the height things reach. */
  const PLATE = { x: BRAND_SIGNS.board.x, y: BRAND_SIGNS.board.y, z: BRAND_SIGNS.z + 0.07, w: BRAND_SIGNS.board.w };
  const HEIGHT: Record<string, number> = { planter: 2.2, sofa: 0.85, armchair: 0.85, coffeeTable: 0.5 };

  it("is the tour's own key at the entrance", () => {
    const m = s0.missions[0];
    const p = planTour({ state: { ...s0, missionId: m.id }, mission: m, speed: DEFAULT_SPEED, view: VIEW });
    expect(p.pos.sample(ENTRANCE_T)).toEqual(LOBBY_EYE);
    expect(floorOf(LOBBY_EYE[1])).toBe(0);
  });

  it("holds the company's name, whole, at least 110 px wide, with a clear sight line", () => {
    const [l, r] = [screenOf(lens, pose, [PLATE.x - PLATE.w / 2, PLATE.y, PLATE.z])!, screenOf(lens, pose, [PLATE.x + PLATE.w / 2, PLATE.y, PLATE.z])!];
    expect(l[0]).toBeGreaterThan(VIEW.width * 0.06);
    expect(r[0]).toBeLessThan(VIEW.width * 0.94);
    expect(l[1]).toBeGreaterThan(VIEW.height * 0.1 + 20);
    expect(r[0] - l[0]).toBeGreaterThanOrEqual(110);
    const blocked: string[] = [];
    for (const u of [0, 0.5, 1]) for (let v = 0.03; v < 1; v += 0.01) {
      const q: Vec3 = [LOBBY_EYE[0] + (PLATE.x + (u - 0.5) * PLATE.w - LOBBY_EYE[0]) * v, LOBBY_EYE[1] + (PLATE.y - LOBBY_EYE[1]) * v, LOBBY_EYE[2] + (PLATE.z - LOBBY_EYE[2]) * v];
      for (const f of fixturesOn(0)) {
        const b = fixtureRect(f);
        if (q[1] < (HEIGHT[f.kind] ?? 1.15) && q[0] > b.minX && q[0] < b.maxX && q[2] > b.minZ && q[2] < b.maxZ) blocked.push(`${f.kind}@${f.x},${f.z}`);
      }
      for (const [x, , z] of PLANT_SPOTS) if (q[1] < 2.4 && Math.hypot(q[0] - x, q[2] - z) < 0.6) blocked.push(`plant@${x},${z}`);
    }
    expect([...new Set(blocked)]).toEqual([]);
  });

  it("leaves at most a fifth of the picture to the ceiling", () => {
    const y = screenOf(lens, pose, [LOBBY_EYE[0], CEILING_CLEAR, -20])![1];
    expect((y - VIEW.height * 0.1) / (VIEW.height * 0.8)).toBeLessThanOrEqual(0.2);
  });

  it("has less low furniture in the lower picture than the frame the review rejected, on the track too, as it moves in", () => {
    const [L, R, T, B] = [VIEW.width * 0.28, VIEW.width * 0.72, VIEW.height * 0.5, VIEW.height * 0.9];
    const m = s0.missions[0];
    const track = planTour({ state: { ...s0, missionId: m.id }, mission: m, speed: DEFAULT_SPEED, view: VIEW });
    const at = (t: number) => ({ p: { position: track.pos.sample(t) as Vec3, target: track.tgt.sample(t) as Vec3 }, l: tourLens(VIEW.width, VIEW.height, track.fov.sample(t)[0]) });
    const coverOf = (p: { position: Vec3; target: Vec3 }, l: typeof lens) => {
      let cover = 0;
      for (const f of fixturesOn(0)) {
        const b = fixtureRect(f);
        const on = [[b.minX, b.minZ], [b.maxX, b.minZ], [b.minX, b.maxZ], [b.maxX, b.maxZ]].flatMap(([x, z]) => [[x, 0, z], [x, HEIGHT[f.kind] ?? 1.15, z]]).map((c) => screenOf(l, p, c));
        if (on.some((c) => !c)) continue;
        const xs = on.map((c) => c![0]);
        const ys = on.map((c) => c![1]);
        cover += Math.max(0, Math.min(Math.max(...xs), R) - Math.max(Math.min(...xs), L)) * Math.max(0, Math.min(Math.max(...ys), B) - Math.max(Math.min(...ys), T));
      }
      return cover;
    };
    // The rejected key (intro 02): from (0.8, 2.3, 14) towards (3, 1.6, 4), lens 44.
    const rejected = coverOf({ position: [0.8, 2.3, 14], target: [3, 1.6, 4] }, tourLens(VIEW.width, VIEW.height, 44));
    expect(coverOf(pose, lens)).toBeLessThan(rejected);
    // The second review: captured 0.4 s on, the camera had turned onto the lounge island. Half the rejected frame's, there.
    for (const dt of [0, 0.4]) { const { p, l } = at(ENTRANCE_T + dt); expect(coverOf(p, l), `at +${dt} s`).toBeLessThan(rejected / 2); }
  });
});
