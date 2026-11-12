"""``merge`` operation — combine N input tables into one (spec R-03).

Captures the "An Khoa: gộp 6 file CQT" requirement as parameters: ``mode``
(concat | join), ``expected_parts`` (fail-closed if the count is wrong),
``dedupe_key`` + ``dedupe_strategy``. Deterministic: stable concat order, stable
dedupe (``keep_first`` / ``keep_last``).

Received-file checks (spec hr-12-bhxh-decrease-resigned R-19/R-20; hr-07a-econtract-import-prep
R-15), each only when declared: ``required_columns`` / ``text_columns`` / ``unique_key`` /
``unique_key_columns`` / ``max_rows`` / ``drop_blank_rows`` (``_intake_checks``). ``sheet`` /
``sheet_pattern`` are read by the upload bridge (``specs/upload_data.py``), not here.
"""

from __future__ import annotations

from functools import reduce

import pandas as pd

from .base import OpContext, OperationError, register
from services.runtime.reconciliation.provenance import (
    attach_lineage, concat_lineage, lineage_rows, select_lineage, union_lineage,
)


#: Named reason of a short fan-in (spec teach-recorded-workflow-e2e, TeachRecordedErrorCode).
PARTS_MISSING = "parts_missing"


class PartsMissing(OperationError):
    """Fewer parts than ``expected_parts`` reached the merge (e.g. a map row produced no
    file). Fail-closed: a partial concat would ship a silently incomplete table. The class
    name crosses the Temporal boundary as the failure type; ``code`` names the reason."""

    code = PARTS_MISSING

    def __init__(self, expected: int, got: int) -> None:
        self.expected, self.got = expected, got
        super().__init__(f"{PARTS_MISSING}: expected {expected} parts, got {got}", kind="merge")


#: ``mark_unmatched``: a column naming each joined row ``both`` / ``left_only`` / ``right_only``
#: so a row WITHOUT a match (an unknown key) can be listed for a person instead of shipping
#: with blank looked-up fields.
_JOIN_STATUS = "_join_status"

#: Reserved per-input row-position column used only while joining, so each output row can
#: union the ER2 row lineage of the input rows that produced it (spec ER2 T-4). Dropped
#: before the result leaves the op; an input that already carries one fails loud.
_LINEAGE_MARKER = "__agentos_lineage_"


def _with_marker(frame: pd.DataFrame, index: int) -> pd.DataFrame:
    """A COPY of ``frame`` with its row positions in the reserved marker column (never
    mutates the caller's frame — ``normalize_key_columns`` returns the input itself when
    there is nothing to normalize)."""
    out = frame.copy()
    out[f"{_LINEAGE_MARKER}{index}"] = range(len(out))
    return out


def _joined_lineage(result: pd.DataFrame, frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Drop the marker columns and attach, per joined row, the union of the lineage of
    every input row that contributed to it (an unmatched side contributes nothing)."""
    markers = [c for c in result.columns if str(c).startswith(_LINEAGE_MARKER)]
    lineages = [lineage_rows(frame) for frame in frames]
    rows = []
    for values in result[markers].itertuples(index=False, name=None):
        contributors = [
            lineages[int(str(marker)[len(_LINEAGE_MARKER):])][int(value)]
            for marker, value in zip(markers, values) if pd.notna(value)
        ]
        rows.append(union_lineage(*contributors))
    return attach_lineage(result.drop(columns=markers), rows)


def _free_indicator_name(frames: list[pd.DataFrame], base: str = _JOIN_STATUS) -> str:
    """Pick an indicator-column name not already present in any input frame.

    Chaining two ``mark_unmatched`` joins (e.g. a reconciliation key spine
    left-joined to each side in turn) would otherwise reuse ``_join_status``;
    the second join inherits that column from the first and pandas rejects it
    ("Cannot use name of an existing column for indicator column"). Suffix
    deterministically (``_join_status_2``, ``_join_status_3`` …) so BOTH join
    stages keep their own match status instead of crashing."""
    taken = {c for f in frames for c in f.columns}
    if base not in taken:
        return base
    i = 2
    while f"{base}_{i}" in taken:
        i += 1
    return f"{base}_{i}"


def _keep_integer_columns(result: pd.DataFrame, frames: list[pd.DataFrame]) -> pd.DataFrame:
    """A left/outer join fills unmatched rows with NaN, and pandas then turns an INTEGER
    column (an employee code 105001) into float — the deliverable shows ``105001.0``. Restore
    those columns as nullable integers (the values were integers on input; blanks stay blank)."""
    ints = {c for f in frames for c in f.columns if pd.api.types.is_integer_dtype(f[c].dtype)}
    for c in ints & set(result.columns):
        if pd.api.types.is_float_dtype(result[c].dtype):
            result[c] = result[c].astype("Int64")
    return result


def _missing(value) -> bool:
    """``pd.isna`` for ONE cell: a container (list / tuple / dict / array) is a value — on an
    empty one ``pd.isna`` answers an empty array, whose truth value raises."""
    if isinstance(value, (list, tuple, dict, set)) or getattr(value, "ndim", 0) > 0:
        return False
    return bool(pd.isna(value))


def _nulls_to_none(result: pd.DataFrame) -> pd.DataFrame:
    """Unmatched join rows leave NaN / NaT / pd.NA in the other side's cells. Downstream
    templates read those cells as plain values (``(x.col or '')``) — NaN is truthy and pd.NA
    raises, so a "no match" silently reads as a match. Make every missing cell Python
    ``None`` (JSON null) in the columns that have one; complete columns keep their dtype.
    Float columns keep NaN (and their dtype) so downstream arithmetic / aggregates in
    other packs are unchanged (senior review #1845)."""
    for c in result.columns:
        col = result[c]
        if pd.api.types.is_float_dtype(col):
            continue
        if col.isna().any():  # a list / dict cell (``labels: []``) is a value, never "missing"
            result[c] = pd.Series([None if _missing(v) else v for v in col.tolist()],
                                  index=result.index, dtype=object)
    return result


def _as_frames(data) -> list[pd.DataFrame]:
    if data is None:
        return []
    if isinstance(data, pd.DataFrame):
        return [data]
    if isinstance(data, (list, tuple)):
        frames = [d for d in data if d is not None]
        for f in frames:
            if not isinstance(f, pd.DataFrame):
                raise OperationError(f"merge input is not a DataFrame: {type(f).__name__}", kind="merge")
        return list(frames)
    if isinstance(data, dict):
        return [v for v in data.values() if isinstance(v, pd.DataFrame)]
    raise OperationError(f"merge cannot interpret input of type {type(data).__name__}", kind="merge")


@register("merge")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    expected = params.get("expected_parts")
    on_missing = params.get("on_missing_part", "fail")
    if expected is not None and (isinstance(expected, bool) or not isinstance(expected, int)):
        raise OperationError(f"expected_parts must be an integer, got {expected!r}", kind="merge")
    # Count parts BEFORE the type check: a missing part arrives as ``None`` beside
    # not-yet-coerced siblings, and "a part is missing" is the cause to name.
    present = (sum(1 for d in data if d is not None) if isinstance(data, (list, tuple))
               else len(_as_frames(data)))
    if expected is not None and present < expected and on_missing == "fail":
        raise PartsMissing(expected, present)
    frames = _as_frames(data)

    if expected is not None and len(frames) != expected:
        msg = f"expected {expected} parts, got {len(frames)}"
        if on_missing == "fail":
            raise OperationError(msg, kind="merge")
        # warn / ignore: proceed with what we have (the interpreter logs it).
        ctx.extra.setdefault("warnings", []).append(f"merge: {msg}")

    if not frames:
        raise OperationError("merge received no input tables", kind="merge")
    if any(str(c).startswith(_LINEAGE_MARKER) for f in frames for c in f.columns):
        raise OperationError("input uses a reserved provenance marker column", kind="merge")

    mode = params.get("mode", "concat")
    if mode == "concat":
        result = concat_lineage(frames, pd.concat(frames, ignore_index=True))
    elif mode == "join":
        from ._key_normalize import normalize_key_columns, validate_key_normalize

        how = params.get("join_how", "inner")
        key_normalize = validate_key_normalize(params.get("key_normalize"))
        left_on, right_on = params.get("left_on"), params.get("right_on")
        created_ind: str | None = None
        if left_on and right_on:
            # 2-frame asymmetric join — the key has DIFFERENT column names on each side
            # (the validated real-BRD case, e.g. Số RSA ↔ OrderCode), with an optional
            # key_normalize (strip_apostrophe …) applied to BOTH sides before matching.
            if len(frames) != 2:
                raise OperationError("merge left_on/right_on requires exactly 2 inputs", kind="merge")
            lon = left_on if isinstance(left_on, list) else [left_on]
            ron = right_on if isinstance(right_on, list) else [right_on]
            left = _with_marker(normalize_key_columns(frames[0], lon, key_normalize), 0)
            right = _with_marker(normalize_key_columns(frames[1], ron, key_normalize), 1)
            if params.get("mark_unmatched"):
                created_ind = _free_indicator_name([left, right])
            try:
                result = left.merge(right, left_on=lon, right_on=ron, how=how,
                                    indicator=created_ind or False)
            except KeyError as exc:
                raise OperationError(f"merge left_on/right_on missing in an input: {exc}", kind="merge") from exc
            except ValueError as exc:
                raise OperationError(f"merge join failed: {exc}", kind="merge") from exc
        else:
            join_key = params.get("join_key")
            if not join_key:
                raise OperationError("merge mode=join requires join_key (or left_on + right_on)", kind="merge")
            jk = join_key if isinstance(join_key, list) else [join_key]
            norm_frames = [_with_marker(normalize_key_columns(f, jk, key_normalize), i)
                           for i, f in enumerate(frames)]
            if params.get("mark_unmatched") and len(norm_frames) == 2:
                created_ind = _free_indicator_name(norm_frames)
            try:
                mark = created_ind or False
                result = reduce(lambda a, b: a.merge(b, on=join_key, how=how, indicator=mark), norm_frames)
            except KeyError as exc:
                raise OperationError(f"join_key {join_key} missing in an input: {exc}", kind="merge") from exc
            except ValueError as exc:
                raise OperationError(f"join_key {join_key} join failed: {exc}", kind="merge") from exc
        if created_ind and created_ind in result.columns:  # Categorical → plain text (JSON-safe, comparable)
            result[created_ind] = result[created_ind].astype(str)
        result = _joined_lineage(_nulls_to_none(_keep_integer_columns(result, frames)), frames)
    elif mode == "union":
        # Vertical UNION of ONE key column from EACH input frame into a single DISTINCT
        # column — the reconciliation "key spine" built from two DIFFERENTLY-NAMED key
        # columns (e.g. PaymentRequestCode ⋃ Mã đối soát → Ma_Doi_soat). Unlike concat
        # (which stacks whole like-shaped frames + dedups whole ROWS), union PROJECTS one
        # column per frame, renames each to a common output name, stacks them, and keeps
        # each distinct key exactly once. ``union_columns`` is ALIGNED to input (frame)
        # order; a shorter list reuses its last entry for the remaining frames.
        from ._key_normalize import normalize_key_columns, validate_key_normalize

        union_cols = params.get("union_columns")
        if isinstance(union_cols, str):
            union_cols = [union_cols]
        if not union_cols:
            raise OperationError("merge mode=union requires union_columns", kind="merge")
        out_col = str(params.get("as") or union_cols[0])
        series: list[pd.Series] = []
        for idx, f in enumerate(frames):
            col = union_cols[idx] if idx < len(union_cols) else union_cols[-1]
            if col not in f.columns:
                raise OperationError(
                    f"union column {col!r} missing in input #{idx + 1}", kind="merge"
                )
            series.append(f[col])
        result = concat_lineage(
            frames, pd.concat(series, ignore_index=True).rename(out_col).to_frame())
        key_normalize = validate_key_normalize(params.get("key_normalize"))
        if key_normalize:
            result = normalize_key_columns(result, [out_col], key_normalize)
        # A key spine drops empty keys (a null/blank key is not a reconciliation subject)
        # and keeps each distinct key exactly once (the DISTINCT the doc asks for).
        result = select_lineage(result, result[result[out_col].notna()])
        result = select_lineage(result, result[result[out_col].astype(str).str.strip() != ""])
        result = select_lineage(result, result.drop_duplicates(subset=[out_col]))
        result = result.reset_index(drop=True)
    else:
        raise OperationError(f"unknown merge mode {mode!r}", kind="merge")

    dedupe_key = params.get("dedupe_key")
    strategy = params.get("dedupe_strategy", "none")
    if dedupe_key and strategy != "none":
        missing = [k for k in dedupe_key if k not in result.columns]
        if missing:
            raise OperationError(f"dedupe_key columns absent: {missing}", kind="merge")
        keep = "first" if strategy == "keep_first" else "last"
        result = select_lineage(result, result.drop_duplicates(subset=dedupe_key, keep=keep))
        result = result.reset_index(drop=True)

    # Received-file checks (required_columns / text_columns / unique_key / unique_key_columns /
    # max_rows / drop_blank_rows) — only when the op params declare them (spec
    # hr-12-bhxh-decrease-resigned R-19/R-20, hr-07a-econtract-import-prep R-15;
    # ``_intake_checks``).
    from . import _intake_checks

    return _intake_checks.apply(result, params)
