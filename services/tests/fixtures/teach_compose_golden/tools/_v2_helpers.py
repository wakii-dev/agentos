"""Deterministic table helpers for build_cases_v2 (plain Python, no repo code)."""

from __future__ import annotations

from collections import OrderedDict
# ── tiny deterministic table helpers (rows = list[dict]) ─────────────────────


def as_dicts(columns: list[str], rows: list[list]) -> list[dict]:
    for r in rows:
        assert len(r) == len(columns), (columns, r)
    return [dict(zip(columns, r)) for r in rows]


def norm_key(v: object, strip_zeros: bool = False) -> str:
    s = "".join(str(v).split()).upper()
    if strip_zeros:
        s = s.lstrip("0") or "0"
    return s


def dedupe_first(rows: list[dict], key) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        k = key(r)
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def aggregate(rows: list[dict], key, sums: list[str]) -> "OrderedDict":
    agg: OrderedDict = OrderedDict()
    for r in rows:
        k = key(r)
        acc = agg.setdefault(k, {c: 0 for c in sums})
        for c in sums:
            acc[c] += r[c]
    return agg


def reconcile(left: dict, right: dict, equal) -> dict:
    """left/right: key -> value. ``equal(a, b)`` decides a matched pair."""
    both = [k for k in left if k in right]
    matched = [k for k in both if equal(left[k], right[k])]
    return {
        "left_rows": len(left),
        "right_rows": len(right),
        "matched": len(matched),
        "mismatched": len(both) - len(matched),
        "left_only": len([k for k in left if k not in right]),
        "right_only": len([k for k in right if k not in left]),
        "mismatched_keys": sorted(
            "|".join(k) if isinstance(k, tuple) else str(k) for k in both if k not in matched
        ),
    }


def step(slot: str, rows_before: int, rows_after: int, what: str) -> dict:
    return {"slot": slot, "rows_before": rows_before, "rows_after": rows_after, "what": what}


def device(slot: str, n: int, what: str = "sample file = output of one item") -> dict:
    return step(slot, n, n, what)
