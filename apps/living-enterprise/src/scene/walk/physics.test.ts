import { describe, expect, it } from "vitest";
import { blocked, collide, headBob, newBody, NO_INTENT, RUN_SPEED, speedOf, stepBody, TURN_RATE, WALK_RADIUS, WALK_SPEED } from "./physics";
import { DESK_BLOCK, FAKE_BOUNDS, FAKE_OBSTACLES } from "./fakeWalkable";

const DT = 1 / 60;
const run = (n: number, f: () => void) => { for (let i = 0; i < n; i++) f(); };

describe("walk physics", () => {
  it("slides along a wall instead of stopping dead", () => {
    // Walking diagonally into the desk block's south face (z = 1): z stops at the face + radius, x keeps going.
    const r = collide(-1, 1.6, 1.0, -1.0, FAKE_BOUNDS, FAKE_OBSTACLES);
    expect(r.hit).toBe(true);
    expect(r.z).toBeGreaterThanOrEqual(DESK_BLOCK.maxZ + WALK_RADIUS - 1e-9);
    expect(r.z).toBeLessThan(DESK_BLOCK.maxZ + WALK_RADIUS + 0.2);
    expect(r.x).toBeCloseTo(0, 5);
  });

  it("never tunnels through a thin wall, however big the step", () => {
    // The back wall is 0.2 m thick; one 3 m step straight through it.
    const r = collide(0, -2, 0, -3, FAKE_BOUNDS, FAKE_OBSTACLES);
    expect(r.z).toBeGreaterThan(-3.9 + WALK_RADIUS - 1e-9);
    expect(blocked(r.x, r.z, FAKE_BOUNDS, FAKE_OBSTACLES)).toBe(false);
  });

  it("keeps the walker inside the outer walls", () => {
    const b = newBody(9, 6, Math.PI / 2); // facing +x, the east wall 1 m away
    run(300, () => stepBody(b, { ...NO_INTENT, forward: 1, run: true }, DT, FAKE_BOUNDS, FAKE_OBSTACLES));
    expect(b.x).toBeLessThanOrEqual(FAKE_BOUNDS.maxX - WALK_RADIUS + 1e-9);
    expect(speedOf(b)).toBeLessThan(0.01);
  });

  it("caps the speed: walking, hurrying, and diagonally not faster", () => {
    const walk = newBody(0, 6, Math.PI / 2);
    let top = 0;
    run(200, () => { stepBody(walk, { ...NO_INTENT, forward: 1, strafe: 1 }, DT, { minX: -100, maxX: 100, minZ: -100, maxZ: 100 }, []); top = Math.max(top, speedOf(walk)); });
    expect(top).toBeLessThanOrEqual(WALK_SPEED + 1e-6);
    expect(top).toBeGreaterThan(WALK_SPEED * 0.95);
    const hurry = newBody(0, 0, 0);
    let fast = 0;
    run(200, () => { stepBody(hurry, { ...NO_INTENT, forward: 1, run: true }, DT, { minX: -100, maxX: 100, minZ: -100, maxZ: 100 }, []); fast = Math.max(fast, speedOf(hurry)); });
    expect(fast).toBeLessThanOrEqual(RUN_SPEED + 1e-6);
    expect(fast).toBeGreaterThan(WALK_SPEED * 1.5);
  });

  it("eases into a walk and out of it (no jump to full speed, no dead stop)", () => {
    const b = newBody(0, 6, Math.PI);
    stepBody(b, { ...NO_INTENT, forward: 1 }, DT, FAKE_BOUNDS, FAKE_OBSTACLES);
    expect(speedOf(b)).toBeGreaterThan(0);
    expect(speedOf(b)).toBeLessThan(WALK_SPEED * 0.3);
    run(120, () => stepBody(b, { ...NO_INTENT, forward: 1 }, DT, { minX: -100, maxX: 100, minZ: -100, maxZ: 100 }, []));
    const cruising = speedOf(b);
    stepBody(b, NO_INTENT, DT, { minX: -100, maxX: 100, minZ: -100, maxZ: 100 }, []);
    expect(speedOf(b)).toBeGreaterThan(cruising * 0.5);
    run(120, () => stepBody(b, NO_INTENT, DT, { minX: -100, maxX: 100, minZ: -100, maxZ: 100 }, []));
    expect(speedOf(b)).toBe(0);
  });

  it("turns softly: the turn rate builds up and is capped", () => {
    const b = newBody(0, 6, 0);
    stepBody(b, { ...NO_INTENT, turn: 1 }, DT, FAKE_BOUNDS, FAKE_OBSTACLES);
    expect(b.wv).toBeGreaterThan(0);
    expect(b.wv).toBeLessThan(TURN_RATE * 0.3);
    run(120, () => stepBody(b, { ...NO_INTENT, turn: 1 }, DT, FAKE_BOUNDS, FAKE_OBSTACLES));
    expect(b.wv).toBeLessThanOrEqual(TURN_RATE + 1e-9);
    run(120, () => stepBody(b, NO_INTENT, DT, FAKE_BOUNDS, FAKE_OBSTACLES));
    expect(b.wv).toBe(0);
  });

  it("bobs the head only when walking and never under reduced motion", () => {
    const b = newBody(0, 0, 0);
    expect(headBob(b, false)).toBe(0);
    b.vz = WALK_SPEED; b.walked = 0.13;
    expect(Math.abs(headBob(b, false))).toBeGreaterThan(0);
    expect(headBob(b, true)).toBe(0);
  });
});
