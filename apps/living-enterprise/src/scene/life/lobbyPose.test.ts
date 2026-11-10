// @vitest-environment node
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { DEMO_LOBBY_STAFF, lobbyAt, lobbyVisitsOf, type VisitorFrame } from "@/demo/lobby";
import { blockedAt, floorObstacles } from "../floorplan";
import { HALF_D, RECEPTION } from "../building/plan";
import { DESK_STAND, ENTRANCE, OUTSIDE, deskReply, lobbyRoutes, visitorPose } from "./lobbyPose";

const people = [...DEMO_WORKERS, ...DEMO_HUMANS, ...DEMO_LOBBY_STAFF];
const boxes = floorObstacles(people, DEPARTMENTS, 0);
const dist = (a: { x: number; z: number }, b: { x: number; z: number }) => Math.hypot(a.x - b.x, a.z - b.z);

function frames(): { missionId: string; tMs: number; f: VisitorFrame }[] {
  const out: { missionId: string; tMs: number; f: VisitorFrame }[] = [];
  for (const m of DEMO_MISSIONS) for (let t = 0; t < m.durationMs; t += 1_000) for (const f of lobbyAt(m, t).visitors) out.push({ missionId: m.id, tMs: t, f });
  return out;
}

describe("the lobby's visitors on the ground floor's aisles (spec R-22)", () => {
  it("every mission has visitors, and every kind of visit has a route that reaches the counter, the host and the door", () => {
    for (const m of DEMO_MISSIONS) {
      const visits = lobbyVisitsOf(m);
      expect(visits.length, m.id).toBeGreaterThan(3);
      for (const v of visits) {
        const r = lobbyRoutes(v, people, DEPARTMENTS);
        expect(dist({ x: r.in.points[0][0], z: r.in.points[0][1] }, { x: OUTSIDE[0], z: OUTSIDE[1] })).toBeLessThan(1e-9);
        const end = r.in.points[r.in.points.length - 1];
        expect(dist({ x: end[0], z: end[1] }, { x: DESK_STAND[0], z: DESK_STAND[1] })).toBeLessThan(1e-9);
        const out = r.out.points[r.out.points.length - 1];
        expect(dist({ x: out[0], z: out[1] }, { x: OUTSIDE[0], z: OUTSIDE[1] })).toBeLessThan(1e-9);
        expect(!!r.toHost).toBe(v.hostId !== null);
      }
    }
  });

  it("is a pure function of the mission clock: the same moment, the same pose", () => {
    const sample = frames().filter((_, i) => i % 37 === 0);
    expect(sample.length).toBeGreaterThan(30);
    for (const { f } of sample) {
      const r = lobbyRoutes(f.visit, people, DEPARTMENTS);
      expect(visitorPose(f, r)).toEqual(visitorPose({ ...f }, r));
    }
  });

  it("nobody walks through the counter, a desk or a sofa: every walking pose inside the building is clear of the obstacles", () => {
    let walking = 0;
    for (const { missionId, tMs, f } of frames()) {
      const p = visitorPose(f, lobbyRoutes(f.visit, people, DEPARTMENTS));
      if (p.activity !== "walking" || p.z > HALF_D - 0.5) continue;
      walking++;
      expect(blockedAt(p.x, p.z, boxes, 0.15), `${missionId} ${tMs} ${f.visit.id} at ${p.x.toFixed(2)},${p.z.toFixed(2)}`).toBe(false);
    }
    expect(walking).toBeGreaterThan(200);
  });

  it("moves continuously: no jump between two frames a second apart beyond a brisk walk", () => {
    for (const m of DEMO_MISSIONS) {
      let prev = new Map<string, { x: number; z: number }>();
      for (let t = 0; t < m.durationMs; t += 1_000) {
        const now = new Map<string, { x: number; z: number }>();
        for (const f of lobbyAt(m, t).visitors) {
          const p = visitorPose(f, lobbyRoutes(f.visit, people, DEPARTMENTS));
          now.set(f.visit.id, p);
          const before = prev.get(f.visit.id);
          // 1 s of mission time is a quarter of a second at the default speed: at most ~6 m of the longest walk in a second.
          if (before) expect(dist(before, p), `${m.id} ${t} ${f.visit.id}`).toBeLessThan(0.9);
        }
        prev = now;
      }
    }
  });

  it("customers come to the counter, stand in front of it facing the front desk, and leave by the entrance", () => {
    const customer = frames().find(({ f }) => f.visit.visitor === "customer" && f.phase === "at-desk")!.f;
    const p = visitorPose(customer, lobbyRoutes(customer.visit, people, DEPARTMENTS));
    expect(p).toMatchObject({ x: DESK_STAND[0], z: DESK_STAND[1], stand: 1 });
    expect(Math.abs(Math.cos(p.yaw) + 1)).toBeLessThan(1e-9); // yaw π: facing -z, at the counter
    expect(p.z).toBeGreaterThan(RECEPTION.z + RECEPTION.d / 2);
    const last = frames().filter(({ f }) => f.visit.id === customer.visit.id && f.phase === "leaving").pop()!;
    const q = visitorPose(last.f, lobbyRoutes(last.f.visit, people, DEPARTMENTS));
    expect(q.z).toBeGreaterThan(ENTRANCE[1] - 1);
  });

  it("a visitor with papers carries them to the Legal & Labour lead, hands them over, and leaves empty-handed", () => {
    const papers = frames().filter(({ f }) => f.visit.hostId === "h_labour");
    expect(papers.length).toBeGreaterThan(5);
    const poses = (phase: VisitorFrame["phase"]) => papers.filter(({ f }) => f.phase === phase).map(({ f }) => visitorPose(f, lobbyRoutes(f.visit, people, DEPARTMENTS)));
    expect(poses("arriving").every((p) => p.carrying)).toBe(true);
    expect(poses("to-host").every((p) => p.carrying)).toBe(true);
    expect(poses("with-host").some((p) => p.activity === "handing")).toBe(true);
    expect(poses("leaving").every((p) => !p.carrying)).toBe(true);
    // At the lead's desk the visitor stands within conversational distance of the lead.
    const lead = DEMO_HUMANS.find((h) => h.id === "h_labour")!;
    for (const p of poses("with-host")) expect(Math.hypot(p.x - lead.workstation.position[0], p.z - lead.workstation.position[2])).toBeLessThan(1.6);
  });

  it("the front desk answers in the second half of the stay at the counter, and only then", () => {
    const all = frames();
    const atDesk = all.filter(({ f }) => f.phase === "at-desk");
    expect(atDesk.some(({ f }) => deskReply(f) !== null)).toBe(true);
    for (const { f } of atDesk) expect(deskReply(f) !== null).toBe(f.progress >= 0.5);
    for (const { f } of all.filter(({ f: g }) => g.phase !== "at-desk")) expect(deskReply(f)).toBeNull();
    // The visitor says their line only in the first half.
    for (const { f } of atDesk) expect(visitorPose(f, lobbyRoutes(f.visit, people, DEPARTMENTS)).speech !== null).toBe(f.progress < 0.5);
  });
});
