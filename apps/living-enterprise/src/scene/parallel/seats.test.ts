/**
 * The simulated half's extra desks (spec R-26): exactly Δ = n1 − n0 of them for every department up to the
 * What-If's limit (3 × n0), each a whole workstation clear of every obstacle of its floor, inside the walls,
 * on its department's floor and, upstairs, behind the section line.
 */
import { describe, expect, it } from "vitest";
import { MAX_WORKERS_FACTOR } from "@/domain/forecast";
import { floorY, walkable, type FloorRect } from "@/engine/levels";
import { useStore } from "@/engine/store";
import { boxRect } from "../building/walkable";
import { SECTION_Z } from "../building/plan";
import { floorObstacles } from "../floorplan";
import { peopleOf } from "../people";
import { EXTRA_FOOTPRINT, extraSeats } from "./seats";
import { onlineCount, splitTeamOf } from "./team";

const s = () => useStore.getState();
const footprint = (x: number, z: number): FloorRect => ({ minX: x + EXTRA_FOOTPRINT.minX, maxX: x + EXTRA_FOOTPRINT.maxX, minZ: z + EXTRA_FOOTPRINT.minZ, maxZ: z + EXTRA_FOOTPRINT.maxZ });
const overlaps = (a: FloorRect, b: FloorRect) => a.minX < b.maxX && b.minX < a.maxX && a.minZ < b.maxZ && b.minZ < a.maxZ;

describe("extraSeats", () => {
  const bounds: FloorRect = { minX: -10, maxX: 10, minZ: -10, maxZ: 10 };
  it("gives nothing for Δ ≤ 0", () => {
    expect(extraSeats({ gridOrigin: { x: 0, z: 0 }, centre: { x: 0, z: 0 }, count: 0, obstacles: [], bounds })).toEqual([]);
    expect(extraSeats({ gridOrigin: { x: 0, z: 0 }, centre: { x: 0, z: 0 }, count: -3, obstacles: [], bounds })).toEqual([]);
  });
  it("takes the free grid spots nearest the team, never one that touches an obstacle", () => {
    const desk: FloorRect = { minX: -0.75, maxX: 0.75, minZ: 0.42, maxZ: 1.14 };
    const seats = extraSeats({ gridOrigin: { x: 0, z: 0 }, centre: { x: 0, z: 0 }, count: 3, obstacles: [desk], bounds });
    expect(seats).toHaveLength(3);
    expect(seats.some((p) => p.x === 0 && p.z === 0)).toBe(false);
    for (const p of seats) expect(overlaps(footprint(p.x, p.z), desk)).toBe(false);
    // The nearest ring first: one step across or one row back.
    for (const p of seats) expect(Math.hypot(p.x, p.z)).toBeLessThan(2.4);
  });
  it("is the same answer every time (no float-order noise)", () => {
    const a = extraSeats({ gridOrigin: { x: 0.3, z: -1 }, centre: { x: 0, z: 0 }, count: 12, obstacles: [], bounds });
    const b = extraSeats({ gridOrigin: { x: 0.3, z: -1 }, centre: { x: 0, z: 0 }, count: 12, obstacles: [], bounds });
    expect(a).toEqual(b);
  });
  it("returns fewer only when the floor is full", () => {
    const tiny: FloorRect = { minX: -1.2, maxX: 1.2, minZ: -1, maxZ: 1.6 };
    expect(extraSeats({ gridOrigin: { x: 0, z: 0 }, centre: { x: 0, z: 0 }, count: 5, obstacles: [], bounds: tiny })).toHaveLength(1);
  });
});

describe("the simulated team of every department, up to the What-If limit", () => {
  const groups = [...new Set(s().workers.flatMap((w) => (w.department ? [w.department] : [])))];
  for (const g of groups) {
    it(`${g}: Δ desks for every Δ up to 3 × n0, each clear, inside its floor`, () => {
      const n0 = onlineCount(s().workers, g);
      const people = peopleOf(s());
      for (const n1 of [n0, n0 + 1, n0 + 2, MAX_WORKERS_FACTOR * Math.max(n0, 1)]) {
        const team = splitTeamOf({ ...s(), whatIf: { groupId: g, workers: n1, capacity: 1, budgetUsd: 0 } })!;
        expect(team.n0).toBe(n0);
        expect(team.seats, `${g} n1 ${n1}`).toHaveLength(Math.max(0, n1 - n0));
        expect(team.y).toBe(floorY(team.floor));
        const obstacles = floorObstacles([...people], s().departments, team.floor).map(boxRect);
        const b = walkable().bounds(team.floor);
        for (const p of team.seats) {
          const f = footprint(p.x, p.z);
          expect(obstacles.filter((o) => overlaps(f, o)), `${g} seat ${p.x},${p.z}`).toEqual([]);
          expect(f.minX >= b.minX && f.maxX <= b.maxX && f.minZ >= b.minZ && f.maxZ <= b.maxZ).toBe(true);
          if (team.floor > 0) expect(f.maxZ).toBeLessThanOrEqual(SECTION_Z);
        }
      }
    });
  }
  it("a smaller team adds nothing (the simulated half never removes a real person)", () => {
    expect(splitTeamOf({ ...s(), whatIf: { groupId: "finance", workers: 1, capacity: 1, budgetUsd: 0 } })!.seats).toEqual([]);
  });
  it("no What-If, no team", () => {
    expect(splitTeamOf({ ...s(), whatIf: null })).toBeNull();
  });
});
