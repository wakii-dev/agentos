import { describe, expect, it } from "vitest";
import { layoutBubbles, layoutPlates, overlaps, personRects, resolve, type PlateInput, type Rect } from "./nameplateLayout";

const BOUNDS: Rect = { l: 6, t: 6, r: 1434, b: 894 };
const at = (x: number, y: number, w = 120, h = 30): Rect => ({ l: x, t: y, r: x + w, b: y + h });
const plate = (id: string, rect: Rect, active = false): PlateInput => ({ id, rect, active });

function assertNoOverlap(rects: Rect[]) {
  rects.forEach((a, i) => rects.slice(i + 1).forEach((b) => expect(overlaps(a, b)).toBe(false)));
}

describe("nameplate layout", () => {
  it("leaves plates alone when nothing is in the way", () => {
    const out = layoutPlates([plate("a", at(100, 100)), plate("b", at(400, 100))], [], BOUNDS);
    expect(out.get("a")).toEqual(at(100, 100));
    expect(out.get("b")).toEqual(at(400, 100));
  });

  it("never lets plates overlap, even when many project to the same spot", () => {
    const plates = Array.from({ length: 12 }, (_, i) => plate(`w${i}`, at(300 + i * 3, 300 + i * 2), i < 4));
    assertNoOverlap([...layoutPlates(plates, [], BOUNDS).values()]);
  });

  it("never drops an active plate; idle plates give way", () => {
    const out = layoutPlates([plate("idle", at(300, 300)), plate("busy", at(310, 305), true)], [], BOUNDS);
    expect(out.has("busy")).toBe(true);
    expect(out.has("idle")).toBe(false);
  });

  it("keeps an active plate on stage and out from under the floating UI", () => {
    const hud = at(20, 20, 340, 200);
    const out = layoutPlates([plate("busy", at(100, 100), true)], [hud], BOUNDS);
    const placed = out.get("busy");
    expect(placed).toBeDefined();
    expect(overlaps(placed as Rect, hud)).toBe(false);
  });

  it("hides an idle plate under the floating UI instead of clipping it", () => {
    expect(layoutPlates([plate("idle", at(100, 100))], [at(20, 20, 340, 200)], BOUNDS).has("idle")).toBe(false);
  });

  it("pulls a plate back inside the stage instead of clipping it at the frame", () => {
    const placed = layoutPlates([plate("edge", at(1400, 880))], [], BOUNDS).get("edge") as Rect;
    expect(placed.r).toBeLessThanOrEqual(BOUNDS.r);
    expect(placed.b).toBeLessThanOrEqual(BOUNDS.b);
  });

  it("reports when no position fits rather than returning an overlapping one", () => {
    expect(resolve(at(100, 100), [BOUNDS], BOUNDS)).toBeNull();
  });
});

describe("a crowd of active tags", () => {
  it("gives every one a place of its own, even when they all want the same spot", () => {
    const bounds = { l: 0, t: 0, r: 1440, b: 900 };
    const plates = Array.from({ length: 10 }, (_, i) => ({ id: `p${i}`, active: true, rect: { l: 600, r: 800, t: 400, b: 450 } }));
    const placed = [...layoutPlates(plates, [{ l: 500, r: 900, t: 300, b: 390 }], bounds).values()];
    expect(placed).toHaveLength(10);
    for (let i = 0; i < placed.length; i++) for (let j = i + 1; j < placed.length; j++) expect(overlaps(placed[i], placed[j])).toBe(false);
  });
});

describe("a tag that would stray from its head", () => {
  const bounds = { l: 0, t: 0, r: 1440, b: 900 };
  it("is hidden when the only free place is further than maxShift, kept when the nudge is small", () => {
    // A wall of chrome around the plate: the nearest free spot is far away.
    const wall = { l: 0, r: 1440, t: 200, b: 700 };
    const far = layoutPlates([{ id: "a", active: true, rect: { l: 600, r: 800, t: 420, b: 470 } }], [wall], bounds, 150);
    expect(far.has("a")).toBe(false);
    const near = layoutPlates([{ id: "b", active: true, rect: { l: 600, r: 800, t: 420, b: 470 } }], [{ l: 600, r: 800, t: 460, b: 480 }], bounds, 150);
    expect(near.has("b")).toBe(true);
  });
  it("is placed wherever it fits when no limit is given (banners)", () => {
    const wall = { l: 0, r: 1440, t: 200, b: 700 };
    expect(layoutPlates([{ id: "a", active: true, rect: { l: 600, r: 800, t: 420, b: 470 } }], [wall], bounds).has("a")).toBe(true);
  });
});

describe("a speech bubble never covers a person (Gate 6B blind review)", () => {
  const bounds = { l: 0, t: 0, r: 1440, b: 900 };
  const bubble = (id: string, rect: Rect): PlateInput => ({ id, active: true, rect });
  const person = (id: string, x: number, top: number, feet: number, headPx: number) => {
    const r = personRects({ x, y: top + headPx / 2 }, { x, y: top }, { x, y: feet }, headPx);
    return { body: { id, ...r.body }, head: { id, ...r.head } };
  };
  // A team row behind the speaker, as the tower section shows it: small figures just above the speaker's head.
  const team = Array.from({ length: 6 }, (_, i) => person(`t${i}`, 620 + i * 30, 150, 190, 10));

  it("moves off every figure on screen", () => {
    const out = layoutBubbles([bubble("s", { l: 600, r: 790, t: 125, b: 172 })], [], team.map((p) => p.body), team.map((p) => p.head), bounds, 150);
    const r = out.get("s");
    expect(r).toBeDefined();
    for (const p of team) expect(overlaps(r as Rect, p.body)).toBe(false);
  });

  it("keeps at least off the faces, and off the speaker, when whole figures cannot be cleared within reach", () => {
    // Bodies fill the band the bubble could reach; the faces leave room. The speaker is one of them.
    const crowd = Array.from({ length: 40 }, (_, i) => person(i === 19 ? "s" : `c${i}`, 20 + i * 36, 290, 560, 12));
    const out = layoutBubbles([bubble("s", { l: 629, r: 779, t: 330, b: 377 })], [{ l: 0, r: 1440, t: 0, b: 280 }], crowd.map((p) => p.body), crowd.map((p) => p.head), bounds, 150);
    const r = out.get("s");
    expect(r).toBeDefined();
    for (const p of crowd) expect(overlaps(r as Rect, p.head)).toBe(false);
    expect(overlaps(r as Rect, crowd[19].body)).toBe(false);
  });

  it("is not drawn at all rather than over someone's face", () => {
    const wall = Array.from({ length: 30 }, (_, i) => ({ id: `w${i}`, l: 0, r: 1440, t: i * 30, b: i * 30 + 29 }));
    const out = layoutBubbles([bubble("s", { l: 600, r: 790, t: 330, b: 377 })], [], wall, wall, bounds, 150);
    expect(out.has("s")).toBe(false);
  });
});
