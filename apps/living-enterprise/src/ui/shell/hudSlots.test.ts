import { describe, expect, it } from "vitest";
import { overlapArea, pickHudSlot, slotRects, workerObstacle, type Rect } from "./hudSlots";
import { BOTTOM_INSET, MARGIN, RAIL_W, TOP_BAND_BOTTOM } from "./layout";

const VIEWPORT = { width: 1280, height: 720 };
const HUD = { width: 260, height: 60 };
const slots = slotRects(VIEWPORT, HUD, { right: MARGIN, bottom: BOTTOM_INSET });
const inflate = (r: Rect, by: number): Rect => ({ left: r.left - by, top: r.top - by, right: r.right + by, bottom: r.bottom + by });

describe("slotRects", () => {
  it("keeps every slot clear of the rail, the KPI strip and the timeline", () => {
    for (const r of Object.values(slots)) {
      expect(r.left).toBeGreaterThanOrEqual(MARGIN + RAIL_W);
      expect(r.top).toBeGreaterThanOrEqual(TOP_BAND_BOTTOM);
      expect(r.bottom).toBeLessThanOrEqual(VIEWPORT.height - BOTTOM_INSET);
      expect(r.right).toBeLessThanOrEqual(VIEWPORT.width - MARGIN);
    }
  });

  it("moves the right-hand slots clear of an open panel", () => {
    const open = slotRects(VIEWPORT, HUD, { right: MARGIN + 400 + MARGIN, bottom: BOTTOM_INSET });
    expect(open["bottom-right"].right).toBe(VIEWPORT.width - 424);
    expect(open["top-right"].right).toBe(VIEWPORT.width - 424);
  });
});

describe("workerObstacle", () => {
  it("covers the nameplate and the seated figure below it", () => {
    const plate: Rect = { left: 500, top: 300, right: 620, bottom: 340 };
    const o = workerObstacle(plate);
    expect(o.left).toBeLessThan(plate.left);
    expect(o.right).toBeGreaterThan(plate.right);
    expect(o.top).toBeLessThan(plate.top);
    expect(o.bottom).toBeGreaterThanOrEqual(plate.bottom + 180);
  });

  it("grows with a large plate (close-up camera)", () => {
    const small = workerObstacle({ left: 0, top: 0, right: 100, bottom: 40 });
    const large = workerObstacle({ left: 0, top: 0, right: 100, bottom: 80 });
    expect(large.bottom - 80).toBe(360);
    expect(small.bottom - 40).toBe(180);
  });
});

describe("pickHudSlot", () => {
  it("stays in the preferred slot when nothing is in the way", () => {
    expect(pickHudSlot("bottom-left", slots, [])).toBe("bottom-left");
  });

  it("moves away when an active worker would be covered", () => {
    const worker = inflate(slots["bottom-left"], -5);
    const chosen = pickHudSlot("bottom-left", slots, [worker]);
    expect(chosen).toBe("top-left");
    expect(overlapArea(slots[chosen], worker)).toBe(0);
  });

  it("does not wander back while the current slot is still free", () => {
    expect(pickHudSlot("top-right", slots, [])).toBe("top-right");
  });

  it("skips every covered slot", () => {
    const obstacles = [slots["bottom-left"], slots["top-left"], slots["top-right"]];
    expect(pickHudSlot("bottom-left", slots, obstacles)).toBe("bottom-right");
  });

  it("takes the least covered slot when none is free", () => {
    const smallest = inflate(slots["top-right"], -25);
    const obstacles = [slots["bottom-left"], slots["bottom-right"], slots["top-left"], smallest];
    expect(pickHudSlot("bottom-left", slots, obstacles)).toBe("top-right");
  });
});
