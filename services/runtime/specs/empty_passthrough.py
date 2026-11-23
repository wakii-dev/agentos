"""Untyped-empty table pass-through (spec hr-16-work-assignment-decision AD-13, GitLab #1931).

A source that answers successfully with ZERO rows (``totalEmployee 0``, ``data []``) reaches the
interpreter as a table with no rows AND no columns — the "untyped-empty" frame: nothing says what
columns it would have had. Every table op that names a column (derive, lookup, sort, group,
rule check, …) would fail on it, one op kind at a time, and the column grounding in
``interpreter._ground_operations`` would even fuzzy-match the missing column against ANOTHER
table's header. The honest reading of "no data in" is "no data out", so the rule lives ONCE, here,
at the interpreter seam every skill runs through (trial == run):

* an op of a table kind whose PRIMARY input is an untyped-empty table is NOT executed — its output
  is the same untyped-empty table, and the step records a note (trace + warning) saying so;
* the emptiness chains: the skipped op's output is untyped-empty too, so the next op skips as well;
* a table WITH columns and 0 rows is NOT touched (the ops already handle it) — except as the
  LEFT side of a left/inner join whose reference is untyped-empty (hr-07b T-9): no left row ⇒
  provably no result row, yet the op would fail on the reference's missing key column;
* only a declared ``table`` input counts — an uploaded ``file`` that came out empty stays loud
  (an empty upload is a user error, not "no data today");
* a fetch that FAILS (403, timeout) never reaches here — it raises before any table exists.

Pure and deterministic (no I/O), so the same plan is computed by the live run and the trial.
"""
from __future__ import annotations

from typing import Any

#: Shown on the step's trace line and in its warnings — the "not silent" half of the rule.
EMPTY_INPUT_NOTE = "không có dữ liệu đầu vào — bỏ qua"
EMPTY_INPUT_WARNING = "Không có dữ liệu đầu vào nên bước này được bỏ qua."

#: Table-in/table-out op kinds the rule applies to. ``report`` (split_by already yields no file
#: plus a warning), ``fetch``, ``reconcile`` (an empty side is a meaningful comparison) and the
#: model-backed kinds keep their own behaviour.
PASSTHROUGH_KINDS = frozenset(
    {"merge", "transform", "detect", "aggregate", "derive_column", "pivot", "unpivot"}
)

#: ``merge`` joins whose empty LEFT side provably yields an empty result (no row to keep).
_EMPTY_LEFT_JOINS = frozenset({"left", "inner"})
_TABLE_TYPES = frozenset({"table", "dataframe", "frame"})


def _no_rows(value: Any) -> bool:
    """True for a DataFrame with no rows (with or without columns)."""
    shape = getattr(value, "shape", None)
    return hasattr(value, "columns") and bool(shape) and shape[0] == 0


def _join_without_left_rows(op: dict, zero: set[str], empty: set[str]) -> bool:
    """A left/inner join whose fact table has no row and whose reference is untyped-empty."""
    ref = op.get("input_ref")
    refs = [str(r) for r in ref] if isinstance(ref, list) else []
    params = op.get("params") or {}
    return (op.get("kind") == "merge" and params.get("mode") == "join"
            and params.get("join_how", "inner") in _EMPTY_LEFT_JOINS and len(refs) > 1
            and refs[0] in zero and any(r in empty for r in refs[1:]))


def is_untyped_empty(value: Any) -> bool:
    """True for a DataFrame with no rows and no columns."""
    shape = getattr(value, "shape", None)
    return hasattr(value, "columns") and tuple(shape or ()) == (0, 0)


def _primary_refs(op: dict) -> list[str]:
    """The refs that must ALL be untyped-empty for ``op`` to pass through ([] = never)."""
    ref = op.get("input_ref")
    refs = [str(r) for r in ref] if isinstance(ref, list) else ([str(ref)] if ref else [])
    params = op.get("params") or {}
    if op["kind"] == "merge" and params.get("mode") == "join":
        # A lookup/join: the first ref is the fact table, the rest are reference tables.
        return refs[:1] if params.get("join_how", "inner") in _EMPTY_LEFT_JOINS else []
    return refs


def plan_empty_passthrough(spec: dict, operations: list, namespace: dict[str, Any]) -> set[str]:
    """Ids of the ops that must be skipped because their primary input is untyped-empty."""
    declared = {d.get("name"): str(d.get("type") or "").lower() for d in spec.get("inputs") or []}
    empty = {
        str(ref) for ref, value in namespace.items()
        if declared.get(ref) in _TABLE_TYPES and is_untyped_empty(value)
    }
    zero = {
        str(ref) for ref, value in namespace.items()
        if declared.get(ref) in _TABLE_TYPES and _no_rows(value)
    }
    skipped: set[str] = set()
    for op in operations:
        if op.get("kind") not in PASSTHROUGH_KINDS:
            continue
        refs = _primary_refs(op)
        if (refs and all(ref in empty for ref in refs)) or _join_without_left_rows(op, zero, empty):
            skipped.add(op["id"])
            empty.update((op["id"], f"{op['id']}.output"))
    return skipped


def empty_output() -> Any:
    """A fresh untyped-empty table (never share one frame between ops)."""
    import pandas as pd

    return pd.DataFrame()


def op_trace_summary(output: Any) -> str:
    """A short, safe description of an op's result for the Log trace (no heavy
    serialization): row count for a frame/list, key count for a dict, else type."""
    try:
        shape = getattr(output, "shape", None)
        if shape is not None and len(shape) >= 1:
            return f"{shape[0]} dòng"
        if isinstance(output, (list, tuple)):
            return f"{len(output)} mục"
        if isinstance(output, dict):
            return f"{len(output)} khoá"
        if isinstance(output, str):
            return f"{len(output)} ký tự"
        return type(output).__name__
    except Exception:  # noqa: BLE001 - a trace summary must never break a run
        return "?"
