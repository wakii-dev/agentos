import { describe, expect, it } from "vitest";
import { fadeMask, scrollEdges } from "./useScrollFade";

describe("scrollEdges", () => {
  it("reports no edge when the content fits", () => {
    expect(scrollEdges(0, 500, 500)).toEqual({ start: false, end: false });
  });
  it("reports more below at the top of long content", () => {
    expect(scrollEdges(0, 500, 900)).toEqual({ start: false, end: true });
  });
  it("reports both edges in the middle", () => {
    expect(scrollEdges(200, 500, 900)).toEqual({ start: true, end: true });
  });
  it("treats the very end as the end despite sub-pixel offsets", () => {
    expect(scrollEdges(399, 500, 900)).toEqual({ start: true, end: false });
  });
});

describe("fadeMask", () => {
  it("adds no mask when nothing is cut off", () => {
    expect(fadeMask("y", { start: false, end: false })).toBeUndefined();
  });
  it("fades only the edge that has more content", () => {
    expect(fadeMask("y", { start: false, end: true }, 20)).toBe("linear-gradient(to bottom, black, black calc(100% - 20px), transparent)");
    expect(fadeMask("x", { start: true, end: false }, 20)).toBe("linear-gradient(to right, transparent, black 20px, black)");
  });
  it("fades both edges in the middle", () => {
    expect(fadeMask("y", { start: true, end: true }, 20)).toBe("linear-gradient(to bottom, transparent, black 20px, black calc(100% - 20px), transparent)");
  });
});
