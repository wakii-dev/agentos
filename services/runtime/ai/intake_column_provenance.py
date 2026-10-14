"""Cross-agent column provenance for the picker edit surface (spec intake-column-provenance-picker).

Given a built WorkflowDefinition (current_graph + agent_specs), computes FOR EACH AGENT the
set of columns available at its INPUT — i.e. every column produced by the upstream agents
that feed into it via graph edges — plus the provenance label so the FE can show
"sum_DueDebitAmount — from agent <name> (<op kind>)" in the picker dropdown.

This solves the TD-0028 discoverability problem: the picker for agent N currently only
shows columns from that agent's OWN spec (``agentSpecColumns``); it is blind to columns
produced by agent N-1. Here we thread produced-columns ACROSS agents following the DAG
so every agent's picker knows what upstream agents emit.

Design:
  • BE provides STABLE data-flow provenance (which agent produced which column, via which op).
  • FE computes the LIVE step-ordinal (which number "bước" the agent currently is) from
    DraftState/graph order — not baked here (would go stale on drag/reorder without save).

Pure + deterministic, no I/O. Reuses ``_thread_known_after_op`` / ``produced_columns``
from ``intake_column_thread`` / ``intake_column_check`` (lazy import to avoid cycles).
"""
from __future__ import annotations

from typing import Any


# ── Column provenance item ───────────────────────────────────────────────────────────────

def _emitted_columns(spec: dict[str, Any], initial_known: set[str]) -> list[dict[str, Any]]:
    """Columns emitted BY agent ``spec`` given it received ``initial_known`` as input.
    Returns provenance items. Separate from ``_produced_by_spec`` so ``agent_input_columns``
    can pass the real upstream columns as the starting set."""
    from .intake_column_thread import _thread_known_after_op

    agent_id = spec.get("agent_id") or spec.get("id") or ""
    agent_name = spec.get("name") or agent_id
    ops = spec.get("operations") or []
    known = set(initial_known)
    seen_before = set(initial_known)
    result: list[dict[str, Any]] = []
    for op in ops:
        if not isinstance(op, dict):
            continue
        op_kind = str(op.get("kind") or op.get("op") or "").strip().lower()
        known_after = _thread_known_after_op(known, op)
        # new columns produced by THIS op (not already in known)
        for col in sorted(known_after - known):
            if col not in seen_before:
                seen_before.add(col)
                result.append({
                    "column": col,
                    "producing_agent_id": agent_id,
                    "producing_agent_name": agent_name,
                    "op_kind": op_kind,
                })
        known = known_after
    # Pass-through: columns received from upstream that this agent keeps (all of known
    # after all ops, minus what was already recorded as produced-by-this-agent).
    produced_by_me = {item["column"] for item in result}
    for col in sorted(known):
        if col in initial_known and col not in produced_by_me:
            # It came from upstream — provenance stays with original producer (caller
            # will supply the correct provenance item from the upstream agent's result).
            pass  # not re-recorded here; caller uses upstream's provenance items directly
    return result


def _topo_order(nodes: list[dict], edges: list[dict]) -> list[str]:
    """Topological order of node ids (Kahn's algorithm). Fail-safe: cycles / disconnected
    nodes are included in an arbitrary (but deterministic) suffix so the function never
    raises. The returned list is the order agents should be processed to thread provenance
    correctly (upstream before downstream)."""
    ids = [str(n.get("id") or "") for n in nodes if n.get("id")]
    in_degree: dict[str, int] = {nid: 0 for nid in ids}
    successors: dict[str, list[str]] = {nid: [] for nid in ids}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src in in_degree and tgt in in_degree:
            in_degree[tgt] = in_degree.get(tgt, 0) + 1
            successors.setdefault(src, []).append(tgt)
    queue = sorted(nid for nid, deg in in_degree.items() if deg == 0)  # sorted for determinism
    order: list[str] = []
    while queue:
        nid = queue.pop(0)
        order.append(nid)
        for succ in sorted(successors.get(nid, [])):
            in_degree[succ] -= 1
            if in_degree[succ] == 0:
                queue.append(succ)
    # Append any remaining (cycle members / disconnected) in stable order
    remaining = [nid for nid in ids if nid not in set(order)]
    return order + sorted(remaining)


def agent_input_columns(
    agent_specs: list[dict[str, Any]],
    graph: dict[str, Any] | None,
    *,
    known_sample_columns: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """For each agent, the columns available at its INPUT — from upstream agents in the
    graph + the initial sample header — with provenance (producing agent id/name/op kind).

    Returns ``{agent_id: [{column, producing_agent_id, producing_agent_name, op_kind}]}``.
    An agent with no upstream in the graph gets only the sample columns (provenance =
    ``"source"`` / ``""``). The result is DETERMINISTIC (topo order, sorted column names)
    and safe to JSON-serialize. Spec: intake-column-provenance-picker R-1.

    Args:
        agent_specs: the session's ``agent_specs`` list.
        graph: the session's ``current_graph`` ({nodes, edges}).
        known_sample_columns: the union of sampled source headers (if available), used
            as the root known-column set for source agents (no incoming edges).
    """
    if not agent_specs:
        return {}
    g = graph or {}
    nodes: list[dict] = g.get("nodes") or []
    edges: list[dict] = g.get("edges") or []

    # Index specs by agent_id for fast lookup.
    spec_by_id: dict[str, dict] = {
        str(s.get("agent_id") or s.get("id") or ""): s
        for s in agent_specs if isinstance(s, dict)
    }

    # Build reverse-edge map (target → list of sources).
    preds: dict[str, list[str]] = {str(n.get("id") or ""): [] for n in nodes if n.get("id")}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if tgt in preds:
            preds[tgt].append(src)

    # Sample-column provenance items (root, no producing agent).
    sample_items: list[dict[str, Any]] = [
        {"column": c, "producing_agent_id": "", "producing_agent_name": "Nguồn", "op_kind": "source"}
        for c in (known_sample_columns or [])
        if isinstance(c, str) and c.strip()
    ]

    # Thread across agents in topo order; accumulate INPUT columns per agent.
    order = _topo_order(nodes, edges)
    result: dict[str, list[dict[str, Any]]] = {}
    # Per-agent OUTPUT columns (provenance items), populated as we walk topo order.
    # Key = agent_id; value = list of {column, ...} items this agent emits downstream.
    output_items: dict[str, list[dict[str, Any]]] = {}

    for aid in order:
        upstream_ids = preds.get(aid, [])
        seen: set[str] = set()
        input_items: list[dict[str, Any]] = []

        if not upstream_ids:
            # Source agent (no incoming edges) — starts from sample columns.
            for item in sample_items:
                col = item["column"]
                if col not in seen:
                    seen.add(col)
                    input_items.append(item)
        else:
            for upid in order:  # walk topo order so upstream is processed first
                if upid not in upstream_ids:
                    continue
                for item in output_items.get(upid, []):
                    col = item["column"]
                    if col not in seen:
                        seen.add(col)
                        input_items.append(item)

        result[aid] = input_items

        # Compute this agent's OUTPUT: own produced columns + pass-through of inputs.
        spec = spec_by_id.get(aid)
        if spec:
            initial_known = {item["column"] for item in input_items}
            new_cols = _emitted_columns(spec, initial_known)
            # Build output = pass-through (upstream items for columns this agent keeps)
            # + newly produced columns.
            produced_by_me = {item["column"] for item in new_cols}
            passthrough = [item for item in input_items if item["column"] not in produced_by_me]
            output_items[aid] = passthrough + new_cols
        else:
            output_items[aid] = list(input_items)

    return result


__all__ = ["agent_input_columns"]
