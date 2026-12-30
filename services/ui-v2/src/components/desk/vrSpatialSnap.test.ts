import { describe, expect, it, vi } from "vitest";
import {
  computeSnappedMoveRect,
  computeSnappedResizeRect,
  createRafScheduler,
  type SpatialRect,
} from "./vrSpatialSnap";

const sibling: SpatialRect = { x: 400, y: 120, width: 320, height: 300 };

describe("vrSpatialSnap", () => {
  it("magnetically snaps moving window left edge to sibling right + 16px gutter and emits a gap guide", () => {
    const moving: SpatialRect = { x: 741, y: 124, width: 300, height: 280 }; // 5px away from 400+320+16=736 and 4px from y=120
    const res = computeSnappedMoveRect(moving, 1400, 800, [sibling], { snapEnabled: true });

    expect(res.rect.x).toBe(736);
    expect(res.rect.y).toBe(120);
    expect(res.snappedX).toBe(true);
    expect(res.snappedY).toBe(true);
    expect(res.guides.some((g) => g.orientation === "v" && g.kind === "gap" && g.pos === 736)).toBe(true);
    expect(res.guides.some((g) => g.orientation === "h" && g.kind === "edge" && g.pos === 120)).toBe(true);
  });

  it("falls back to 16px grid snapping when far from other windows", () => {
    const moving: SpatialRect = { x: 103, y: 205, width: 300, height: 260 };
    const res = computeSnappedMoveRect(moving, 1400, 800, [], { snapEnabled: true });

    expect(res.rect.x % 16).toBe(0);
    expect(res.rect.y % 16).toBe(0);
    expect(res.guides.length).toBe(0);
  });

  it("bypasses snapping smoothly when Alt bypass flag is active", () => {
    const moving: SpatialRect = { x: 103, y: 205, width: 300, height: 260 };
    const res = computeSnappedMoveRect(moving, 1400, 800, [sibling], { snapEnabled: true, bypassSnap: true });

    expect(res.rect.x).toBe(103);
    expect(res.rect.y).toBe(205);
    expect(res.guides.length).toBe(0);
    expect(res.modeLabel).toBe("Tự do (Alt)");
  });

  it("resizes from west edge smoothly while preserving right anchor and enforcing minWidth", () => {
    const origin: SpatialRect = { x: 500, y: 120, width: 400, height: 300 };
    const res = computeSnappedResizeRect(origin, 260, 0, "w", 1400, 800, [], {
      snapEnabled: true,
      minWidth: 260,
    });
    expect(res.rect.x + res.rect.width).toBe(900);
    expect(res.rect.width).toBe(260);
  });

  it("magnetically snaps bottom edge resize to align height with sibling panel", () => {
    const origin: SpatialRect = { x: 40, y: 120, width: 300, height: 250 };
    // sibling bottom is 120 + 300 = 420; dragging dy=+53 -> 423 (3px away from 420)
    const res = computeSnappedResizeRect(origin, 0, 53, "s", 1400, 800, [sibling], { snapEnabled: true });

    expect(res.rect.height).toBe(300);
    expect(res.snappedY).toBe(true);
    expect(res.guides.some((g) => g.orientation === "h" && g.pos === 420)).toBe(true);
  });

  it("coalesces rapid updates inside requestAnimationFrame scheduler", () => {
    const origRaf = window.requestAnimationFrame;
    const queued: FrameRequestCallback[] = [];
    window.requestAnimationFrame = vi.fn((cb: FrameRequestCallback) => {
      queued.push(cb);
      return 42;
    });
    try {
      const scheduler = createRafScheduler();
      const first = vi.fn();
      const second = vi.fn();
      scheduler.schedule(first);
      scheduler.schedule(second);
      expect(window.requestAnimationFrame).toHaveBeenCalledTimes(1);
      queued[0]?.(16);
      expect(first).not.toHaveBeenCalled();
      expect(second).toHaveBeenCalledTimes(1);
    } finally {
      window.requestAnimationFrame = origRaf;
    }
  });
});
