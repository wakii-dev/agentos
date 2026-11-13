"""``reconcile`` operation — match two tables on a key, flag discrepancies.

Input is a dict ``{"left": DataFrame, "right": DataFrame}`` (the interpreter
resolves ``left_ref`` / ``right_ref``). Joins on ``key``, compares
``compare_fields`` within ``tolerance``, and flags / fails / drops mismatches per
``on_mismatch``. Returns the joined frame plus a ``_match`` status column.

``key_normalize`` canonicalises the key columns on BOTH sides before the join so
purely cosmetic formatting differences (a leading-zero invoice number on one
system, trailing whitespace, mixed case) don't surface as false "missing" rows.
This is a recurring class of false discrepancy in invoice reconciliation (e.g. CQT
``1C26MSA05614175`` vs BI ``1C26MSA5614175`` — the SAME invoice), so the fix lives
in the operation, not per-flow.

Optional ``time_fields: {left, right}`` + ``time_window_seconds`` pair rows on the key AND
``|left.time - right.time| <= window``, one-to-one, nearest time first (``_time_window_match``):
a repeated key no longer multiplies the matched rows, and each matched row carries
``_time_delta_seconds``. Absent ⇒ the plain key join above, unchanged.
"""

from __future__ import annotations

import pandas as pd

from .base import OpContext, OperationError, register
from services.runtime.reconciliation.provenance import (
    attach_lineage, lineage_rows, select_lineage, union_lineage,
)

# Key normalization is the shared SoT in ``_key_normalize`` (reused by merge mode=join), so
# the names stay in lock-step with the join-key inference vocabulary across both ops.
from ._key_normalize import (  # noqa: E402
    KEY_NORMALIZERS as _KEY_NORMALIZERS,
    normalize_key_value as _normalize_key_value,
)
from ._time_window_match import (  # noqa: E402
    TIME_DELTA_COLUMN, pair_ids, window_params, with_time_column,
)


def _pair(data) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not isinstance(data, dict) or "left" not in data or "right" not in data:
        raise OperationError("reconcile expects {'left': df, 'right': df}", kind="reconcile")
    left, right = data["left"], data["right"]
    if not isinstance(left, pd.DataFrame) or not isinstance(right, pd.DataFrame):
        raise OperationError("reconcile left/right must be DataFrames", kind="reconcile")
    return left, right


@register("reconcile")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    left, right = _pair(data)
    key = params.get("key")
    if not key:
        raise OperationError("reconcile requires key", kind="reconcile")
    # An EMPTY side (an upstream list with no rows — e.g. a rejected return with no lines)
    # carries no schema: it gets the declared key / compare columns, so every row of the
    # other side lands in its ``missing_*`` bucket. A side WITH rows that lacks a key
    # column is still a wrong binding and fails loud (factory S1d).
    declared = list(key) + [f for f in params.get("compare_fields") or [] if f not in key]
    left, right = (df.reindex(columns=list(df.columns) + [c for c in declared
                                                           if c not in df.columns])
                   if df.empty else df for df in (left, right))
    window = window_params(params)
    if window is not None:
        left = with_time_column(left, window[0]["left"])
        right = with_time_column(right, window[0]["right"])
    for name, df in (("left", left), ("right", right)):
        missing = [k for k in key if k not in df.columns]
        if missing:
            raise OperationError(f"{name} missing key columns {missing}", kind="reconcile")

    key_normalize = params.get("key_normalize") or []
    if key_normalize:
        unknown = [n for n in key_normalize if n not in _KEY_NORMALIZERS]
        if unknown:
            raise OperationError(
                f"unknown key_normalize {unknown}; supported: {list(_KEY_NORMALIZERS)}",
                kind="reconcile",
            )
        # Canonicalise on COPIES so the join sees normalized keys while we never
        # mutate the caller's frames. The normalized value becomes the output key
        # (the canonical match identity).
        left, right = left.copy(), right.copy()
        for k in key:
            left[k] = left[k].map(lambda v: _normalize_key_value(v, key_normalize))
            right[k] = right[k].map(lambda v: _normalize_key_value(v, key_normalize))

    marker_left = "__agentos_lineage_left"
    marker_right = "__agentos_lineage_right"
    if marker_left in left.columns or marker_right in right.columns:
        raise OperationError("input uses a reserved provenance marker column", kind="reconcile")
    left_rows, right_rows = lineage_rows(left), lineage_rows(right)
    left, right = left.copy(), right.copy()
    left[marker_left] = range(len(left))
    right[marker_right] = range(len(right))
    join_on, deltas = list(key), None
    if window is not None:
        pair = "__agentos_time_pair"
        if pair in left.columns or pair in right.columns:
            raise OperationError("input uses a reserved time-pair column", kind="reconcile")
        left[pair], right[pair], deltas = pair_ids(left, right, list(key), *window)
        join_on.append(pair)
    merged = left.merge(right, on=join_on, how="outer", suffixes=("_left", "_right"),
                        indicator=True)
    if deltas is not None:
        merged[TIME_DELTA_COLUMN] = [
            deltas.get(int(p)) if m == "both" else None
            for p, m in zip(merged[pair], merged["_merge"], strict=True)
        ]
        merged[TIME_DELTA_COLUMN] = merged[TIME_DELTA_COLUMN].astype("float64")
        merged = merged.drop(columns=[pair])
    output_lineage = []
    for li, ri in merged[[marker_left, marker_right]].itertuples(index=False, name=None):
        contributors = []
        if pd.notna(li):
            contributors.append(left_rows[int(li)])
        if pd.notna(ri):
            contributors.append(right_rows[int(ri)])
        output_lineage.append(union_lineage(*contributors))

    compare_fields = params.get("compare_fields") or []
    tolerance = float(params.get("tolerance", 0) or 0)

    # Fail-closed: every compare_field must be present on BOTH sides (so the merge
    # produced the suffixed pair). A field that is a key, exists on only one side,
    # or is a typo yields no {f}_left/{f}_right columns — comparing it would always
    # read None on both sides and silently report "match", masking real
    # discrepancies. Reject up front rather than fake a match.
    uncomparable = [
        f for f in compare_fields
        if f"{f}_left" not in merged.columns or f"{f}_right" not in merged.columns
    ]
    if uncomparable:
        raise OperationError(
            f"compare_fields not comparable (absent on one/both sides, a key, or "
            f"misnamed): {uncomparable}",
            kind="reconcile",
        )

    def _status(row) -> str:
        if row["_merge"] != "both":
            return "missing_left" if row["_merge"] == "right_only" else "missing_right"
        for f in compare_fields:
            lv, rv = row.get(f"{f}_left"), row.get(f"{f}_right")
            if pd.isna(lv) and pd.isna(rv):
                continue
            try:
                if abs(float(lv) - float(rv)) > tolerance:
                    return "mismatch"
            except (TypeError, ValueError):
                if lv != rv:
                    return "mismatch"
        return "match"

    merged["_match"] = merged.apply(_status, axis=1)
    merged = attach_lineage(
        merged.drop(columns=["_merge", marker_left, marker_right]), output_lineage
    )

    on_mismatch = params.get("on_mismatch", "flag")
    bad = merged["_match"] != "match"
    if on_mismatch == "fail" and bool(bad.any()):
        raise OperationError(f"{int(bad.sum())} rows failed reconciliation", kind="reconcile")
    if on_mismatch == "drop":
        merged = select_lineage(merged, merged[~bad]).reset_index(drop=True)
    return merged
