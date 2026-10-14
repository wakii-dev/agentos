import { describe, it, expect } from "vitest";
import { validateGraph } from "@/hooks/useBuilderGraph";

describe("Builder — validateGraph (WP-S14-5)", () => {
  it("returns no errors for a valid DAG", () => {
    const nodes = [
      { id: "s1", type: "transform", position: { x: 0, y: 0 }, data: { label: "Step 1", stepType: "transform" } },
      { id: "s2", type: "rules", position: { x: 0, y: 100 }, data: { label: "Step 2", stepType: "rules" } },
    ];
    const edges = [{ id: "e1", source: "s1", target: "s2" }];
    const errors = validateGraph(nodes, edges);
    expect(errors).toHaveLength(0);
  });

  it("detects a cycle", () => {
    const nodes = [
      { id: "a", type: "transform", position: { x: 0, y: 0 }, data: { label: "A", stepType: "transform" } },
      { id: "b", type: "rules", position: { x: 0, y: 100 }, data: { label: "B", stepType: "rules" } },
    ];
    const edges = [
      { id: "e1", source: "a", target: "b" },
      { id: "e2", source: "b", target: "a" },
    ];
    const errors = validateGraph(nodes, edges);
    expect(errors.some((e) => e.includes("vòng lặp"))).toBe(true);
  });

  it("detects missing node label", () => {
    const nodes = [
      { id: "s1", type: "transform", position: { x: 0, y: 0 }, data: { label: "", stepType: "transform" } },
    ];
    const errors = validateGraph(nodes, []);
    expect(errors.some((e) => e.includes("thiếu tên"))).toBe(true);
  });

  it("detects edge referencing nonexistent node", () => {
    const nodes = [
      { id: "s1", type: "transform", position: { x: 0, y: 0 }, data: { label: "OK", stepType: "transform" } },
    ];
    const edges = [{ id: "e1", source: "s1", target: "ghost" }];
    const errors = validateGraph(nodes, edges);
    expect(errors.some((e) => e.includes("không tồn tại"))).toBe(true);
  });

  it("handles empty graph", () => {
    const errors = validateGraph([], []);
    expect(errors).toHaveLength(0);
  });

  it("handles complex valid DAG with multiple paths", () => {
    const nodes = [
      { id: "a", type: "transform", position: { x: 0, y: 0 }, data: { label: "A", stepType: "transform" } },
      { id: "b", type: "rules", position: { x: 100, y: 100 }, data: { label: "B", stepType: "rules" } },
      { id: "c", type: "report", position: { x: 200, y: 100 }, data: { label: "C", stepType: "report" } },
      { id: "d", type: "action", position: { x: 150, y: 200 }, data: { label: "D", stepType: "action" } },
    ];
    const edges = [
      { id: "e1", source: "a", target: "b" },
      { id: "e2", source: "a", target: "c" },
      { id: "e3", source: "b", target: "d" },
      { id: "e4", source: "c", target: "d" },
    ];
    const errors = validateGraph(nodes, edges);
    expect(errors).toHaveLength(0);
  });

  it("detects self-loop as cycle", () => {
    const nodes = [
      { id: "s1", type: "transform", position: { x: 0, y: 0 }, data: { label: "Self", stepType: "transform" } },
    ];
    const edges = [{ id: "e1", source: "s1", target: "s1" }];
    const errors = validateGraph(nodes, edges);
    expect(errors.some((e) => e.includes("vòng lặp"))).toBe(true);
  });
});
