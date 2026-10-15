"""Structural diff between two skill_specs (spec: llm-skill-edit-spec-reproposal R-02).

Keyed by STABLE paths (identity, not list index) so a re-proposed spec diffs cleanly
even when the model reorders things:
  - scalars:    mission, name, skill_type, version, ...
  - inputs:     inputs[<name>]
  - outputs:    outputs[<name>]
  - operations: operations[<id>]
  - acceptance: acceptance_criteria[<id>]

Returns {added:[path], removed:[path], changed:[{path, old, new}]}. Pure + deterministic.
"""
from __future__ import annotations

from typing import Any

# Top-level list fields keyed by a stable identity field within each item.
_KEYED_LISTS = {
    "inputs": "name",
    "outputs": "name",
    "operations": "id",
    "acceptance_criteria": "id",
}
# Scalar / object fields compared whole.
_SCALAR_FIELDS = ("name", "skill_type", "mission", "version", "code_gen", "iteration")


def _index_by(items: Any, key: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(items, list):
        for i, item in enumerate(items):
            k = item.get(key) if isinstance(item, dict) else None
            out[str(k) if k is not None else f"#{i}"] = item
    return out


def spec_diff(old: dict | None, new: dict | None) -> dict[str, Any]:
    """Compute a path-keyed structural diff old → new."""
    old = old or {}
    new = new or {}
    added: list[str] = []
    removed: list[str] = []
    changed: list[dict[str, Any]] = []

    # Scalar / whole-object fields
    for field in _SCALAR_FIELDS:
        o, n = old.get(field), new.get(field)
        if o == n:
            continue
        if field not in old and field in new:
            added.append(field)
        elif field in old and field not in new:
            removed.append(field)
        else:
            changed.append({"path": field, "old": o, "new": n})

    # Keyed lists — compare by identity, not index
    for field, key in _KEYED_LISTS.items():
        o_idx = _index_by(old.get(field), key)
        n_idx = _index_by(new.get(field), key)
        for ident in n_idx.keys() - o_idx.keys():
            added.append(f"{field}[{ident}]")
        for ident in o_idx.keys() - n_idx.keys():
            removed.append(f"{field}[{ident}]")
        for ident in o_idx.keys() & n_idx.keys():
            if o_idx[ident] != n_idx[ident]:
                changed.append({"path": f"{field}[{ident}]", "old": o_idx[ident], "new": n_idx[ident]})

    return {
        "added": sorted(added),
        "removed": sorted(removed),
        "changed": sorted(changed, key=lambda c: c["path"]),
    }


def is_empty(diff: dict[str, Any]) -> bool:
    return not (diff.get("added") or diff.get("removed") or diff.get("changed"))


__all__ = ["spec_diff", "is_empty"]
