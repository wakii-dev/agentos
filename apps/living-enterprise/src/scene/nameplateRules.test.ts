import { describe, expect, it } from "vitest";
import { overlaps, placeCard, tagKind, type TagFlags } from "./nameplateLayout";

const none: TagFlags = { speech: false, hovered: false, selected: false, subject: false, streamed: false, landing: false };

describe("tagKind: small tags, info on hover (R6-2)", () => {
  it("shows nothing at rest in hover mode, a compact tag for whoever the story is on", () => {
    expect(tagKind("hover", none)).toBe("none");
    for (const k of ["selected", "subject", "streamed", "landing"] as const) expect(tagKind("hover", { ...none, [k]: true })).toBe("tag");
  });
  it("lets the LED card stand in for the tag of the person under the pointer", () => {
    expect(tagKind("hover", { ...none, hovered: true, selected: true })).toBe("none");
    expect(tagKind("always", { ...none, hovered: true })).toBe("none");
  });
  it("keeps speech bubbles in every mode, and nothing else when names are off", () => {
    for (const m of ["off", "hover", "always"] as const) expect(tagKind(m, { ...none, speech: true })).toBe("bubble");
    expect(tagKind("off", { ...none, selected: true })).toBe("none");
    expect(tagKind("always", none)).toBe("tag");
  });
});

describe("placeCard: the LED card beside the head, never off the stage", () => {
  const bounds = { l: 0, t: 0, r: 1440, b: 900 };
  it("goes upper right of the head when there is room", () => {
    const { rect, joint } = placeCard({ x: 600, y: 500 }, 240, 120, [], bounds);
    expect(rect.l).toBeGreaterThan(600);
    expect(rect.b).toBeLessThan(500);
    expect(joint).toEqual({ x: rect.l, y: rect.b });
  });
  it("flips to the other side near an edge and avoids the floating UI", () => {
    const right = placeCard({ x: 1400, y: 500 }, 240, 120, [], bounds);
    expect(right.rect.r).toBeLessThanOrEqual(1400);
    const header = { l: 0, t: 0, r: 1440, b: 120 };
    const top = placeCard({ x: 600, y: 150 }, 240, 120, [header], bounds);
    expect(overlaps(top.rect, header)).toBe(false);
    expect(top.rect.t).toBeGreaterThan(150);
  });
  it("stays inside the stage for any head position", () => {
    for (let x = -50; x <= 1500; x += 97) {
      for (let y = -50; y <= 950; y += 83) {
        const { rect } = placeCard({ x, y }, 240, 140, [], bounds);
        expect(rect.l).toBeGreaterThanOrEqual(0);
        expect(rect.r).toBeLessThanOrEqual(1440);
        expect(rect.t).toBeGreaterThanOrEqual(0);
        expect(rect.b).toBeLessThanOrEqual(900);
      }
    }
  });
});
