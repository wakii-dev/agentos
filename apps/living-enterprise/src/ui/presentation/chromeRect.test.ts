import { describe, expect, it } from "vitest";
import { freeRect, type Box } from "./chromeRect";

const box = (left: number, top: number, right: number, bottom: number): Box => ({ left, top, right, bottom });

describe("freeRect", () => {
  it("keeps a grid-cell stage whole when the shell sits around it", () => {
    const stage = box(248, 156, 1024, 772);
    const shell = [box(8, 8, 240, 892), box(248, 8, 1432, 64), box(248, 72, 1432, 148), box(1032, 156, 1432, 772), box(248, 780, 1432, 892)];
    expect(freeRect(stage, shell)).toEqual(stage);
  });
  it("carves a full-viewport stage around floating KPI, timeline, nav and panel", () => {
    const viewport = box(0, 0, 1440, 900);
    const floating = [box(16, 16, 1424, 96), box(16, 780, 1424, 884), box(16, 112, 80, 764), box(1024, 112, 1424, 764)];
    expect(freeRect(viewport, floating)).toEqual(box(80, 96, 1024, 780));
  });
  it("gives way to a drawer that overlaps the stage edge", () => {
    expect(freeRect(box(248, 156, 1024, 772), [box(992, 72, 1432, 892)]).right).toBe(992);
  });
  it("ignores hidden and non-overlapping obstacles", () => {
    const stage = box(0, 0, 100, 100);
    expect(freeRect(stage, [box(50, 50, 50, 50), box(200, 0, 300, 100)])).toEqual(stage);
  });
});
