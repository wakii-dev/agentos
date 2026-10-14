"""Aggregation-shape normalization — the SINGLE source of truth for the group/aggregate
agg shapes the intake pipeline must reconcile (RC-3).

THE BOUNDARY this owns: a ``group`` transform's aggregation can arrive in THREE shapes —
the op-shaped ``aggregations: [{field|column, func, as?}]`` list, the canonical FE/intake
``agg: {col: func}`` MAP, and the LIVE extractor's ``agg: [{column, func}]`` ARRAY. Before
this module the array fell through to ``[]`` in the build (falsely "needs agg") and to
``{}`` in the FE picker. Both the EXTRACTION boundary (canonicalize the array → the map the
FE reads) and the BUILD boundary (normalize any shape → the op's ``aggregations`` list) live
here so the producer + both consumers agree on one vocabulary.

Pure + deterministic, no I/O, no LLM. Safe to import from the extractor lane, the builder
lane, and tests alike (no cycle — depends on nothing in those lanes).
"""
from __future__ import annotations

from typing import Any


def aggregations_from_list(items: list[Any]) -> list[dict[str, Any]]:
    """Normalize a list of ``{field|column, func, as?}`` agg entries → the op's
    ``[{field, func, as}]`` shape. ``column`` aliases ``field`` (the extractor's spelling);
    an entry missing field/func is skipped (the op then fails-closed on its own, never a
    fake agg). Shared by the ``aggregations``-list and ``agg``-list shapes."""
    out: list[dict[str, Any]] = []
    for a in items:
        if not isinstance(a, dict):
            continue
        field = a.get("field") or a.get("column")
        func = a.get("func")
        if not field or not func:
            continue
        out.append({"field": field, "func": func, "as": a.get("as") or f"{func}_{field}"})
    return out


def normalize_aggregations(params: dict[str, Any]) -> list[dict[str, Any]]:
    """Intake ``group`` agg params → the aggregate op's ``aggregations`` list. Accepts ALL
    THREE shapes that reach the build (RC-3 — the producer/consumer agg-shape mismatch):

      * ``aggregations: [{field|column, func, as?}]`` — the op-shaped / advanced-authoring list;
      * ``agg: {col: func}`` — the FE GroupPicker / canonical intake MAP;
      * ``agg: [{column|field, func, as?}]`` — the LIVE extractor's array shape (the one that
        used to fall through to ``[]`` and falsely report "needs agg" at readiness).

    All normalize to the op's required ``{field, func, as}`` shape (sorted by field for the
    map). ``column`` is accepted as a ``field`` alias (the extractor's spelling)."""
    explicit = params.get("aggregations")
    if isinstance(explicit, list):
        return aggregations_from_list(explicit)
    agg = params.get("agg")
    if isinstance(agg, dict):
        return [
            {"field": field, "func": func, "as": f"{func}_{field}"}
            for field, func in sorted(agg.items())
        ]
    if isinstance(agg, list):
        return aggregations_from_list(agg)
    return []


def canonicalize_transform_agg(tr: Any) -> Any:
    """Coerce ONE transform's agg ARRAY (``[{column|field, func}]``) → the canonical
    ``{col: func}`` map (RC-3) at the EXTRACTION boundary, so the persisted intake carries
    ONE agg shape the FE GroupPicker + readiness + build all read. ``column`` aliases
    ``field`` (the extractor's spelling); first-writer-wins on a duplicate column. A non-dict
    transform, a non-list agg (already the map), or an array with no usable entry is returned
    UNCHANGED (so a genuinely-empty agg still surfaces "needs agg" at readiness rather than
    being silently hidden). Pure; never mutates the input."""
    if not isinstance(tr, dict) or not isinstance(tr.get("params"), dict):
        return tr
    params = tr["params"]
    agg = params.get("agg")
    if not isinstance(agg, list):
        return tr
    agg_map: dict[str, str] = {}
    for a in agg:
        if not isinstance(a, dict):
            continue
        col = a.get("column") or a.get("field")
        func = a.get("func")
        if isinstance(col, str) and col and isinstance(func, str) and func:
            agg_map.setdefault(col, func)
    if not agg_map:
        return tr  # nothing usable — leave the array so readiness honestly flags it
    return {**tr, "params": {**params, "agg": agg_map}}


__all__ = ["aggregations_from_list", "normalize_aggregations", "canonicalize_transform_agg"]
