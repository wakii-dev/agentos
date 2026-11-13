import { describe, expect, it } from "vitest";
import { useStore } from "@/engine/store";
import { workerAnchor } from "../anchors";
import { floorOf, floorY, type FloorIndex } from "@/engine/levels";
import { obstaclesNow, obstaclesOn } from "../cameraShots";
import { blockedAt } from "../floorplan";
import { peopleOf } from "../people";
import { podOf } from "@/demo/pods";
import { computePacketRoute, DIRECT_Y, PACKET_Y, packetPoint, packetRoute, planAt, routePairs, routeStats, warmPacketRoutes } from "./route";

const s = useStore.getState();
const people = peopleOf(s);
const boxes = obstaclesNow(s);
/** Obstacles of each floor (three floors, Stage 6B): a route on one floor plans round that floor's desks only. */
const perFloor = (f: FloorIndex) => obstaclesOn(s, f);
const floorOfP = (p: (typeof people)[number]) => floorOf(p.workstation.position[1]);
// A spread of pairs on one floor: neighbours, across the floor, and the far corners (between floors: crossFloor.test.ts).
const pairs = people.flatMap((a, i) => people.filter((b, j) => j !== i && floorOfP(a) === floorOfP(b) && (j * 7 + i * 3) % 11 === 0).map((b) => [a, b] as const)).slice(0, 60);

describe("packet route", () => {
  it("starts at the sender's monitor and ends at the receiver's", () => {
    for (const [a, b] of pairs) {
      const r = computePacketRoute(a, b, perFloor);
      const fa = workerAnchor(a).screen;
      const fb = workerAnchor(b).screen;
      expect(r.plan[0]).toEqual([fa[0], fa[2]]);
      expect(r.plan[r.plan.length - 1]).toEqual([fb[0], fb[2]]);
      expect(r.from).toEqual(fa);
      expect(r.to).toEqual(fb);
    }
  });

  it("goes along the aisles: waypoints and the aisle part clear of every desk, column and room", () => {
    const through: string[] = [];
    let aisles = 0;
    for (const [a, b] of pairs) {
      const r = computePacketRoute(a, b, perFloor);
      if (r.direct) continue;
      aisles++;
      expect(r.plan.length).toBeGreaterThanOrEqual(4);
      const fb = perFloor(floorOfP(a));
      for (const [x, z] of r.plan.slice(1, -1)) if (blockedAt(x, z, fb, 0)) through.push(`${a.id}>${b.id} waypoint ${x.toFixed(1)},${z.toFixed(1)}`);
      const pt = { x: 0, z: 0 };
      for (let d = r.aisle[0]; d <= r.aisle[1]; d += 0.2) {
        planAt(r, d / r.length, pt);
        if (blockedAt(pt.x, pt.z, fb, 0)) { through.push(`${a.id}>${b.id} at ${d.toFixed(1)} m`); break; }
      }
    }
    expect(through).toEqual([]);
    // Every sampled pair has an aisle route on this floor (Stage 6A: 0 of all 4 970 pairs fly straight).
    expect(pairs.length - aisles).toBe(0);
  });

  it("gives every pair inside one pod an aisle route: background traffic never flies straight", () => {
    const same = people.flatMap((a) => people.filter((b) => b !== a && podOf(a.id) !== null && podOf(a.id) === podOf(b.id)).map((b) => [a, b] as const));
    // A pod sits on one floor.
    expect(same.filter(([a, b]) => floorOfP(a) !== floorOfP(b))).toEqual([]);
    expect(same.length).toBeGreaterThan(300);
    const direct = same.filter(([a, b]) => computePacketRoute(a, b, perFloor).direct).map(([a, b]) => `${a.id}>${b.id}`);
    expect(direct).toEqual([]);
  }, 60_000);

  it("with no aisle route, flies straight over the partitions instead of through the desks", () => {
    for (const [a, b] of pairs) {
      const r = computePacketRoute(a, b, perFloor);
      const y0 = floorY(floorOfP(a));
      if (!r.direct) { expect(r.cruiseY).toBe(y0 + PACKET_Y); continue; }
      expect(r.plan.length).toBe(2);
      expect(r.cruiseY).toBe(y0 + DIRECT_Y);
      const out = { x: 0, y: 0, z: 0 };
      expect(packetPoint(r, 0.5, 1, 0, out).y).toBeGreaterThan(y0 + 2);
    }
  });

  it("is planned ahead of the frame loop: every mission handoff and every pod pair, warmed into the cache", async () => {
    const want = routePairs(s);
    // Each mission's digital handoffs, and every ordered pair inside a pod.
    const handoffs = s.missions.flatMap((m) => m.events.flatMap((e) => (e.type === "handoff" && !s.humans.some((h) => h.id === e.from) ? [`${e.from}>${e.to}`] : [])));
    for (const k of handoffs) expect(want.map(([a, b]) => `${a.id}>${b.id}`)).toContain(k);
    const done = await warmPacketRoutes(s, { budgetMs: 50, schedule: (fn) => { fn(); } });
    expect(done).toBe(want.length);
    // Warmed: the frame loop now reads the cache for every pair, and plans nothing.
    const before = routeStats.inFrame;
    for (const [a, b] of want) packetRoute(a, b, boxes, perFloor);
    expect(routeStats.inFrame).toBe(before);
  }, 120_000);

  it("is deterministic and cached per floor and pair", () => {
    const [a, b] = pairs[0];
    expect(computePacketRoute(a, b, perFloor)).toEqual(computePacketRoute(a, b, perFloor));
    expect(packetRoute(a, b, boxes, perFloor)).toBe(packetRoute(a, b, boxes, perFloor));
  });

  it("rises out of the monitor, travels at travelling height and sinks into the receiver's", () => {
    const [a, b] = pairs[0];
    const r = packetRoute(a, b, boxes, perFloor);
    const out = { x: 0, y: 0, z: 0 };
    packetPoint(r, 0, 0, 0, out);
    expect([out.x, out.y, out.z]).toEqual([r.from[0], r.from[1], r.from[2]]);
    packetPoint(r, 0.5, 1, 0, out);
    expect(out.y).toBe(floorY(floorOfP(a)) + PACKET_Y);
    packetPoint(r, 1, 1, 1, out);
    expect(out.x).toBeCloseTo(r.to[0]);
    expect(out.y).toBeCloseTo(r.to[1]);
    expect(out.z).toBeCloseTo(r.to[2]);
  });
});
