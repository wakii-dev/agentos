"""DAG edge builders — split out of _runs_helpers.py (TD-0058, P2).

VERBATIM extraction of the handoff / control edge builders for the worker-work
graph. Re-exported from ``_runs_helpers`` so existing imports keep working.
"""
from __future__ import annotations


def _build_handoff_only_edges(task_order, handoff_rows, node_by_worker, existing=None):
    """Build ONLY the handoff + cross-domain edges (no sequential control chain).

    Used by the definition-derived path, whose control edges already come from
    the definition's ``depends_on`` graph — appending the linear next-step chain
    on top would draw spurious edges across parallel branches. ``existing`` is
    the list of already-built control edges; handoff edges are appended in place
    and the same list is returned. Same edge semantics as :func:`_build_edges`.
    """
    edges = existing if existing is not None else []
    task_set = set(task_order)
    for r in handoff_rows:
        rd = dict(r)
        f_ref = rd.get("from_worker_id") or ""
        t_ref = rd.get("to_worker_id") or ""
        if not f_ref or not t_ref:
            continue
        if rd.get("cross_domain"):
            if f_ref in task_set and t_ref in task_set:
                if not any(e["from"] == f_ref and e["to"] == t_ref
                           and e["type"] == "cross_domain_handoff" for e in edges):
                    edges.append({
                        "from": f_ref, "to": t_ref, "type": "cross_domain_handoff",
                        "from_domain": rd.get("from_domain"), "to_domain": rd.get("to_domain"),
                    })
            continue
        from_tasks = node_by_worker.get(f_ref, [])
        to_tasks = node_by_worker.get(t_ref, [])
        if from_tasks and to_tasks:
            ft, tt = from_tasks[-1], to_tasks[0]
            if not any(e["from"] == ft and e["to"] == tt for e in edges):
                edges.append({"from": ft, "to": tt, "type": "handoff"})
    return edges


def _build_edges(task_order, handoff_rows, node_by_worker):
    """Build edges: sequential control flow + handoff + cross-domain edges.

    Three edge ``type`` values:
      * ``control`` — sequential next-step flow;
      * ``handoff`` — single-domain worker→worker handoff (linked via node_by_worker);
      * ``cross_domain_handoff`` — boundary hop. The cross-domain orchestrator
        records ``from_worker_id``/``to_worker_id`` as the *node/step ids* directly
        (not worker ids), so these link straight onto ``task_order``.
    """
    edges = []
    task_set = set(task_order)
    for i in range(1, len(task_order)):
        edges.append({"from": task_order[i - 1], "to": task_order[i], "type": "control"})
    for r in handoff_rows:
        rd = dict(r)
        f_ref = rd.get("from_worker_id") or ""
        t_ref = rd.get("to_worker_id") or ""
        if not f_ref or not t_ref:
            continue
        if rd.get("cross_domain"):
            # from/to are node ids; link directly if both are real steps.
            if f_ref in task_set and t_ref in task_set:
                if not any(e["from"] == f_ref and e["to"] == t_ref
                           and e["type"] == "cross_domain_handoff" for e in edges):
                    edges.append({
                        "from": f_ref, "to": t_ref, "type": "cross_domain_handoff",
                        "from_domain": rd.get("from_domain"), "to_domain": rd.get("to_domain"),
                    })
            continue
        from_tasks = node_by_worker.get(f_ref, [])
        to_tasks = node_by_worker.get(t_ref, [])
        if from_tasks and to_tasks:
            ft, tt = from_tasks[-1], to_tasks[0]
            if not any(e["from"] == ft and e["to"] == tt for e in edges):
                edges.append({"from": ft, "to": tt, "type": "handoff"})
    return edges
