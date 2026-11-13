"""Deterministic graph manipulation engine for directive operations (G5).

Pure functions — no I/O, no LLM calls. Operates on the graph shape produced
by orchestration_designer: {nodes: [...], edges: [...], parallel_groups: [...]}.
"""
from __future__ import annotations

import copy
import logging
from collections import deque
from typing import Any

logger = logging.getLogger(__name__)


def _node_ids(graph: dict) -> set[str]:
    return {n["id"] for n in graph.get("nodes", [])}


def _has_cycle(nodes: list[dict], edges: list[dict]) -> bool:
    """Return True if the graph has a cycle (Kahn's algorithm)."""
    ids = [n["id"] for n in nodes]
    adj: dict[str, list[str]] = {nid: [] for nid in ids}
    indegree: dict[str, int] = {nid: 0 for nid in ids}
    for e in edges:
        src, tgt = e["source"], e["target"]
        if src in adj and tgt in indegree:
            adj[src].append(tgt)
            indegree[tgt] += 1
    queue = deque(n for n, d in indegree.items() if d == 0)
    count = 0
    while queue:
        n = queue.popleft()
        count += 1
        for nxt in adj[n]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    return count != len(ids)


def validate_graph(graph: dict) -> list[str]:
    """Validate graph integrity. Returns list of error strings (empty = valid)."""
    errors: list[str] = []
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    ids = _node_ids(graph)

    for e in edges:
        # Defensive: edges may come from LLM tool output and could be malformed.
        # Use .get() to avoid KeyError crashing validation entirely.
        src = e.get("source")
        tgt = e.get("target")
        if not src:
            errors.append("Edge missing 'source' field")
        elif src not in ids:
            errors.append(f"Edge references missing source node: {src}")
        if not tgt:
            errors.append("Edge missing 'target' field")
        elif tgt not in ids:
            errors.append(f"Edge references missing target node: {tgt}")

    # Orphan-node detection (R-03): a node with 0 incoming AND 0 outgoing edges
    # cannot hand off work and cannot receive it — it is dead weight the runtime
    # would silently no-op. validate_graph previously checked only edge endpoints +
    # cycles, so an add_skill without an insert_after (RC-2) minted a 0-in/0-out node
    # that passed validation and then never ran. Flag it here so approve/activate
    # reject it loudly. A LEGITIMATE single-node graph (one source-and-sink skill) is
    # not an orphan — skip the check when there is exactly one node. Only checked when
    # there are no endpoint errors so a dangling edge isn't double-counted as both a
    # missing-endpoint AND an orphan.
    if not errors and len(nodes) > 1:
        incident: set[str] = set()
        for e in edges:
            src, tgt = e.get("source"), e.get("target")
            if src:
                incident.add(src)
            if tgt:
                incident.add(tgt)
        for n in nodes:
            nid = n.get("id")
            if nid and nid not in incident:
                errors.append(f"Node {nid} is orphaned")

    if not errors and _has_cycle(nodes, edges):
        errors.append("Graph contains a cycle")

    return errors


def _apply_reorder(graph: dict, op: dict) -> list[dict]:
    """Reorder skill: remove from current position, insert after new_position_after."""
    skill_id = op["skill_id"]
    after_id = op.get("new_position_after")
    changes: list[dict] = []
    edges = graph["edges"]

    # Find incoming/outgoing edges for skill_id
    incoming = [e for e in edges if e["target"] == skill_id]
    outgoing = [e for e in edges if e["source"] == skill_id]

    # Remove all edges involving skill_id
    for e in incoming + outgoing:
        changes.append({"type": "edge_remove", "before": e, "after": None})
    graph["edges"] = [e for e in edges if e["source"] != skill_id and e["target"] != skill_id]

    # Bridge the gap left behind (connect predecessors to successors)
    for inc in incoming:
        for out in outgoing:
            bridge = {"id": f"e_{inc['source']}_{out['target']}", "source": inc["source"], "target": out["target"]}
            graph["edges"].append(bridge)
            changes.append({"type": "edge_add", "before": None, "after": bridge})

    # Insert after after_id: find outgoing edges of after_id, splice skill in
    if after_id:
        after_outgoing = [e for e in graph["edges"] if e["source"] == after_id]
        # Remove those edges
        for e in after_outgoing:
            changes.append({"type": "edge_remove", "before": e, "after": None})
        graph["edges"] = [e for e in graph["edges"] if not (e["source"] == after_id and e in after_outgoing)]

        # Add edge from after_id -> skill_id
        new_in = {"id": f"e_{after_id}_{skill_id}", "source": after_id, "target": skill_id}
        graph["edges"].append(new_in)
        changes.append({"type": "edge_add", "before": None, "after": new_in})

        # Add edges from skill_id -> each original target of after_id
        for e in after_outgoing:
            new_out = {"id": f"e_{skill_id}_{e['target']}", "source": skill_id, "target": e["target"]}
            graph["edges"].append(new_out)
            changes.append({"type": "edge_add", "before": None, "after": new_out})

    return changes


def _coerce_position(raw: Any) -> dict | None:
    """Coerce an untrusted position payload to ``{x: float, y: float}`` or None.

    Positions can originate from the interactive editor (drag) or LLM tool output,
    so a non-dict / non-numeric / missing axis is rejected (→ None) rather than
    stored as a malformed value. Bools are excluded (``isinstance(True, int)`` is
    True in Python, but a boolean coordinate is meaningless).
    """
    if not isinstance(raw, dict):
        return None
    x = raw.get("x")
    y = raw.get("y")
    if isinstance(x, bool) or isinstance(y, bool):
        return None
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    return {"x": float(x), "y": float(y)}


def _apply_add_skill(graph: dict, op: dict) -> list[dict]:
    """Add a new skill node and wire it after insert_after.

    Honours an optional ``skill.position`` (the interactive editor passes the
    screen-to-flow drop coordinate); otherwise the legacy default {100,100}.
    """
    skill_def = op["skill"]
    skill_name = skill_def.get("name") or skill_def.get("id", "unnamed_skill")
    skill_id = skill_def.get("id") or skill_name.lower().replace(" ", "_")
    insert_after = op.get("insert_after")
    changes: list[dict] = []

    # RC-2 fix (R-02/R-03): the directive parser (or an LLM proposal) can omit
    # ``insert_after`` — historically that left the new node with 0 incoming AND
    # 0 outgoing edges (an ORPHAN the user "chẳng hiểu làm gì tiếp được"). Default
    # it to the CURRENT last graph node (captured BEFORE we append the new one) so a
    # new skill is NEVER edge-less: it is appended to the tail of the flow, wired in
    # after the existing terminal node. A genuinely empty graph (no prior nodes) is
    # the only case left without a wiring — then the new node legitimately stands
    # alone (single-node graph, which validate_graph does not flag as an orphan).
    if not insert_after:
        existing_nodes = graph.get("nodes") or []
        if existing_nodes:
            last = existing_nodes[-1]
            last_id = last.get("id") if isinstance(last, dict) else None
            # Never self-wire (a re-add of an id that's somehow already last) and
            # never wire to a node that won't exist; last_id is a real existing node.
            if last_id and last_id != skill_id:
                insert_after = last_id

    skill_type = skill_def.get("skill_type", "transform")
    node_data: dict[str, Any] = {
        "label": skill_name,
        "stepType": skill_type,
        "title": skill_name,
        "config": skill_def.get("config", {}),
    }
    # A node added in the interactive editor has a proposal card but no executable
    # skill_spec yet — flag it so activate surfaces it (build_workflow_definition
    # would otherwise compile it as a silent noop). Caller (editor) sets this.
    if skill_def.get("needs_spec"):
        node_data["needs_spec"] = True

    new_node = {
        "id": skill_id,
        "type": skill_type,
        "position": _coerce_position(skill_def.get("position")) or {"x": 100, "y": 100},
        "data": node_data,
    }
    graph["nodes"].append(new_node)
    changes.append({"type": "node_add", "before": None, "after": new_node})

    if insert_after:
        # Find outgoing edges of insert_after, splice new node in
        after_outgoing = [e for e in graph["edges"] if e["source"] == insert_after]
        for e in after_outgoing:
            changes.append({"type": "edge_remove", "before": e, "after": None})
        graph["edges"] = [e for e in graph["edges"] if e not in after_outgoing]

        # insert_after -> new_node
        edge_in = {"id": f"e_{insert_after}_{skill_id}", "source": insert_after, "target": skill_id}
        graph["edges"].append(edge_in)
        changes.append({"type": "edge_add", "before": None, "after": edge_in})

        # new_node -> each original target
        for e in after_outgoing:
            edge_out = {"id": f"e_{skill_id}_{e['target']}", "source": skill_id, "target": e["target"]}
            graph["edges"].append(edge_out)
            changes.append({"type": "edge_add", "before": None, "after": edge_out})

    return changes


def _apply_remove_skill(graph: dict, op: dict) -> list[dict]:
    """Remove skill. If reconnect=True, bridge incoming->outgoing edges."""
    skill_id = op["skill_id"]
    reconnect = op.get("reconnect", True)
    changes: list[dict] = []

    # Remove node
    node = next((n for n in graph["nodes"] if n["id"] == skill_id), None)
    if node:
        graph["nodes"] = [n for n in graph["nodes"] if n["id"] != skill_id]
        changes.append({"type": "node_remove", "before": node, "after": None})

    incoming = [e for e in graph["edges"] if e["target"] == skill_id]
    outgoing = [e for e in graph["edges"] if e["source"] == skill_id]

    for e in incoming + outgoing:
        changes.append({"type": "edge_remove", "before": e, "after": None})
    graph["edges"] = [e for e in graph["edges"] if e["source"] != skill_id and e["target"] != skill_id]

    if reconnect:
        for inc in incoming:
            for out in outgoing:
                bridge = {"id": f"e_{inc['source']}_{out['target']}", "source": inc["source"], "target": out["target"]}
                graph["edges"].append(bridge)
                changes.append({"type": "edge_add", "before": None, "after": bridge})

    return changes


def _apply_update_config(graph: dict, op: dict) -> list[dict]:
    """Update a skill node's config. Accepts two operation shapes:

    * **path-set** — ``{skill_id, path: "a.b.c", value: <any>}`` sets a single
      dot-path key.
    * **bulk-merge** — ``{skill_id, value: {<config dict>}}`` (no ``path``) merges
      the dict into the node config. This is what the LLM directive parser emits
      for "make this skill do X" instructions; previously the missing ``path``
      raised KeyError and the operation was silently skipped (a no-op), so config
      directives appeared to do nothing.
    """
    skill_id = op["skill_id"]
    path = op.get("path")
    value = op.get("value")
    changes: list[dict] = []

    node = next((n for n in graph["nodes"] if n["id"] == skill_id), None)
    if not node:
        return changes

    before_config = copy.deepcopy(node.get("data", {}).get("config", {}))
    config = node.setdefault("data", {}).setdefault("config", {})

    if path:
        # Simple dot-path set
        parts = path.split(".")
        target = config
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value
    elif isinstance(value, dict):
        # Bulk merge the supplied config keys onto the existing config.
        config.update(value)
    else:
        # Neither a path nor a config dict — nothing actionable.
        return changes

    after_config = copy.deepcopy(node["data"]["config"])
    if after_config == before_config:
        return changes
    changes.append({"type": "config_update", "before": {"skill_id": skill_id, "config": before_config}, "after": {"skill_id": skill_id, "config": after_config}})
    return changes


def _apply_add_branch(graph: dict, op: dict) -> list[dict]:
    """Add a conditional branch from a skill."""
    from_id = op.get("from_skill_id", "")
    true_target = op.get("true_target", "")
    false_target = op.get("false_target", "")
    condition = op.get("condition", "")
    changes: list[dict] = []

    if not from_id:
        return changes

    ids = _node_ids(graph)

    # Create target nodes if they don't exist
    for target_id in [true_target, false_target]:
        if target_id and target_id not in ids:
            new_node = {
                "id": target_id,
                "type": "transform",
                "position": {"x": 100, "y": 100},
                "data": {"label": target_id, "stepType": "transform", "title": target_id, "config": {}},
            }
            graph["nodes"].append(new_node)
            changes.append({"type": "node_add", "before": None, "after": new_node})
            ids.add(target_id)

    # Add branch edges
    if true_target:
        edge_t = {"id": f"e_{from_id}_{true_target}", "source": from_id, "target": true_target, "condition": condition}
        graph["edges"].append(edge_t)
        changes.append({"type": "edge_add", "before": None, "after": edge_t})
    if false_target:
        edge_f = {"id": f"e_{from_id}_{false_target}", "source": from_id, "target": false_target, "condition": f"NOT({condition})"}
        graph["edges"].append(edge_f)
        changes.append({"type": "edge_add", "before": None, "after": edge_f})

    return changes


def _apply_update_schedule(graph: dict, op: dict) -> list[dict]:
    """Update schedule metadata on the graph."""
    before = graph.get("schedule")
    graph["schedule"] = op["cron"]
    return [{"type": "schedule_update", "before": before, "after": op["cron"]}]


def _apply_set_position(graph: dict, op: dict) -> list[dict]:
    """Set a node's canvas position. Touches NO edges → validate_graph always passes.

    Used by the interactive editor's drag-to-reposition (persisted on drag stop).
    No-op (empty changes) when the skill_id is unknown or the position payload is
    malformed, so a stale drag against a just-removed node never raises.
    """
    skill_id = op.get("skill_id")
    pos = _coerce_position({"x": op.get("x"), "y": op.get("y")})
    if not skill_id or pos is None:
        return []
    node = next((n for n in graph["nodes"] if n.get("id") == skill_id), None)
    if not node:
        return []
    before = node.get("position")
    if before == pos:
        return []
    node["position"] = pos
    return [{"type": "position_update", "before": {"skill_id": skill_id, "position": before},
             "after": {"skill_id": skill_id, "position": pos}}]


def _apply_add_edge(graph: dict, op: dict) -> list[dict]:
    """Append a plain edge source->target.

    Only when BOTH endpoints exist as nodes and the edge is not a duplicate (by
    id or by the same source/target pair). A self-loop (source == target) is
    rejected (it would be an immediate cycle). The id convention matches the rest
    of the engine: ``e_<source>_<target>``.
    """
    source = op.get("source")
    target = op.get("target")
    if not source or not target or source == target:
        return []
    ids = _node_ids(graph)
    if source not in ids or target not in ids:
        return []
    edge_id = f"e_{source}_{target}"
    for e in graph["edges"]:
        if e.get("id") == edge_id or (e.get("source") == source and e.get("target") == target):
            return []  # duplicate
    new_edge = {"id": edge_id, "source": source, "target": target}
    graph["edges"].append(new_edge)
    return [{"type": "edge_add", "before": None, "after": new_edge}]


def _apply_remove_edge(graph: dict, op: dict) -> list[dict]:
    """Remove an edge by id, or by (source, target) pair when no id is given."""
    edge_id = op.get("id")
    source = op.get("source")
    target = op.get("target")
    changes: list[dict] = []
    kept: list[dict] = []
    for e in graph["edges"]:
        matches = (
            (edge_id is not None and e.get("id") == edge_id)
            or (edge_id is None and source is not None and target is not None
                and e.get("source") == source and e.get("target") == target)
        )
        if matches:
            changes.append({"type": "edge_remove", "before": e, "after": None})
        else:
            kept.append(e)
    graph["edges"] = kept
    return changes


_APPLIERS: dict[str, Any] = {
    "reorder": _apply_reorder,
    "add_skill": _apply_add_skill,
    "remove_skill": _apply_remove_skill,
    "update_config": _apply_update_config,
    "add_branch": _apply_add_branch,
    "update_schedule": _apply_update_schedule,
    "set_position": _apply_set_position,
    "add_edge": _apply_add_edge,
    "remove_edge": _apply_remove_edge,
}


def _prune_orphan_edges(graph: dict, changes: list[dict]) -> None:
    """Drop edges whose source or target node no longer exists.

    Operations parsed from an LLM directive can reference hallucinated node ids,
    and node removals can race ahead of edge cleanup — either way an edge to a
    missing node is meaningless and makes `validate_graph` fail with
    GRAPH_INVALID, blocking approve. Repairing here guarantees apply_operations
    never emits an orphan-edged graph. Pruned edges are recorded as changes so
    the repair is transparent.
    """
    ids = _node_ids(graph)
    kept: list[dict] = []
    for e in graph.get("edges", []):
        if e.get("source") in ids and e.get("target") in ids:
            kept.append(e)
        else:
            changes.append({"type": "edge_remove", "before": e, "after": None, "reason": "orphan"})
    graph["edges"] = kept


def _prune_orphan_nodes(graph: dict, changes: list[dict]) -> None:
    """Drop nodes with 0 incoming AND 0 outgoing edges (R-02/R-03), parallel to
    ``_prune_orphan_edges``.

    The defence-in-depth twin of the ``_apply_add_skill`` ``insert_after`` default:
    even after that fix, an operation sequence can still strand a node (e.g. a
    ``remove_edge`` that severs the only link to an interior node, or an LLM emitting
    a bare node with no wiring on an empty-then-grown graph). An orphan node makes
    ``validate_graph`` fail (GRAPH_INVALID) and blocks approve; worse, if it slipped
    through it would silently never run. Pruning here guarantees ``apply_operations``
    never emits an orphan-NODE'd graph (just as ``_prune_orphan_edges`` guarantees no
    orphan-EDGE'd graph). Pruned nodes are recorded as ``node_remove`` changes with
    ``reason:"orphan"`` so the repair is transparent.

    Skipped for a single-node graph: one source-and-sink skill is a LEGITIMATE flow
    (it has no edges by nature), not an orphan — mirrors ``validate_graph``'s
    ``len(nodes) > 1`` guard so the two agree. Runs AFTER ``_prune_orphan_edges`` so
    "incident" reflects the already-repaired edge set.

    TOTAL-WIPE guard: when EVERY node is orphaned (e.g. ``remove_edge`` on the only
    edge of a 2-node team — both endpoints become 0-in/0-out), pruning would silently
    DELETE THE WHOLE TEAM and the resulting empty graph passes ``validate_graph``
    (vacuously valid), so the destructive edit would be saved without any error. In
    that case we do NOT prune: the all-orphan graph is returned as-is, ``validate_graph``
    rejects it with named orphans, and every caller (graph-ops route / chat tool /
    approve) fail-closes with the stored graph UNCHANGED — the user keeps the team and
    sees exactly which nodes lost their wiring.
    """
    nodes = graph.get("nodes", []) or []
    if len(nodes) <= 1:
        return
    incident: set[str] = set()
    for e in graph.get("edges", []) or []:
        src, tgt = e.get("source"), e.get("target")
        if src:
            incident.add(src)
        if tgt:
            incident.add(tgt)
    kept = [n for n in nodes if not n.get("id") or n.get("id") in incident]
    if not kept:
        # Every node would be pruned — refuse the wipe; let validate_graph fail-close.
        return
    for n in nodes:
        nid = n.get("id")
        if nid and nid not in incident:
            changes.append({"type": "node_remove", "before": n, "after": None, "reason": "orphan"})
    graph["nodes"] = kept


def apply_operations(graph: dict, operations: list[dict]) -> tuple[dict, list[dict]]:
    """Apply operations to graph (mutates a deep copy). Returns (new_graph, changes)."""
    new_graph = copy.deepcopy(graph)
    all_changes: list[dict] = []
    for op in operations:
        # Operations may originate from untrusted LLM tool output: a hallucinated
        # array entry could be a bare string/number rather than a dict. Skip any
        # non-dict op rather than crashing the whole apply with AttributeError.
        if not isinstance(op, dict):
            logger.warning("Skipping non-dict operation: %r", op)
            continue
        applier = _APPLIERS.get(op.get("type", ""))
        if applier:
            try:
                changes = applier(new_graph, op)
                all_changes.extend(changes)
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning("Skipping malformed operation %s: %s", op.get("type"), exc)
                continue
    # Repair any orphan edges the operations may have introduced so the result
    # always passes graph validation (prevents intermittent GRAPH_INVALID 422).
    _prune_orphan_edges(new_graph, all_changes)
    # Then drop any node left with 0-in/0-out (R-02/R-03) — must run AFTER the edge
    # prune so node connectivity is judged against the repaired edge set.
    _prune_orphan_nodes(new_graph, all_changes)
    return new_graph, all_changes


def decompose_node(graph: dict, old_id: str, new_nodes: list[dict]) -> dict:
    """Replace one node with N new nodes, fanning out the original's edges (Wave 3).

    Every predecessor of ``old_id`` is wired to EACH new node, and every new node is
    wired to EACH successor — so the N per-entity skills sit in the original's place
    with its upstream/downstream preserved. Acyclicity is preserved (the new nodes
    only inherit the original's in/out edges). Returns a deep copy; the caller
    validates with ``validate_graph``.

    Anti-orphan fallback (R-02/R-03, parallel to ``_apply_add_skill``'s
    insert_after-defaults-to-last policy): when ``old_id`` has NO predecessors AND NO
    successors (it was absent — a spec/graph desync — or already isolated) but the
    graph has OTHER surviving nodes, the copies would otherwise be stranded
    0-in/0-out (the very orphan the guard rejects). Instead anchor them after the
    current LAST surviving node so the decompose yields a WIRED graph rather than
    orphans, exactly as a no-anchor add_skill appends to the tail. With no surviving
    node at all (the decomposed node WAS the whole graph) the copies legitimately
    stand alone — validate_graph does not flag a graph that is only the new copies if
    they chain (see below) and never flags a single node.
    """
    g = copy.deepcopy(graph)
    nodes = g.get("nodes", [])
    edges = g.get("edges", [])
    preds = [e["source"] for e in edges if e.get("target") == old_id and e.get("source")]
    succs = [e["target"] for e in edges if e.get("source") == old_id and e.get("target")]
    g["nodes"] = [n for n in nodes if n.get("id") != old_id]
    surviving_ids = [n.get("id") for n in g["nodes"] if n.get("id")]
    g["edges"] = [e for e in edges
                  if e.get("source") != old_id and e.get("target") != old_id]
    existing_ids = {n.get("id") for n in g["nodes"]}
    added_ids: list[str] = []
    for nn in new_nodes:
        nid = nn.get("id")
        if nid and nid not in existing_ids:
            g["nodes"].append(nn)
            existing_ids.add(nid)
            added_ids.append(nid)

    def _add_edge(src: str, tgt: str) -> None:
        if not src or not tgt or src == tgt:
            return
        eid = f"e_{src}_{tgt}"
        if not any(e.get("id") == eid for e in g["edges"]):
            g["edges"].append({"id": eid, "source": src, "target": tgt})

    if preds or succs:
        # PRESENT, wired original: fan its in/out edges across every copy (unchanged).
        for nid in added_ids:
            for p in preds:
                _add_edge(p, nid)
            for s in succs:
                _add_edge(nid, s)
    elif added_ids:
        # Absent / isolated original. Avoid stranding the copies (orphan guard).
        anchor = surviving_ids[-1] if surviving_ids else None
        if anchor:
            # Wire each copy after the current terminal node (fan-out from the tail).
            for nid in added_ids:
                _add_edge(anchor, nid)
        elif len(added_ids) > 1:
            # No surviving node to anchor to (the decomposed node was the whole
            # graph): chain the copies so none is a 0-in/0-out orphan in a >1-node
            # graph. A single copy is a legitimate single-node graph (not flagged).
            for a, b in zip(added_ids, added_ids[1:]):
                _add_edge(a, b)
    return g


def compute_preview(current_graph: dict, operations: list[dict]) -> dict:
    """Compute preview without mutating current_graph.

    Returns {preview_graph, changes, validation_errors}.
    """
    new_graph, changes = apply_operations(current_graph, operations)
    validation_errors = validate_graph(new_graph)
    return {
        "preview_graph": new_graph,
        "changes": changes,
        "validation_errors": validation_errors,
    }
