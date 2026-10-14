/* Tiện ích đồ thị thuần (không phụ thuộc React) — dễ test.
   Dùng cho highlight lineage: hover 1 node -> soi upstream + downstream. */

export interface Adjacency {
  forward: Map<string, string[]>;
  backward: Map<string, string[]>;
}

interface Pair {
  from: string;
  to: string;
}

function push(map: Map<string, string[]>, key: string, value: string): void {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

export function buildAdjacency(edges: ReadonlyArray<Pair>): Adjacency {
  const forward = new Map<string, string[]>();
  const backward = new Map<string, string[]>();
  for (const e of edges) {
    push(forward, e.from, e.to);
    push(backward, e.to, e.from);
  }
  return { forward, backward };
}

/** Node + toàn bộ upstream + downstream. BFS lặp -> an toàn với đồ thị có vòng. */
export function lineageOf(focusId: string, adj: Adjacency): Set<string> {
  const set = new Set<string>([focusId]);
  const walk = (graph: Map<string, string[]>) => {
    const stack = [focusId];
    while (stack.length) {
      const cur = stack.pop() as string;
      for (const next of graph.get(cur) ?? []) {
        if (!set.has(next)) {
          set.add(next);
          stack.push(next);
        }
      }
    }
  };
  walk(adj.forward);
  walk(adj.backward);
  return set;
}
