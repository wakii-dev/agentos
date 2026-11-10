// @vitest-environment node
/**
 * The clearance planner round someone standing by the way (intro-2 review: with a person ~0.7 m from its path the
 * tour swerved at near the 60 m/s² limit). On the real floor plan, a straight eye-level way along an open aisle with
 * one person standing 0.7 m off it, mid-way: the way bends round them once, early and wide, keeping the planning
 * corridor (about a metre from their body), and the camera on it never jolts (the track's acceleration stays a
 * small share of the tour's limit). Without a person the way stays the straight line.
 */
import { describe, expect, it } from "vitest";
import "../building/walkable";
import type { Vec3 } from "@/domain/types";
import { floorY, type FloorIndex } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { EYE_M, type CamKey } from "../introPath";
import { cameraBlocked, tallRects, type ClearanceWorld, type PersonAt } from "./clearance";
import { worldOf } from "./moments";
import { floorRoute, segmentClear, type Space } from "./routes";
import { buildTrack } from "./spline";
import { moveSeconds, pathLen, wayKeys } from "./ways";

const F: FloorIndex = 2;
const Y = floorY(F) + EYE_M;
/** What the tour plans with (tour.ts clearAt): 0.25 m from things, 0.55 m more from people. */
const space = (world: ClearanceWorld): Space => ({ clear: (p) => cameraBlocked(p, world, 0.25, 0.55) === null, tall: (f, spare) => tallRects(world, f, spare) });
const standing = (x: number, z: number): PersonAt => ({ head: [x, floorY(F) + 1.65, z], feet: [x, z], floor: F });

/** An 8 m straight way at eye level on floor 2 that is clear of the furniture, from the plan itself. */
function openWay(empty: Space): [Vec3, Vec3] {
  for (let z = -14; z <= 14; z += 0.5) {
    for (let x = -18; x <= 10; x += 0.5) {
      const a: Vec3 = [x, Y, z];
      const b: Vec3 = [x + 8, Y, z];
      // Room either side too, so the test is about the person, not a desk beside the way.
      if ([-2, -1, 0, 1, 2].every((dz) => segmentClear([a[0], Y, z + dz], [b[0], Y, z + dz], empty.clear))) return [a, b];
    }
  }
  throw new Error("no open aisle on floor 2");
}

describe("the way past someone standing by it", () => {
  const furniture = worldOf(useStore.getState());
  const nobody: ClearanceWorld = { ...furniture, people: () => [] };
  const [a, b] = openWay(space(nobody));
  const person = standing((a[0] + b[0]) / 2, a[2] + 0.7);
  const world: ClearanceWorld = { ...furniture, people: (f) => (f === F ? [person] : []) };

  it("is the straight line when nobody is there", () => {
    expect(floorRoute(F, a, b, space(nobody), EYE_M)).toEqual([]);
  });

  it("bends round them once, wide, and the camera on it never jolts", () => {
    const via = floorRoute(F, a, b, space(world), EYE_M);
    expect(via.length).toBeGreaterThan(0);
    const dir: Vec3 = [1, 0, 0];
    const t1 = moveSeconds(pathLen([a, ...via, b]), 0, [1.4, 6.5]);
    const k0: CamKey = { t: 0, pos: a, tgt: [a[0] + dir[0] * 9, Y, a[2]], fov: 54, rest: true };
    const k1: CamKey = { t: t1, pos: b, tgt: [b[0] + dir[0] * 9, Y, b[2]], fov: 54, rest: true };
    const keys = [k0, ...wayKeys(k0, k1, via), k1];
    const track = buildTrack(keys.map((k) => ({ t: k.t, v: k.pos, rest: k.rest })), ["free", "monotone", "free"]);
    let nearest = Infinity;
    let sideways = 0;
    for (let t = 0; t <= t1; t += 1 / 60) {
      const q = track.sample(t);
      nearest = Math.min(nearest, Math.hypot(q[0] - person.feet[0], q[2] - person.feet[1]));
      expect(cameraBlocked(q as Vec3, world), `${t.toFixed(2)} s`).toBeNull();
      // Across the way (the way runs along x): the swerve's own push, apart from starting and stopping.
      sideways = Math.max(sideways, Math.abs(track.acceleration(t)[2]));
    }
    // About a metre from their body all the way past (the corridor, less what the track rounds off), and gentle:
    // a fifth of the tour's 60 m/s² limit at the 1.5 × mean peak pace of a move.
    expect(nearest).toBeGreaterThan(0.9);
    expect(sideways).toBeLessThan(12);
  });
});
