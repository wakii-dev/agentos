"""Preserve AgentOS-owned schema contracts on the canonical MCP catalog refresh."""
from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.tools.mcp_contract_keys")
CONTRACT_KEYS_DROPPED = Counter(
    "agentos_mcp_contract_keys_dropped_total",
    "AgentOS contract keys dropped when an upstream tool property disappears",
    ["server"],
)


def merge_contract_keys(old_schema: dict[str, Any], new_schema: dict[str, Any]
                        ) -> tuple[dict[str, Any], list[str]]:
    """Copy the new schema, overlay AgentOS keys, and report removed property keys.

    AgentOS owns vendor keys; upstream owns every other field, including an explicit
    ``format``. A missing format is restored only for a property with vendor keys.
    Removed properties are never resurrected. Paths in ``dropped`` identify keys,
    not values (contract values may contain sensitive binding configuration).
    """
    merged = deepcopy(new_schema)
    for key, value in old_schema.items():
        if key.startswith("x-agentos-"):
            merged[key] = deepcopy(value)
    dropped = []
    old_props = old_schema.get("properties", {})
    new_props = merged.get("properties", {})
    if not isinstance(old_props, dict):
        return merged, dropped
    for name, prop in old_props.items():
        if not isinstance(prop, dict):
            continue
        keys = [key for key in prop if key.startswith("x-agentos-")]
        if not keys:
            continue
        target = new_props.get(name) if isinstance(new_props, dict) else None
        if not isinstance(target, dict):
            dropped.extend(f"properties.{name}.{key}" for key in keys)
            continue
        for key in keys:
            target[key] = deepcopy(prop[key])
        if "format" in prop and "format" not in target:
            target["format"] = deepcopy(prop["format"])
    return merged, dropped


#: Value constraints AgentOS declares for an argument (R-5): a refresh never loosens them.
_LOWER = ("minimum", "exclusiveMinimum", "minLength", "minItems")
_UPPER = ("maximum", "exclusiveMaximum", "maxLength", "maxItems")
_OURS = ("pattern", "enum", "const", "format")


def merge_declared_constraints(declared: dict[str, Any], merged: dict[str, Any],
                               path: str = "") -> list[str]:
    """Carry the value constraints AgentOS DECLARED (a seeded row: pack contract or
    operator) onto a refreshed upstream schema, in place — never looser: a bound both
    declare keeps the stricter one; ``pattern``/``enum``/``const`` keep ours, a missing
    ``format`` is restored (an explicit upstream one stays, as in :func:`merge_contract_keys`);
    ``additionalProperties: false`` stays false. A property whose upstream ``type`` now
    differs, or that upstream removed, cannot carry them: its keys are returned as
    dropped (paths, never values). Generic over servers — no server is named here."""
    dropped: list[str] = []
    if declared.get("additionalProperties") is False:
        merged["additionalProperties"] = False
    old_props, new_props = declared.get("properties"), merged.get("properties")
    if not isinstance(old_props, dict):
        return dropped
    for name, old in old_props.items():
        if not isinstance(old, dict):
            continue
        keys = [k for k in _LOWER + _UPPER + _OURS if k in old]
        new = new_props.get(name) if isinstance(new_props, dict) else None
        where = f"{path}properties.{name}"
        if not isinstance(new, dict) or ("type" in new and "type" in old
                                         and new["type"] != old["type"]):
            dropped.extend(f"{where}.{key}" for key in keys)
            continue
        for key in keys:
            if key == "format" and "format" in new:
                continue  # upstream owns an explicit format (merge_contract_keys)
            value = old[key]
            if key in _LOWER and isinstance(new.get(key), (int, float)):
                value = max(value, new[key])
            elif key in _UPPER and isinstance(new.get(key), (int, float)):
                value = min(value, new[key])
            new[key] = deepcopy(value)
        dropped += merge_declared_constraints(old, new, f"{where}.")
    return dropped


def refreshed_contract_schema(old_row: dict[str, Any], row: dict[str, Any]
                              ) -> dict[str, Any]:
    """Merge a catalog row's input schema and meter each contract key that is lost.
    ``old_row`` is the stored row (``input_schema``, ``source``): a SEEDED row's schema is
    AgentOS-declared, so its value constraints survive the refresh too (T-2c)."""
    old_schema = old_row.get("input_schema") or {}
    merged, dropped = merge_contract_keys(old_schema, row["input_schema"])
    if old_row.get("source") == "seed":
        dropped += merge_declared_constraints(old_schema, merged)
    if dropped:
        logger.warning("mcp contract keys dropped server=%s tool=%s keys=%s",
                       row["server_key"], row["tool_name"], dropped)
        CONTRACT_KEYS_DROPPED.labels(server=row["server_key"]).inc(len(dropped))
    return merged
