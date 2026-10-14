import { describe, it, expect } from "vitest";
import { deserializeDsl, serializeDsl, type DslDefinition } from "@/lib/dsl-serializer";
import linearFixture from "./fixtures/linear-pipeline.json";
import branchingFixture from "./fixtures/branching-pipeline.json";

describe("DSL serializer — round-trip (WP-S14-4)", () => {
  it("linear pipeline: deserialize → serialize produces identical JSON", () => {
    const input = linearFixture as DslDefinition;
    const { nodes, edges } = deserializeDsl(input);
    const output = serializeDsl(nodes, edges, input.metadata as Record<string, unknown>);

    expect(output.nodes).toHaveLength(input.nodes.length);
    expect(output.edges).toHaveLength(input.edges.length);
    // Verify structural equality (node ids, types, data, positions)
    for (let i = 0; i < input.nodes.length; i++) {
      expect(output.nodes[i].id).toBe(input.nodes[i].id);
      expect(output.nodes[i].type).toBe(input.nodes[i].type);
      expect(output.nodes[i].position).toEqual(input.nodes[i].position);
      expect(output.nodes[i].data).toEqual(input.nodes[i].data);
    }
    for (let i = 0; i < input.edges.length; i++) {
      expect(output.edges[i].id).toBe(input.edges[i].id);
      expect(output.edges[i].source).toBe(input.edges[i].source);
      expect(output.edges[i].target).toBe(input.edges[i].target);
    }
    expect(output.metadata).toEqual(input.metadata);
  });

  it("branching pipeline: deserialize → serialize preserves unknown fields", () => {
    const input = branchingFixture as unknown as DslDefinition;
    const { nodes, edges } = deserializeDsl(input);
    const output = serializeDsl(nodes, edges, input.metadata as Record<string, unknown>);

    expect(output.nodes).toHaveLength(input.nodes.length);
    expect(output.edges).toHaveLength(input.edges.length);

    // Verify unknown field preservation on node
    const reportNode = output.nodes.find((n) => n.id === "report");
    expect(reportNode?.customField).toBe("preserved");

    // Verify unknown field preservation on edge (label)
    const e2 = output.edges.find((e) => e.id === "e2");
    expect(e2?.label).toBe("high_value");

    // Verify metadata preserved
    expect(output.metadata).toEqual(input.metadata);
  });

  it("empty graph round-trips cleanly", () => {
    const input: DslDefinition = { nodes: [], edges: [] };
    const { nodes, edges } = deserializeDsl(input);
    const output = serializeDsl(nodes, edges);
    expect(output).toEqual({ nodes: [], edges: [] });
  });
});
