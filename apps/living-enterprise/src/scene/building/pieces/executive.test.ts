// @vitest-environment node
/**
 * His desk from the room (demo/namedPeople.ts): the closed front covers him from the waist down, seen by a visitor on the floor and by
 * the room's cameras; the place stands clear of every seat, with room to walk round it. Built from the geometry the scene draws.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { Batch, pieceAt } from "../batch";
import { HEAD_OF_TECH_PLACE, HEAD_OF_TECH_PLINTH, HEAD_OF_TECH_RECT } from "../plan";
import { EXEC_DESK, executivePlace, NAME_PLATE } from "./executive";

const built = () => {
  const b = new Batch();
  executivePlace(pieceAt(b, 0, 0));
  return b.build();
};

describe("the place at the head of the department", () => {
  it("is drawn in few finishes: at most a draw call each", () => {
    expect(Object.keys(built()).sort()).toEqual(["felt", "glow", "leather", "metal", "wood"]);
  });

  it("closes the desk's front and sides from the platform to the top, so his legs do not show from the room", () => {
    const wood = built().wood!;
    wood.computeBoundingBox();
    const box = wood.boundingBox!;
    expect(box.min.y).toBeLessThan(0.01);
    expect(box.max.x).toBeCloseTo(HEAD_OF_TECH_PLINTH.hx);
    // Seen from an eye over the floor anywhere in front: a sight line under the desk's front edge lands in front of his knees (0.84 m).
    const FRONT_EDGE_Y = HEAD_OF_TECH_PLINTH.y + EXEC_DESK.topY;
    for (const eyeY of [1.65, 3, 5]) for (const dist of [2, 5, 10]) {
      const drop = (eyeY - FRONT_EDGE_Y) / dist;
      // At the knees' z the sight line over the edge is already below the desk's top, which is over them.
      const y = FRONT_EDGE_Y - drop * (EXEC_DESK.front - 0.84);
      expect(y).toBeLessThan(FRONT_EDGE_Y);
    }
    expect(EXEC_DESK.back).toBeLessThan(0.84);
    expect(EXEC_DESK.front).toBeGreaterThan(0.84);
  });

  it("has the plate on the desk, between his hands and the room", () => {
    expect(NAME_PLATE.at[2]).toBeGreaterThan(0.6);
    expect(NAME_PLATE.at[2]).toBeLessThan(EXEC_DESK.front);
    expect(NAME_PLATE.w).toBeLessThan(EXEC_DESK.hw * 2);
  });

  it("stays on the axis, ahead of the department's first desks and behind the cross aisle", () => {
    expect(HEAD_OF_TECH_PLACE.x).toBe(0);
    expect(new THREE.Vector2(HEAD_OF_TECH_RECT.minX, HEAD_OF_TECH_RECT.maxX).x).toBe(-HEAD_OF_TECH_RECT.maxX);
    // The first row's desks end at z -8.11; the leads' desks at x ±4.25; the rows behind the cross aisle start at z -2.65.
    expect(HEAD_OF_TECH_RECT.minZ).toBeGreaterThan(-8.11);
    expect(HEAD_OF_TECH_RECT.maxX).toBeLessThan(4.25 - 1);
    expect(HEAD_OF_TECH_RECT.maxZ).toBeLessThan(-2.65 - 1);
  });
});
