/**
 * The AI emblem over a digital worker's head (Stage 6B r2): small in first person (the visitor stands
 * 1.6 m from a head), still readable from the default camera, and shown only near the camera or on
 * the person the visitor or the story is on.
 */
import { describe, expect, it } from "vitest";
import * as THREE from "three";
import { EMBLEM_NEAR_M, emblemShown, emblemSize, emblemTop, haloShown } from "./emblem";

/** Screen height in px of `metres` seen from `distance` on a 900 px tall, 48° view. */
const px = (metres: number, distance: number) => (metres / (2 * distance * Math.tan(THREE.MathUtils.degToRad(24)))) * 900;

describe("emblem size", () => {
  it("stays small close up: at most 50 px at 1.6 m and no more than a hand over the head", () => {
    expect(px(emblemSize(1.6), 1.6)).toBeLessThanOrEqual(50);
    expect(emblemTop(1.6)).toBeLessThanOrEqual(0.3);
  });

  it("still reads from across the floor: at least 6 px at 20 m", () => {
    expect(px(emblemSize(20), 20)).toBeGreaterThanOrEqual(6);
  });
});

describe("who wears it", () => {
  it("shows near the camera, or on the person in focus at any distance, and nowhere else", () => {
    expect(emblemShown(EMBLEM_NEAR_M - 0.1, false)).toBe(true);
    expect(emblemShown(EMBLEM_NEAR_M + 0.1, false)).toBe(false);
    expect(emblemShown(40, true)).toBe(true);
  });

  it("puts the floor halo only on the person in focus or receiving a handoff, not under every desk", () => {
    expect(haloShown(false, false)).toBe(false);
    expect(haloShown(true, false)).toBe(true);
    expect(haloShown(false, true)).toBe(true);
  });
});
