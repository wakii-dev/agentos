import { describe, expect, it } from "vitest";
import { floorY } from "@/engine/levels";
import { AMBIENT_GAIN, FLASH_GAIN, HEAD_GAIN, packetDots, PAGE_M, TAIL_DOTS, TAIL_DOTS_SHORT, TAIL_GAIN, type DotKind } from "./glow";
import { type PacketRoute } from "./route";
import { blankPhase, DOCK_AT, packetPhase } from "./timeline";

/** Bloom catches only what is brighter than this (src/scene/Effects.tsx luminanceThreshold). */
const BLOOM_THRESHOLD = 1.2;

/** A straight 10 m aisle on the ground floor, from x = 0 to x = 10. */
const ROUTE: PacketRoute = {
  plan: [[0, 0], [10, 0]], cum: [0, 10], length: 10, from: [0, floorY(0) + 1.1, 0], to: [10, floorY(0) + 1.1, 0],
  aisle: [0, 10], direct: false, cruiseY: 1.5, ys: null, shaft: null,
};

interface Dot { x: number; y: number; size: number; gain: number; kind: DotKind }
const dots = (local: number, o: { ambient?: boolean; lite?: boolean; reducedMotion?: boolean } = {}): Dot[] => {
  const out: Dot[] = [];
  const reducedMotion = !!o.reducedMotion;
  packetDots(ROUTE, packetPhase(local, reducedMotion, blankPhase()), { ambient: !!o.ambient, lite: !!o.lite, reducedMotion }, (x, y, _z, size, gain, kind) => out.push({ x, y, size, gain, kind }));
  return out;
};

describe("a work packet drawn as light", () => {
  it("in flight: a head, then a trail behind it along the route, smaller and dimmer away from the head", () => {
    const d = dots(0.2);
    expect(d[0].kind).toBe("head");
    const tail = d.filter((x) => x.kind === "tail");
    expect(tail).toHaveLength(TAIL_DOTS);
    let prev = d[0];
    for (const t of tail) {
      expect(t.x).toBeLessThan(prev.x);
      expect(t.size).toBeLessThanOrEqual(prev.size);
      expect(t.gain).toBeLessThanOrEqual(prev.gain);
      prev = t;
    }
    // A short trail (well under a metre and a half), not a beam across the floor.
    expect(d[0].x - tail[tail.length - 1].x).toBeLessThan(1.6);
  });

  it("only a mission head blooms; the trail and ambient traffic stay under the threshold", () => {
    expect(dots(0.2)[0].gain).toBeCloseTo(HEAD_GAIN, 5);
    expect(HEAD_GAIN * 0.53).toBeGreaterThan(BLOOM_THRESHOLD); // cyan's luminance ≈ 0.53
    expect(TAIL_GAIN).toBeLessThan(BLOOM_THRESHOLD);
    expect(FLASH_GAIN).toBeLessThan(BLOOM_THRESHOLD);
    expect(AMBIENT_GAIN).toBeLessThan(BLOOM_THRESHOLD);
    const amb = dots(0.2, { ambient: true });
    expect(amb.filter((x) => x.kind === "tail")).toHaveLength(TAIL_DOTS_SHORT);
    expect(amb[0].size).toBeLessThan(dots(0.2)[0].size);
  });

  it("the lite tier keeps a shorter trail", () => {
    expect(dots(0.2, { lite: true }).filter((x) => x.kind === "tail")).toHaveLength(TAIL_DOTS_SHORT);
  });

  it("docking: no trail, the receiver's monitor flashes; ambient never flashes", () => {
    const d = dots(DOCK_AT + 0.01);
    expect(d.some((x) => x.kind === "tail")).toBe(false);
    const flash = d.find((x) => x.kind === "flash")!;
    expect(flash.x).toBe(10);
    expect(dots(DOCK_AT + 0.01, { ambient: true }).some((x) => x.kind === "flash")).toBe(false);
  });

  it("reduced motion: no travel and no trail; the light fades in at the receiver", () => {
    const d = dots(0.2, { reducedMotion: true });
    expect(d.some((x) => x.kind === "tail")).toBe(false);
    expect(d[0].x).toBe(10);
  });

  it("long gone: nothing", () => {
    expect(dots(0.95)).toEqual([]);
  });
});

// Review, intro 04: "a pale blurry ball, no document shape, no visible trail". A mission packet is a page.
describe("a mission packet carries a page", () => {
  it("draws a page at the head while it travels, paper bright: under the bloom threshold, so nothing flares", () => {
    const d = dots(0.2);
    const page = d.filter((x) => x.kind === "page");
    expect(page).toHaveLength(1);
    expect(page[0].x).toBeCloseTo(d[0].x, 6);
    expect(page[0].y).toBeCloseTo(d[0].y, 6);
    expect(page[0].size).toBeCloseTo(PAGE_M, 6);
    expect(page[0].gain).toBeLessThan(BLOOM_THRESHOLD);
  });

  it("the page comes after the head and the trail, so it covers the glow behind it", () => {
    const kinds = dots(0.2).map((x) => x.kind);
    expect(kinds.indexOf("page")).toBeGreaterThan(kinds.lastIndexOf("tail"));
    expect(kinds.indexOf("page")).toBeGreaterThan(kinds.indexOf("head"));
  });

  it("ambient traffic stays light: no page", () => {
    expect(dots(0.2, { ambient: true }).some((x) => x.kind === "page")).toBe(false);
  });

  it("sinks with the docking and is gone with it", () => {
    expect(dots(0.2).find((x) => x.kind === "page")!.size).toBeGreaterThan(dots(0.45).find((x) => x.kind === "page")?.size ?? 0);
    expect(dots(0.5).some((x) => x.kind === "page")).toBe(false);
  });

  it("is there under reduced motion too, at the receiver, without a trail", () => {
    const d = dots(0.2, { reducedMotion: true });
    expect(d.find((x) => x.kind === "page")!.x).toBe(10);
    expect(d.some((x) => x.kind === "tail")).toBe(false);
  });

  it("a packet drawn larger than life stretches its trail with it", () => {
    const span = (stretch?: number) => {
      const out: number[] = [];
      packetDots(ROUTE, packetPhase(0.3, false, blankPhase()), { ambient: false, lite: false, reducedMotion: false, stretch }, (x, _y, _z, _s, _g, kind) => { if (kind === "tail") out.push(x); });
      return Math.max(...out) - Math.min(...out);
    };
    expect(span(2)).toBeCloseTo(span() * 2, 5);
  });
});
