/**
 * Frontier-batching topology for the trial preview (TD-0094).
 *
 * `frontierBatchIndex` used to be exported from the `TeamCreation` page component, which
 * forced the trial-only `trialBatchByName` memo to stay in the host: a hook that wanted
 * to own the memo would have to import `frontierBatchIndex` from the page, and the page
 * imports the hook → an import cycle. Moving the two pure, render-free functions into
 * this leaf module (no React, no page import) lets BOTH the host and any trial hook import
 * them without a cycle. VERBATIM move — logic unchanged.
 */

// ── R-12: frontier batching for the trial preview ────────────────────────────
// Mirror the runtime `_run_frontier` topology (Kahn level-order) so the trial preview
// reflects the REAL parallelism: every agent whose predecessors have all completed runs
// in the SAME batch (shown concurrent), not a misleading strict topo-line. Independent
// agents (no edge between them) land in one batch. A cyclic/broken graph degrades to a
// single batch (every agent), never throws.
export function computeFrontierBatches(
  agents: Array<{ id: string }>,
  edges: Array<{ source: string; target: string }>,
): string[][] {
  const ids = agents.map((a) => a.id);
  const idSet = new Set(ids);
  const indeg = new Map<string, number>(ids.map((id) => [id, 0]));
  const adj = new Map<string, string[]>(ids.map((id) => [id, []]));
  for (const e of edges) {
    if (!idSet.has(e.source) || !idSet.has(e.target)) continue;
    adj.get(e.source)!.push(e.target);
    indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1);
  }
  const batches: string[][] = [];
  const remaining = new Set(ids);
  // Iterate frontiers: each frontier = all currently-ready (indeg 0) nodes.
  while (remaining.size > 0) {
    const frontier = [...remaining].filter((id) => (indeg.get(id) ?? 0) === 0);
    if (frontier.length === 0) {
      // Cycle (or unresolved indeg) — emit the rest as one batch to stay total.
      batches.push([...remaining]);
      break;
    }
    batches.push(frontier);
    for (const id of frontier) {
      remaining.delete(id);
      for (const nxt of adj.get(id) ?? []) indeg.set(nxt, (indeg.get(nxt) ?? 1) - 1);
    }
  }
  return batches;
}

/** Map an agent id → its 1-based frontier batch index (R-12). Agents in the same batch
 *  ran concurrently in the real `_run_frontier` schedule. */
export function frontierBatchIndex(
  agents: Array<{ id: string }>,
  edges: Array<{ source: string; target: string }>,
): Map<string, number> {
  const batches = computeFrontierBatches(agents, edges);
  const m = new Map<string, number>();
  batches.forEach((batch, i) => batch.forEach((id) => m.set(id, i + 1)));
  return m;
}
