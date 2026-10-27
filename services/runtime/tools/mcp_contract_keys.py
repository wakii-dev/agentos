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


def refreshed_contract_schema(old_schema: dict[str, Any], row: dict[str, Any]
                              ) -> dict[str, Any]:
    """Merge a catalog row's input schema and meter each vendor key that is lost."""
    merged, dropped = merge_contract_keys(old_schema, row["input_schema"])
    if dropped:
        logger.warning("mcp contract keys dropped server=%s tool=%s keys=%s",
                       row["server_key"], row["tool_name"], dropped)
        CONTRACT_KEYS_DROPPED.labels(server=row["server_key"]).inc(len(dropped))
    return merged
