import { describe, expect, it } from "vitest";
import type { Vec3 } from "@/domain/types";
import { floorY, SLAB_T, type FloorIndex } from "@/engine/levels";
import type { WalkRequest } from "@/engine/walkStore";
import { crossesSlab } from "./crane";
import { findWalkPath, pathLength, standSpot, STANDING_TALK_M, talkPitch, TALK_HEAD_OVER_CENTRE_RAD, type Desk } from "./path";
import { CONE_RAD, REACH_M } from "./interact";
import { NO_INTENT, blocked, EYE_HEIGHT } from "./physics";
import { SCREEN_HOLD_S, WalkSession, type DeskOn, type WalkWorld } from "./session";
import { RIDE_S } from "./trip";
import { DESK_BLOCK, FAKE_BOUNDS, FAKE_OBSTACLES, fakeWalkable, LIFT } from "./fakeWalkable";

const DT = 1 / 60;
const STILL = { intent: NO_INTENT, look: { yaw: 0, pitch: 0 }, touched: false };
/** A colleague sitting south of the desk block, facing it (+z towards the desk is −z here: rotationY = π). */
const DESK: DeskOn = { workstation: { position: [0, 0, 1.6], rotationY: Math.PI }, floor: 0 };
const UPSTAIRS: DeskOn = { workstation: { position: [-6, floorY(2), 5], rotationY: 0 }, floor: 2 };

function world(over: Partial<WalkWorld> = {}): WalkWorld {
  return {
    walkable: fakeWalkable(),
    reduced: false,
    overview: { position: [0, 19, 30], target: [0, 0, 7] },
    desk: (id) => (id === "a" ? DESK : id === "up" ? UPSTAIRS : null),
    screenPose: (id) => (id === "a" ? { position: [0.4, 1.48, 2.0], target: [0, 1.12, 0.6] } : null),
    packetFrom: () => null,
    packetAt: () => false,
    packetReceiver: () => null,
    ...over,
  };
}

let seq = 1000;
type Body = WalkRequest extends infer R ? (R extends WalkRequest ? Omit<R, "seq"> : never) : never;
const req = (r: Body): WalkRequest => ({ ...r, seq: ++seq }) as WalkRequest;

function landed(w = world(), floor: FloorIndex = 0): WalkSession {
  const s = new WalkSession();
  s.begin(w.overview, floor, w);
  for (let i = 0; i < 200 && s.kind === "fly"; i++) s.step(DT, STILL, w);
  return s;
}

describe("walk session", () => {
  it("flies in from the orbit pose in about 1.2 s and lands at the floor's spawn, at eye height", () => {
    const w = world();
    const s = new WalkSession();
    s.begin(w.overview, 0, w);
    let t = 0;
    let event: string | null = null;
    while (!event && t < 3) { event = s.step(DT, STILL, w).event; t += DT; }
    expect(event).toBe("entered");
    expect(t).toBeGreaterThan(1.1);
    expect(t).toBeLessThan(1.35);
    const eye = s.eye(true);
    expect(eye[0]).toBeCloseTo(0, 5);
    expect(eye[2]).toBeCloseTo(6, 5);
    expect(eye[1]).toBeCloseTo(EYE_HEIGHT, 5);
    expect(s.kind).toBe("free");
  });

  it("the fly in comes through the front glazing, never from inside the building above the floor", () => {
    const w = world();
    const s = new WalkSession();
    s.begin(w.overview, 2, w);
    const ys: Vec3[] = [];
    for (let i = 0; i < 100 && s.kind === "fly"; i++) ys.push([...s.step(DT, STILL, w).pose.position]);
    // Wherever the camera is over the floor plate, it is within the target floor's storey (no slab crossed).
    for (const p of ys) if (p[2] < FAKE_BOUNDS.maxZ && p[2] > FAKE_BOUNDS.minZ) {
      expect(p[1]).toBeGreaterThan(floorY(2));
      expect(p[1]).toBeLessThan(floorY(3));
    }
  });

  it("switches floors: walks to the lift, rides, steps out on the target floor", () => {
    const w = world();
    const s = landed(w);
    s.request(req({ kind: "floor", floor: 2 }), w, null);
    expect(s.kind).toBe("trip");
    expect(s.rideTo).toBe(2);
    const seen: string[] = [];
    let ys: number[] = [];
    for (let i = 0; i < 60 * 30 && s.kind === "trip"; i++) {
      s.step(DT, STILL, w);
      const a = s.activity;
      if (seen[seen.length - 1] !== a) seen.push(a);
      ys.push(s.eye(true)[1]);
      if (blocked(s.body.x, s.body.z, FAKE_BOUNDS, FAKE_OBSTACLES, 0.29)) throw new Error(`walked into something at ${s.body.x},${s.body.z}`);
    }
    expect(s.kind).toBe("free");
    expect(s.floor).toBe(2);
    expect(Math.hypot(s.body.x - LIFT.x, s.body.z - LIFT.z)).toBeLessThan(0.05);
    expect(s.eye(true)[1]).toBeCloseTo(floorY(2) + EYE_HEIGHT, 5);
    // Heights only go up, from the ground floor to floor 2.
    ys = ys.filter((y, i) => i === 0 || y !== ys[i - 1]);
    for (let i = 1; i < ys.length; i++) expect(ys[i]).toBeGreaterThanOrEqual(ys[i - 1] - 1e-9);
    expect(seen).toEqual(["lift", "free"]);
  });

  it("the ride takes about RIDE_S, and a stop request does not stop the lift between floors", () => {
    const w = world();
    const s = landed(w);
    s.body.x = LIFT.x - 0.1; s.body.z = LIFT.z; // already at the lift doors
    s.request(req({ kind: "floor", floor: 1 }), w, null);
    let t = 0;
    for (let i = 0; i < 20; i++) { s.step(DT, STILL, w); t += DT; }
    s.request(req({ kind: "stop" }), w, null);
    while (s.kind === "trip" && t < 10) { s.step(DT, STILL, w); t += DT; }
    expect(s.floor).toBe(1);
    expect(t).toBeGreaterThan(RIDE_S * 0.9);
    expect(t).toBeLessThan(RIDE_S + 1.5);
  });

  it("walks to a colleague and stops in front of their desk, facing them, never through the desk block", () => {
    const w = world();
    const s = landed(w);
    s.body.x = 0; s.body.z = -6; // behind the back wall: the route must use the door
    s.request(req({ kind: "walkTo", id: "a" }), w, null);
    expect(s.kind).toBe("auto");
    for (let i = 0; i < 60 * 40 && s.kind === "auto"; i++) {
      s.step(DT, STILL, w);
      expect(blocked(s.body.x, s.body.z, FAKE_BOUNDS, FAKE_OBSTACLES, 0.29)).toBe(false);
    }
    expect(s.kind).toBe("free");
    const spot = standSpot(DESK as Desk, w.walkable, 0)!;
    expect(Math.hypot(s.body.x - spot.x, s.body.z - spot.z)).toBeLessThan(0.05);
    expect(Math.hypot(s.body.x - DESK.workstation.position[0], s.body.z - DESK.workstation.position[2])).toBeLessThan(2.1);
    // final-look: arrived, the colleague's seated head sits a little over the centre of the view (not on the reticle,
    // where the walk prompt under it covered the face), well inside the reticle's cone.
    const [hx, , hz] = DESK.workstation.position;
    const headAngle = Math.atan2(1.29 - EYE_HEIGHT, Math.hypot(hx + Math.sin(DESK.workstation.rotationY) * 0.29 - s.body.x, hz + Math.cos(DESK.workstation.rotationY) * 0.29 - s.body.z));
    expect(headAngle - s.body.pitch).toBeCloseTo(TALK_HEAD_OVER_CENTRE_RAD, 2);
    expect(TALK_HEAD_OVER_CENTRE_RAD).toBeGreaterThan(0.08);
    expect(TALK_HEAD_OVER_CENTRE_RAD).toBeLessThan(CONE_RAD);
    expect(s.body.yaw).toBeCloseTo(spot.yaw, 3);
  });

  it("walks to someone upstairs: the lift first, then their desk", () => {
    const w = world();
    const s = landed(w);
    s.request(req({ kind: "walkTo", id: "up" }), w, null);
    for (let i = 0; i < 60 * 60 && s.kind !== "free"; i++) s.step(DT, STILL, w);
    // Free between the lift and the walk, once: run on until the auto-walk is done too.
    for (let i = 0; i < 60 * 60 && s.kind !== "free"; i++) s.step(DT, STILL, w);
    expect(s.floor).toBe(2);
    expect(Math.hypot(s.body.x - UPSTAIRS.workstation.position[0], s.body.z - UPSTAIRS.workstation.position[2])).toBeLessThan(2.1);
  });

  it("any movement input takes over from an auto-walk", () => {
    const w = world();
    const s = landed(w);
    s.request(req({ kind: "walkTo", id: "a" }), w, null);
    s.step(DT, STILL, w);
    s.step(DT, { intent: { ...NO_INTENT, forward: 1 }, look: { yaw: 0, pitch: 0 }, touched: true }, w);
    expect(s.kind).toBe("free");
  });

  it("looks at a screen for SCREEN_HOLD_S and comes back to where it stood", () => {
    const w = world();
    const s = landed(w);
    const before: Vec3 = s.eye(true);
    s.request(req({ kind: "action", action: "screen" }), w, "a");
    expect(s.activity).toBe("screen");
    expect(s.focusId).toBe("a");
    let t = 0;
    while (s.kind === "screen" && t < 10) { s.step(DT, STILL, w); t += DT; }
    expect(t).toBeGreaterThan(SCREEN_HOLD_S);
    expect(t).toBeLessThan(SCREEN_HOLD_S + 2);
    expect(s.eye(true)).toEqual(before);
  });

  it("follows a packet to its receiver and steps out beside them", () => {
    let u = 0;
    const w = world({
      packetFrom: () => "x>a#s1",
      packetReceiver: () => "a",
      packetAt: (_k, out) => { if (u >= 1) return false; out[0] = -6 + 6 * u; out[1] = 1.5; out[2] = 5 - 3.4 * u; return true; },
    });
    const s = landed(w);
    s.request(req({ kind: "action", action: "follow" }), w, "x");
    expect(s.activity).toBe("packet");
    let behind = 0;
    for (let i = 0; i < 120; i++) { u = i / 120; const r = s.step(DT, STILL, w); if (r.pose.target[1] === 1.5) behind++; }
    expect(behind).toBeGreaterThan(100);
    u = 1;
    for (let i = 0; i < 120 && s.kind === "packet"; i++) s.step(DT, STILL, w);
    expect(s.kind).toBe("free");
    const spot = standSpot(DESK as Desk, w.walkable, 0)!;
    expect(Math.hypot(s.body.x - spot.x, s.body.z - spot.z)).toBeLessThan(0.05);
  });

  it("flies out to the overview and reports it", () => {
    const w = world();
    const s = landed(w);
    s.leave(w);
    let event: string | null = null;
    let last: Vec3 = [0, 0, 0];
    for (let i = 0; i < 200 && !event; i++) { const r = s.step(DT, STILL, w); event = r.event; last = [...r.pose.position]; }
    expect(event).toBe("exited");
    expect(last).toEqual(w.overview.position);
    expect(s.kind).toBe("idle");
  });

  it("holds a request made during the fly in until it lands", () => {
    const w = world();
    const s = new WalkSession();
    s.begin(w.overview, 0, w);
    const r = req({ kind: "walkTo", id: "a" });
    s.request(r, w, null);
    for (let i = 0; i < 200 && s.kind === "fly"; i++) { s.step(DT, STILL, w); s.request(r, w, null); }
    expect(s.kind).toBe("auto");
  });
});

describe("walk path", () => {
  it("routes round the desk block and through the door, with no leg through an obstacle", () => {
    const w = fakeWalkable();
    const path = findWalkPath(w, 0, [0, -6], [0, 3])!;
    expect(path).not.toBeNull();
    for (let i = 1; i < path.length; i++) {
      const [a, b] = [path[i - 1], path[i]];
      for (let k = 0; k <= 20; k++) {
        const x = a[0] + (b[0] - a[0]) * (k / 20);
        const z = a[1] + (b[1] - a[1]) * (k / 20);
        expect(blocked(x, z, FAKE_BOUNDS, FAKE_OBSTACLES, 0.29)).toBe(false);
      }
    }
    // Through the 2 m door at x 3..5, not round the end of a wall.
    expect(path.some(([x, z]) => z > -4.5 && z < -3.5 && x > 3 && x < 5) || path.some(([x]) => x > 3 && x < 5)).toBe(true);
    expect(pathLength(path)).toBeLessThan(20);
  });

  it("stands beside the chair, clear of the desk, within talking distance", () => {
    const w = fakeWalkable();
    const spot = standSpot(DESK as Desk, w, 0)!;
    expect(blocked(spot.x, spot.z, FAKE_BOUNDS, FAKE_OBSTACLES)).toBe(false);
    expect(Math.hypot(spot.x - DESK.workstation.position[0], spot.z - DESK.workstation.position[2])).toBeLessThan(2.1);
    expect(spot.z).toBeGreaterThan(DESK_BLOCK.maxZ);
  });

  it("has no route to a point inside an obstacle (fails loud with null)", () => {
    expect(findWalkPath(fakeWalkable(), 0, [0, 6], [0, 0])).toBeNull();
  });
});

describe("the building is drawn: no slab crossed, the floor in view is the camera's", () => {
  /** The real default view sits inside floor 2 (src/engine/presets.ts executive-overview). */
  const inside = (): WalkWorld => world({ overview: { position: [0, floorY(2) + 3, 4], target: [0, floorY(2) + 1.4, -4] } });

  /** Runs the session until `until` and returns every camera position and floor in view on the way. */
  function trace(s: WalkSession, w: WalkWorld, until: () => boolean, max = 60 * 30): { at: Vec3[]; view: number[] } {
    const at: Vec3[] = [];
    const view: number[] = [];
    for (let i = 0; i < max && !until(); i++) { at.push([...s.step(DT, STILL, w).pose.position]); view.push(s.viewFloor); }
    return { at, view };
  }

  const noSlab = (at: Vec3[]) => {
    for (let i = 1; i < at.length; i++) expect(crossesSlab(at[i - 1], at[i], FAKE_BOUNDS, null), `frame ${i}: ${at[i - 1]} → ${at[i]}`).toBe(false);
  };

  it("flies in from inside floor 2 down to the ground floor without crossing a slab, the view following the camera down", () => {
    const w = inside();
    const s = new WalkSession();
    s.begin(w.overview, 0, w);
    const { at, view } = trace(s, w, () => s.kind !== "fly");
    expect(s.kind).toBe("free");
    noSlab(at);
    expect(view[0]).toBe(2);
    expect(view[view.length - 1]).toBe(0);
    for (let i = 1; i < view.length; i++) expect(view[i]).toBeLessThanOrEqual(view[i - 1]);
  });

  it("flies out from the ground floor up to the overview inside floor 2 without crossing a slab", () => {
    const w = inside();
    const s = landed(w);
    s.leave(w);
    const { at, view } = trace(s, w, () => s.kind === "idle");
    expect(s.kind).toBe("idle");
    noSlab(at);
    expect(at[at.length - 1]).toEqual(w.overview.position);
    expect(view[view.length - 1]).toBe(2);
  });

  it("riding the lift, the floor in view is the storey the camera is passing, never one above its head", () => {
    const w = world();
    const s = landed(w);
    s.body.x = LIFT.x - 0.1; s.body.z = LIFT.z;
    s.request(req({ kind: "floor", floor: 2 }), w, null);
    const { at, view } = trace(s, w, () => s.kind !== "trip");
    expect(s.floor).toBe(2);
    expect(new Set(view)).toEqual(new Set([0, 1, 2]));
    // The camera is always at or above the floor in view's walking surface and under the next slab.
    at.forEach((p, i) => { expect(p[1]).toBeGreaterThan(floorY(view[i]) - SLAB_T - 1e-9); expect(p[1]).toBeLessThan(floorY(view[i] + 1) - SLAB_T + 1e-9); });
  });
});

describe("the lift", () => {
  /** The car the doors at LIFT face (as the building's: the obstacle right beside the portal). */
  const CAR = { minX: 8.6, maxX: 9.9, minZ: 1.2, maxZ: 2.8 };
  const OBS = [...FAKE_OBSTACLES, CAR];
  const withCar = (): WalkWorld => world({ walkable: { ...fakeWalkable(), obstacles: () => OBS } });

  it("steps into the car, rides inside it (not at the doors, through the slab), then steps out clear of it", () => {
    const w = withCar();
    const s = landed(w);
    s.request(req({ kind: "floor", floor: 1 }), w, null);
    const cx = (CAR.minX + CAR.maxX) / 2;
    const cz = (CAR.minZ + CAR.maxZ) / 2;
    let rising = 0;
    let prevY = s.eye(true)[1];
    for (let i = 0; i < 60 * 30 && s.kind === "trip"; i++) {
      s.step(DT, STILL, w);
      const y = s.eye(true)[1];
      if (Math.abs(y - prevY) > 1e-6) {
        rising++;
        expect(Math.hypot(s.body.x - cx, s.body.z - cz), `riding at ${s.body.x},${s.body.z}`).toBeLessThan(1e-6);
      }
      prevY = y;
    }
    expect(rising).toBeGreaterThan(30);
    expect(s.floor).toBe(1);
    expect(blocked(s.body.x, s.body.z, FAKE_BOUNDS, OBS, 0.29)).toBe(false);
  });
});

describe("walking to someone standing, with no desk", () => {
  const standing = { workstation: { position: [0, 0, -5.6] as const, rotationY: 0 }, standingHeadY: 1.7 };
  const open = { bounds: () => ({ minX: -24, maxX: 24, minZ: -20, maxZ: 20 }), obstacles: () => [], portals: () => [], spawn: () => ({ x: 0, z: 0, yaw: 0 }) };

  it("stops in front of them, facing them, no closer than the distance their face holds up at", () => {
    const spot = standSpot(standing, open, 2)!;
    expect(spot.x).toBeCloseTo(0);
    expect(spot.z).toBeCloseTo(-5.6 + STANDING_TALK_M);
    expect(Math.abs(Math.abs(spot.yaw) - Math.PI)).toBeLessThan(1e-6);
    expect(STANDING_TALK_M).toBeGreaterThanOrEqual(3);
    expect(STANDING_TALK_M).toBeLessThan(REACH_M);
  });

  it("looks at their standing head, a little over the centre of the view", () => {
    const pitch = talkPitch(standing, 0, -5.6 + STANDING_TALK_M, 1.65);
    expect(pitch).toBeCloseTo(Math.atan2(0.05, STANDING_TALK_M) - TALK_HEAD_OVER_CENTRE_RAD);
  });
});
