"""D2.0 — Graph↔Runtime DSL bridge + per-node config validation."""
from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from services.runtime.skill_types import get_config_schema

# ── Exceptions ───────────────────────────────────────────────────────────────


class BridgeError(Exception):
    pass


# ── Per-node config validation ───────────────────────────────────────────────

_SKILL_TYPE_VALIDATORS: dict[str, Draft202012Validator] = {}


def _get_validator(skill_type_id: str) -> Draft202012Validator:
    if skill_type_id not in _SKILL_TYPE_VALIDATORS:
        schema = get_config_schema(skill_type_id)  # raises KeyError if unknown
        _SKILL_TYPE_VALIDATORS[skill_type_id] = Draft202012Validator(schema)
    return _SKILL_TYPE_VALIDATORS[skill_type_id]


def validate_node_config(node: dict) -> list[dict]:
    """Validate node.data against skill_type config_schema."""
    node_id = node.get("id", "?")
    type_id = node.get("type") or (node.get("data") or {}).get("stepType")
    if not type_id:
        return [{"path": f"$.nodes[{node_id}]", "message": "missing type/stepType", "kind": "config_schema"}]
    try:
        validator = _get_validator(type_id)
    except KeyError:
        return [{"path": f"$.nodes[{node_id}].type", "message": f"unknown skill type: {type_id}", "kind": "config_schema"}]

    data = node.get("data") or {}
    config_candidate = {k: v for k, v in data.items() if k not in ("label", "stepType") and not k.startswith("_")}

    errors = []
    for err in validator.iter_errors(config_candidate):
        jp = err.json_path.lstrip("$.")
        errors.append({
            "path": f"$.nodes[{node_id}].data.{jp}" if jp else f"$.nodes[{node_id}].data",
            "message": err.message,
            "kind": "config_schema",
        })
    return errors


def validate_graph_with_configs(graph_dsl: dict) -> list[dict]:
    """Run per-node config validation across all nodes."""
    out = []
    for node in graph_dsl.get("nodes", []):
        out.extend(validate_node_config(node))
    return out


# ── Runtime → Graph ──────────────────────────────────────────────────────────

_META_KEYS = ("label", "stepType")
_ROUND_TRIP_KEYS = ("_activity", "_capability", "_inputs", "_config_source", "_ai_generated")


def runtime_to_graph(runtime_dsl: dict, *, layout: str = "topological") -> dict:
    """Convert runtime steps[] → graph nodes[]+edges[] with topological layout."""
    steps = runtime_dsl.get("steps", [])
    if not steps:
        return {"nodes": [], "edges": []}

    # Build adjacency for topological depth
    id_to_step = {s["id"]: s for s in steps}
    depths: dict[str, int] = {}

    def _depth(sid: str) -> int:
        if sid in depths:
            return depths[sid]
        deps = id_to_step.get(sid, {}).get("depends_on") or []
        d = 0 if not deps else max(_depth(d_id) for d_id in deps) + 1
        depths[sid] = d
        return d

    for s in steps:
        _depth(s["id"])

    # Group by depth for y-positioning
    depth_groups: dict[int, list[str]] = {}
    for sid, d in depths.items():
        depth_groups.setdefault(d, []).append(sid)

    positions: dict[str, dict[str, int]] = {}
    for d, sids in depth_groups.items():
        for i, sid in enumerate(sids):
            positions[sid] = {"x": d * 200, "y": i * 120}

    nodes = []
    edges = []
    for s in steps:
        data: dict[str, Any] = {"label": s.get("title") or s["id"], "stepType": s["type"]}
        # Spread config into data for FE form binding
        if s.get("config"):
            data.update(s["config"])
        data["_config_source"] = "runtime"
        # Preserve round-trip fields
        if s.get("activity"):
            data["_activity"] = s["activity"]
        if s.get("capability"):
            data["_capability"] = s["capability"]
        if s.get("inputs"):
            data["_inputs"] = s["inputs"]

        nodes.append({
            "id": s["id"],
            "type": s["type"],
            "position": positions.get(s["id"], {"x": 0, "y": 0}),
            "data": data,
        })
        for dep_id in s.get("depends_on") or []:
            edges.append({"source": dep_id, "target": s["id"]})

    return {"nodes": nodes, "edges": edges}


# ── Graph → Runtime ──────────────────────────────────────────────────────────


def graph_to_runtime(graph_dsl: dict) -> dict:
    """Convert graph nodes[]+edges[] → runtime steps[]."""
    nodes = graph_dsl.get("nodes", [])
    edges = graph_dsl.get("edges", [])

    # Build depends_on map: target → [sources]
    deps_map: dict[str, list[str]] = {}
    for e in edges:
        deps_map.setdefault(e["target"], []).append(e["source"])

    steps = []
    for n in nodes:
        data = n.get("data") or {}
        type_id = n.get("type") or data.get("stepType")
        config = {k: v for k, v in data.items() if k not in _META_KEYS and not k.startswith("_")}

        step: dict[str, Any] = {
            "id": n["id"],
            "type": type_id,
            "title": data.get("label") or n["id"],
            "config": config,
        }
        if deps_map.get(n["id"]):
            step["depends_on"] = deps_map[n["id"]]
        # Restore round-trip fields
        if data.get("_activity"):
            step["activity"] = data["_activity"]
        if data.get("_capability"):
            step["capability"] = data["_capability"]
        if data.get("_inputs"):
            step["inputs"] = data["_inputs"]

        steps.append(step)

    return {"steps": steps}
