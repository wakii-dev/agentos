"""Trial view of a map (fan-out) step — spec teach-recorded-workflow-e2e R-7 / D-9.

Harness component: **Validation** (the trial is the dry-run gate before activation).

A trial never expands a map: the list it iterates is run DATA (``workflow_param_sets``,
expanded at run start — AD-S1C-1). It runs the map's BODY once, on that step's own
evidence (Mode B: its last fresh passing test replay, ``trial_device_evidence``), and
the consumers read that one frame. :func:`fold_maps_onto_bodies` gives the trial the
graph it must walk: ``X → map`` becomes ``X → body``, ``map → Y`` becomes
``body → Y``, the map↔body edge and the map node disappear. Without it the body has no
upstream edge, so a consumer could be ordered BEFORE the body and silently run on a
sample frame instead of the downloaded one.
"""
from __future__ import annotations

from ..map_step import map_nodes


def fold_maps_onto_bodies(graph: dict | None) -> dict | None:
    """``graph`` with every map node folded onto its body (no map ⇒ ``graph`` as is).
    A malformed map (no body, a body shared by two maps) raises ``MapStepError``."""
    nodes = (graph or {}).get("nodes") or []
    maps = map_nodes(nodes)
    if not maps:
        return graph
    body_of = {mid: data["body"] for mid, data in maps.items()}
    edges: list[dict] = []
    seen: set[tuple] = set()
    for edge in graph.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        src = body_of.get(edge.get("source"), edge.get("source"))
        tgt = body_of.get(edge.get("target"), edge.get("target"))
        if src == tgt or (src, tgt) in seen:
            continue
        seen.add((src, tgt))
        edges.append({**edge, "source": src, "target": tgt})
    kept = [n for n in nodes if not (isinstance(n, dict) and n.get("id") in maps)]
    return {**graph, "nodes": kept, "edges": edges}


__all__ = ["fold_maps_onto_bodies"]
