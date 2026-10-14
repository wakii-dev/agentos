import type { Node, Edge } from "@xyflow/react";

/** DSL JSON format as stored in templates */
export interface DslDefinition {
  nodes: DslNode[];
  edges: DslEdge[];
  metadata?: Record<string, unknown>;
  [key: string]: unknown; // preserve unknown fields
}

export interface DslNode {
  id: string;
  type: string;
  position: { x: number; y: number };
  data: Record<string, unknown>;
  [key: string]: unknown;
}

export interface DslEdge {
  id: string;
  source: string;
  target: string;
  [key: string]: unknown;
}

/** Deserialize DSL JSON → ReactFlow nodes + edges */
export function deserializeDsl(json: DslDefinition): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = (json.nodes || []).map((n) => ({
    id: n.id,
    type: n.type || "transform",
    position: n.position || { x: 0, y: 0 },
    data: { ...n.data, stepType: n.type || "transform", _extra: extractExtra(n, ["id", "type", "position", "data"]) },
  }));
  const edges: Edge[] = (json.edges || []).map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    ...(Object.keys(extractExtra(e, ["id", "source", "target"])).length > 0 ? { data: { _extra: extractExtra(e, ["id", "source", "target"]) } } : {}),
  }));
  return { nodes, edges };
}

/** Serialize ReactFlow nodes + edges → DSL JSON (preserving unknown fields) */
export function serializeDsl(nodes: Node[], edges: Edge[], metadata?: Record<string, unknown>): DslDefinition {
  const dslNodes: DslNode[] = nodes.map((n) => {
    const extra = (n.data?._extra as Record<string, unknown>) || {};
    const { stepType, _extra, ...rest } = (n.data || {}) as Record<string, unknown>;
    return { id: n.id, type: (stepType as string) || n.type || "transform", position: n.position, data: rest, ...extra };
  });
  const dslEdges: DslEdge[] = edges.map((e) => {
    const extra = (e.data?._extra as Record<string, unknown>) || {};
    return { id: e.id, source: e.source, target: e.target, ...extra };
  });
  return { nodes: dslNodes, edges: dslEdges, ...(metadata ? { metadata } : {}) };
}

function extractExtra(obj: Record<string, unknown>, knownKeys: string[]): Record<string, unknown> {
  const extra: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (!knownKeys.includes(k)) extra[k] = v;
  }
  return extra;
}
