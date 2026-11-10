import { describe, expect, it } from "vitest";
import { floorY, type FloorIndex, type Walkable } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { workerAnchor } from "../anchors";
import { blockedAt, floorObstacles, type Box } from "../floorplan";
import type { Person } from "../people";
import { computePacketRoute, cruiseAt, PACKET_Y, packetPoint, shaftOf } from "./route";

const base = useStore.getState().workers[0];
const at = (id: string, x: number, floor: FloorIndex, z: number, rotationY = 0): Person => ({ ...base, id, workstation: { position: [x, floorY(floor), z], rotationY } });

const SHAFT = { x: 0, z: -1 };
/** The lift car the doors at (6, 2) face: its glass shaft runs through every slab. */
const CAR = { minX: 6.5, maxX: 8, minZ: 1.2, maxZ: 2.8 };
const building = (atrium: boolean): Walkable => ({
  bounds: () => ({ minX: -24, maxX: 24, minZ: -20, maxZ: 20 }),
  obstacles: () => [CAR],
  portals: () => ([0, 1, 2] as FloorIndex[]).map((floor) => ({ kind: "lift" as const, floor, x: 6, z: 2 })),
  spawn: () => ({ x: 0, z: 16, yaw: Math.PI }),
  ...(atrium ? { atrium: () => SHAFT } : {}),
});

const sender = at("w_from", -6.5, 0, 9.5);
const receiver = at("w_to", 7.5, 2, -9.5, Math.PI);
const perFloor = (f: FloorIndex): Box[] => floorObstacles([sender, receiver].filter((p) => p.workstation.position[1] === floorY(f)), []);

describe("packets between floors", () => {
  for (const atrium of [true, false]) {
    it(`rise or fall only inside the shaft (${atrium ? "atrium" : "lift shaft"}), never through a slab`, () => {
      const w = building(atrium);
      const { core: shaft, door } = shaftOf(w, 0)!;
      expect(door).toEqual([6, 2]);
      expect(shaft).toEqual(atrium ? [SHAFT.x, SHAFT.z] : [(CAR.minX + CAR.maxX) / 2, (CAR.minZ + CAR.maxZ) / 2]);
      const r = computePacketRoute(sender, receiver, perFloor, w);
      expect(r.ys).not.toBeNull();
      expect(r.direct).toBe(false);
      const ya = floorY(0) + PACKET_Y;
      const yb = floorY(2) + PACKET_Y;
      const pt = { x: 0, y: 0, z: 0 };
      let vertical = 0;
      for (let i = 0; i <= 2000; i++) {
        const u = i / 2000;
        packetPoint(r, u, 1, 0, pt);
        // Between the two travelling heights: the packet is in the shaft. The slabs of floors 1 and 2 lie in that band.
        if (pt.y > ya + 1e-6 && pt.y < yb - 1e-6) {
          vertical++;
          expect(Math.hypot(pt.x - shaft[0], pt.z - shaft[1])).toBeLessThan(1e-6);
        }
      }
      expect(vertical).toBeGreaterThan(100);
      // Each floor's leg runs along that floor's aisles at that floor's travelling height.
      // Floor 0's leg: from the monitor to the lift doors, then the hop into the shaft.
      const legA = r.plan.slice(1, r.plan.findIndex((p, i) => i > 0 && p[0] === door[0] && p[1] === door[1]) + 1);
      expect(legA.length).toBeGreaterThan(0);
      for (const [x, z] of legA) expect(blockedAt(x, z, perFloor(0), 0)).toBe(false);
      expect(cruiseAt(r, 0)).toBeCloseTo(ya, 6);
      expect(cruiseAt(r, r.length)).toBeCloseTo(yb, 6);
    });
  }

  it("leaves the sender's monitor and docks into the receiver's on their floor", () => {
    const r = computePacketRoute(sender, receiver, perFloor, building(true));
    const pt = { x: 0, y: 0, z: 0 };
    packetPoint(r, 0, 0, 0, pt);
    expect([pt.x, pt.y, pt.z]).toEqual(workerAnchor(sender).screen);
    packetPoint(r, 1, 1, 1, pt);
    expect(pt.y).toBeCloseTo(workerAnchor(receiver).screen[1], 6);
    expect(workerAnchor(receiver).screen[1]).toBeGreaterThan(floorY(2));
  });

  it("on an upper floor a same-floor route travels at that floor's height", () => {
    const a = at("a", -6.5, 1, 9.5);
    const b = at("b", 6.5, 1, 9.5);
    const r = computePacketRoute(a, b, () => floorObstacles([a, b], []), building(true));
    expect(r.ys).toBeNull();
    expect(r.cruiseY).toBeCloseTo(floorY(1) + PACKET_Y, 6);
  });

  it("with no way between floors the route says so (direct), over the heads", () => {
    const none: Walkable = { ...building(false), portals: () => [] };
    const r = computePacketRoute(sender, receiver, perFloor, none);
    expect(r.direct).toBe(true);
  });
});

describe("packets between floors in the real building", () => {
  it("change floors inside the lift's glass shaft, the same one on every floor", async () => {
    const { BUILDING_WALKABLE } = await import("../building/walkable");
    const { LIFT } = await import("../building/plan");
    const cores = ([0, 1, 2] as FloorIndex[]).map((f) => shaftOf(BUILDING_WALKABLE, f)!.core);
    for (const c of cores) {
      expect(c[0]).toBeGreaterThan(LIFT.minX);
      expect(c[0]).toBeLessThan(LIFT.maxX);
      expect(c[1]).toBeGreaterThan(LIFT.minZ);
      expect(c[1]).toBeLessThan(LIFT.maxZ);
      expect(c).toEqual(cores[0]);
    }
    // A real pair from the roster on different floors: every sample between the two travelling heights is in the shaft.
    const { obstaclesOn } = await import("../cameraShots");
    const s = useStore.getState();
    const people = [...s.workers];
    const a = people.find((p) => p.workstation.position[1] === floorY(0));
    const b = people.find((p) => p.workstation.position[1] === floorY(2));
    expect(a && b).toBeTruthy();
    const r = computePacketRoute(a!, b!, (f) => obstaclesOn(s, f), BUILDING_WALKABLE);
    const pt = { x: 0, y: 0, z: 0 };
    for (let i = 0; i <= 1000; i++) {
      packetPoint(r, i / 1000, 1, 0, pt);
      if (pt.y > floorY(0) + PACKET_Y + 0.6 && pt.y < floorY(2) + PACKET_Y - 1e-6) expect(Math.hypot(pt.x - cores[0][0], pt.z - cores[0][1])).toBeLessThan(1e-6);
    }
  });
});
