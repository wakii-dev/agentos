import { describe, expect, it } from "vitest";
import type { MissionStep } from "@/domain/types";
import { layoutDag, pointOnEdge, stepDepths } from "./dagLayout";

const step = (id: string, inputs: string[] = []): MissionStep => ({ id, name: { vi: id, en: id }, workerId: "w", inputs });

describe("dagLayout", () => {
  it("assigns longest-path depths", () => {
    const d = stepDepths([step("a"), step("b", ["a"]), step("c", ["a"]), step("d", ["b", "c"]), step("e", ["a", "d"])]);
    expect([...d.entries()]).toEqual([["a", 0], ["b", 1], ["c", 1], ["d", 2], ["e", 3]]);
  });
  it("throws on cycles and unknown inputs", () => {
    expect(() => stepDepths([step("a", ["b"]), step("b", ["a"])])).toThrow(/cycle/);
    expect(() => stepDepths([step("a", ["zz"])])).toThrow(/unknown/);
  });
  it("widens nodes to fit the column, keeps the minimum and caps the maximum", () => {
    const row = [step("a"), step("b"), step("c")];
    expect(layoutDag(row, { nodeW: 80, fitWidth: 330, gapX: 10, padding: 5 }).nodeW).toBe(100);
    expect(layoutDag(row, { nodeW: 150, fitWidth: 330, gapX: 10, padding: 5 }).nodeW).toBe(150);
    expect(layoutDag([step("a")], { nodeW: 80, fitWidth: 900, maxNodeW: 200 }).nodeW).toBe(200);
  });
  it("places rows centred and draws one edge per input", () => {
    const l = layoutDag([step("a"), step("b", ["a"]), step("c", ["a"]), step("d", ["b", "c"])], { nodeW: 100, nodeH: 40, gapX: 10, gapY: 20, padding: 0 });
    expect(l.width).toBe(210);
    expect(l.height).toBe(3 * 40 + 2 * 20);
    const a = l.nodes.find((n) => n.id === "a")!;
    expect(a.x).toBe(55);
    expect(l.edges).toHaveLength(4);
    const e = l.edges.find((x) => x.from === "a" && x.to === "b")!;
    expect(pointOnEdge(e, 0)).toEqual({ x: e.x1, y: e.y1 });
    expect(pointOnEdge(e, 1)).toEqual({ x: e.x2, y: e.y2 });
  });
});
