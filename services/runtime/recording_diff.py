"""Recording step diff — compare two recorded_steps arrays.

Pure Python implementation (no external deps). Matches steps by
action + first selector value to handle seq shifts.
"""
from __future__ import annotations


def _step_key(step: dict) -> str:
    """Identity key: action + first selector value."""
    action = step.get("action", "")
    selectors = step.get("selectors", [])
    first_sel = selectors[0]["value"] if selectors else step.get("url", "")
    return f"{action}::{first_sel}"


def diff_steps(
    old_steps: list[dict], new_steps: list[dict]
) -> dict:
    """Compare two step arrays. Returns {added, removed, changed}."""
    old_map: dict[str, dict] = {}
    for s in old_steps:
        key = _step_key(s)
        old_map.setdefault(key, s)

    new_map: dict[str, dict] = {}
    for s in new_steps:
        key = _step_key(s)
        new_map.setdefault(key, s)

    old_keys = set(old_map.keys())
    new_keys = set(new_map.keys())

    added = [new_map[k] for k in new_keys - old_keys]
    removed = [old_map[k] for k in old_keys - new_keys]

    changed: list[dict] = []
    for k in old_keys & new_keys:
        o, n = old_map[k], new_map[k]
        for field in ("value", "url", "timeout_seconds", "selectors", "dynamic", "sensitive"):
            ov, nv = o.get(field), n.get(field)
            if ov != nv:
                changed.append({"seq": n.get("seq", 0), "field": field, "old": ov, "new": nv})

    return {"added": added, "removed": removed, "changed": changed}
