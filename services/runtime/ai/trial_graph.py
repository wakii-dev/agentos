"""Graph walk of the trial runner: topological order + pending nodes (spec teach-compose-v2
D-6). Split out of ``trial_runner`` (file-size health); re-exported there.

Harness mapping (rules §0): **Validation** — the trial reports honestly what ran.

A ``pending`` node (D-6: a step the composer could not build yet — no op, a reason, a
question) is never executed and never silently dropped:

* it gets its own ``skipped`` row carrying ``pending: true`` + its ``reason``;
* its output name (``<id>_out``, the name the real skill will have — the compiler wired
  every consumer to it) is fed with its single upstream frame (input passed through), so the
  steps after it still run on real data; with no single upstream frame the name is blocked
  (consumers get the existing R-4 ``skipped`` row);
* every row downstream of a pending node is flagged ``upstream_pending: true`` — its verdict
  is about a flow that is not the final one yet.

A pending row is ``skipped``, so ``_gate_status`` never rolls the run up to ``pass``.
"""
from __future__ import annotations

from collections import deque
from typing import Any

from .process_ir.enums import PENDING
from .trial_inputs import _SKIPPED, _declared_outputs
from .trial_map import fold_maps_onto_bodies


def _topological_order(graph: dict) -> list[str]:
    """Kahn's algorithm — returns node IDs in topological order (maps folded, R-7)."""
    graph = fold_maps_onto_bodies(graph)
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    ids = [n["id"] for n in nodes]
    adj: dict[str, list[str]] = {nid: [] for nid in ids}
    indegree: dict[str, int] = {nid: 0 for nid in ids}

    for e in edges:
        src, tgt = e.get("source"), e.get("target")
        if src in adj and tgt in indegree:
            adj[src].append(tgt)
            indegree[tgt] += 1

    queue = deque(n for n, d in indegree.items() if d == 0)
    order: list[str] = []
    while queue:
        n = queue.popleft()
        order.append(n)
        for nxt in adj[n]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    # Include any nodes not in edges (disconnected)
    for nid in ids:
        if nid not in order:
            order.append(nid)

    return order


def is_pending_node(node: Any) -> bool:
    """A D-6 pending node (``kind`` or ``status`` or ``type`` = ``pending``)."""
    return isinstance(node, dict) and PENDING in (node.get("kind"), node.get("status"),
                                                  node.get("type"))


def pending_nodes(graph: Any) -> dict[str, dict]:
    """``{node id: node}`` of the graph's pending nodes, in graph order."""
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    return {str(n["id"]): n for n in nodes or [] if is_pending_node(n) and n.get("id")}


def single_upstream_frame(node_id: str, graph: dict, produced: dict[str, Any]) -> Any:
    """The one frame the single upstream node of ``node_id`` produced, else ``None``."""
    ups = [e.get("source") for e in graph.get("edges") or [] if e.get("target") == node_id]
    outputs = produced.get(ups[0]) if len(ups) == 1 else None
    frames = list(outputs.values()) if isinstance(outputs, dict) else []
    return frames[0] if len(frames) == 1 else None


def server_subgraph(graph: dict) -> dict:
    """``graph`` without its pending nodes, each one bridged: its upstream nodes are wired
    straight to its downstream nodes (the pass-through above). A pending node has no op and
    no spec, so the executable definition the readiness checklist, the real-trial gate, the
    activation gate and the composer's runnability gate build is the SERVER part of the
    flow; the pending part is held by ``_teams_contract.open_rule_questions``."""
    pending = pending_nodes(graph)
    if not pending:
        return graph
    edges = [e for e in graph.get("edges") or [] if isinstance(e, dict)]
    for pid in pending:
        ins = [e["source"] for e in edges if e.get("target") == pid]
        outs = [e["target"] for e in edges if e.get("source") == pid]
        edges = [e for e in edges if pid not in (e.get("source"), e.get("target"))] + [
            {"id": f"e_{i}_{o}", "source": i, "target": o} for i in ins for o in outs]
    nodes = [n for n in graph.get("nodes") or []
             if not (isinstance(n, dict) and n.get("id") in pending)]
    return {**graph, "nodes": nodes, "edges": edges}


class PendingWalk:
    """Pending-node handling of one trial run (see the module docstring)."""

    def __init__(self, graph: dict) -> None:
        self.graph = graph
        self.pending = pending_nodes(graph)
        self.tainted: set[str] = set()   # output names fed, transitively, by a pending node

    def skip(self, node_id: str, produced: dict[str, Any], blocked: set[str]) -> dict | None:
        """The pending row for ``node_id`` (and its output passed through), else ``None``."""
        node = self.pending.get(node_id)
        if node is None:
            return None
        out = f"{node_id}_out"
        frame = single_upstream_frame(node_id, self.graph, produced)
        if frame is not None:
            produced[out] = frame
        else:
            blocked.add(out)
        self.tainted.add(out)
        reason = str(node.get("reason") or "")
        label = str((node.get("data") or {}).get("label") or node_id)
        return {"skill_id": node_id, "skill_name": label, "status": _SKIPPED, "mode": _SKIPPED,
                "pending": True, "reason": reason, "duration_ms": 1,
                "output_summary": "Bước đang chờ anh/chị trả lời câu hỏi nên chưa chạy"
                                  + (f" ({reason})." if reason else ".")}

    def flag(self, results: list[dict], skill_map: dict[str, dict]) -> None:
        """Mark every row (topological order) that reads a pending-fed output."""
        for row in results:
            spec = (skill_map.get(row.get("skill_id")) or {}).get("skill_spec")
            names = {str(i.get("name")) for i in (spec or {}).get("inputs") or []
                     if isinstance(i, dict)}
            if names & self.tainted:
                row["upstream_pending"] = True
                self.tainted.update(_declared_outputs(spec))


__all__ = ["PendingWalk", "_topological_order", "is_pending_node", "pending_nodes",
           "server_subgraph", "single_upstream_frame"]
