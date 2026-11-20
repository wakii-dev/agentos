"""``aggregate`` operation — group-by + aggregations (spec R-03, Open-Q7).

The 7th first-class operation kind. Captures the duplicate-MAP SUM the tax-MVP
reference reconciler does before its merge (``_aggregate_duplicate_maps``) — a
piece of vocabulary the original 6 kinds could NOT express (``merge`` only offers
dedupe-DROP, never group-by-SUM).

Parameters::

    {
      "group_by": [col, ...],                 # grouping keys (may be empty)
      "aggregations": [
        {"field": col, "func": <agg>, "as": out_name},
        ...
      ]
    }

``func`` ∈ {sum, count, mean, min, max, nunique, first, last}. An empty
``group_by`` performs a GLOBAL aggregation (a single-row result).

Determinism: group keys are sorted (``sort=True`` + an explicit stable sort), the
aggregation order follows the declared ``aggregations`` order, and the engine uses
no wall-clock / randomness — same input ⇒ same output frame, row order included.

Fail-closed (raises :class:`OperationError`, never silently coerces / drops):

- missing / non-list ``group_by`` or ``aggregations``;
- an empty ``aggregations`` list (nothing to compute);
- an aggregation spec missing ``field`` / ``func`` / ``as``;
- an unknown ``func``;
- a ``group_by`` key or an aggregation ``field`` absent from the input columns;
- a non-string / empty ``group_by`` key, or a duplicate ``group_by`` key (pandas
  silently collapses these, masking a malformed grouping);
- a duplicate output (``as``) name, or an ``as`` name that collides with a
  ``group_by`` key (either would silently overwrite a column).
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from .base import OpContext, OperationError, register
from ._numeric import to_numeric_locale

#: Aggregations that REQUIRE a numeric input. On a column read as locale-formatted strings
#: ("4,428.57"), pandas ``sum`` would CONCATENATE the strings (silent-wrong) — so these
#: funcs coerce their field locale-aware first (count/nunique/first/last keep the raw column).
_NUMERIC_FUNCS: frozenset[str] = frozenset({"sum", "mean", "min", "max"})

#: func -> pandas aggregation name. ``first``/``last`` are order-sensitive; the
#: input order is preserved by groupby (``sort`` only orders the GROUP KEYS, not
#: the rows within a group), so they are deterministic on a stable input.
def _join_unique(values: "pd.Series") -> str:
    """Distinct non-blank values of a group as text, first-seen order, joined by a newline
    (``join_unique``). Deterministic and order-preserving; blank/null cells are skipped."""
    seen: dict[str, None] = {}
    for value in values:
        if value is None or (not isinstance(value, str) and pd.isna(value)):
            continue
        text = str(value).strip()
        if text:
            seen.setdefault(text, None)
    return "\n".join(seen)


_AGG_FUNCS: "dict[str, str | Callable[[pd.Series], str]]" = {
    "sum": "sum",
    "count": "count",
    "mean": "mean",
    "min": "min",
    "max": "max",
    "nunique": "nunique",
    "first": "first",
    "last": "last",
    "join_unique": _join_unique,
}


def _require_list(params: dict, key: str) -> list:
    value = params.get(key)
    if not isinstance(value, list):
        raise OperationError(
            f"aggregate requires a list {key!r}, got {type(value).__name__}",
            kind="aggregate",
        )
    return value


def _plan_aggregate(
    params: dict, columns: "list[str]"
) -> "tuple[list[str], list[tuple[str, str, str]]]":
    """Validate aggregate params against ``columns`` and return
    ``(group_by, named_aggs)`` where each named agg is ``(out_name, field, pandas_func)``.

    The SINGLE validation path shared by the materialized op (``execute``, passing
    ``data.columns``) and the CHUNKED driver (``_chunked_ops``, passing a ``TableRef``'s
    declared ``columns``) — so both fail-closed identically without the chunked path
    needing to read the data to validate. Fail-closed (raises :class:`OperationError`)."""
    columns_set = set(columns)
    group_by = _require_list(params, "group_by")
    aggregations = _require_list(params, "aggregations")
    if not aggregations:
        raise OperationError("aggregate needs at least one aggregation", kind="aggregate")

    # Reject a non-string / empty group key (pandas would coerce or raise opaquely).
    bad_keys = [k for k in group_by if not isinstance(k, str) or not k]
    if bad_keys:
        raise OperationError(
            f"group_by keys must be non-empty strings, got {bad_keys!r}", kind="aggregate"
        )

    # Reject duplicate group keys (e.g. ['g', 'g']) — pandas silently collapses
    # them into one column, masking a malformed grouping intent. Fail-closed.
    if len(set(group_by)) != len(group_by):
        raise OperationError(
            f"duplicate group_by keys: {group_by!r}", kind="aggregate"
        )

    # Validate group keys exist (fail-closed — never group on an absent column).
    missing_keys = [k for k in group_by if k not in columns_set]
    if missing_keys:
        raise OperationError(
            f"group_by columns absent: {missing_keys}", kind="aggregate"
        )

    # Build (output_name -> (field, pandas_func)), validating each spec. Seed the
    # taken-name set with the group keys: an aggregation ``as`` that COLLIDES with a
    # group-by column would make pandas silently overwrite the group-key column with
    # the aggregated value (the key labels are LOST and the frame is corrupt). Treat
    # a group-key collision the same as a duplicate aggregation output — fail-closed.
    named_aggs: list[tuple[str, str, str]] = []
    seen_out: set[str] = set(group_by)
    for spec in aggregations:
        if not isinstance(spec, dict):
            raise OperationError(
                f"aggregation must be an object, got {type(spec).__name__}", kind="aggregate"
            )
        field = spec.get("field")
        func = spec.get("func")
        out_name = spec.get("as")
        if not field or not func or not out_name:
            raise OperationError(
                "aggregation needs field + func + as", kind="aggregate"
            )
        pandas_func = _AGG_FUNCS.get(func)
        if pandas_func is None:
            raise OperationError(
                f"unknown aggregation func {func!r}; known: {sorted(_AGG_FUNCS)}",
                kind="aggregate",
            )
        if field not in columns_set:
            raise OperationError(
                f"aggregation field {field!r} absent from input columns", kind="aggregate"
            )
        if out_name in seen_out:
            collision = "group_by key" if out_name in set(group_by) else "aggregation output"
            raise OperationError(
                f"aggregation output name {out_name!r} collides with a {collision}",
                kind="aggregate",
            )
        seen_out.add(out_name)
        named_aggs.append((out_name, field, pandas_func))
    return group_by, named_aggs


def _aggregate_frame(
    data: pd.DataFrame, group_by: "list[str]", named_aggs: "list[tuple[str, str, str]]",
    sort_groups: bool = True,
) -> pd.DataFrame:
    """Run the (already-validated) grouped/global aggregation on a full frame — the
    materialized core, shared by ``execute`` and the chunked driver's empty-input
    fallback. Locale-coerces numeric-func fields (gap C) into throwaway temp columns."""
    # Locale-number fix (gap C): a numeric agg (sum/mean/min/max) on a column read as
    # thousand-separated STRINGS would silently CONCATENATE ("4,428.57" + "34,000" =
    # "4,428.5734,000"). Coerce each such field locale-aware into a THROWAWAY temp column
    # and point the NamedAgg at it — count/nunique/first/last keep the raw column, and the
    # temp columns never appear in the output (NamedAgg names the result by ``as``).
    work = data
    field_to_col: dict[str, str] = {}
    skip_fields: set[str] = set()  # genuinely non-numeric fields → keep the RAW column
    for _out, fld, fn in named_aggs:
        if fn not in _NUMERIC_FUNCS or pd.api.types.is_numeric_dtype(data[fld]):
            continue
        if fld in field_to_col or fld in skip_fields:
            continue
        coerced = to_numeric_locale(data[fld])
        if not coerced.notna().any():
            # The field is GENUINELY non-numeric — every cell coerced to NaN (free text,
            # or a date stored as an ISO string like "2024-01-15"). Redirecting min/max to
            # an all-NaN temp would silently turn a MEANINGFUL lexicographic extreme (the
            # earliest/latest date) into NaN — a silent regression vs the pre-fix behaviour.
            # Keep the RAW column instead. A real locale-NUMBER column always parses to at
            # least one non-NaN value, so gap C (sum/mean over "4,428.57") is unaffected.
            skip_fields.add(fld)
            continue
        tmp = f"__agg_num__{fld}"
        if work is data:
            work = data.copy()
        work[tmp] = coerced
        field_to_col[fld] = tmp

    def _col_for(fld: str, fn: str) -> str:
        return field_to_col[fld] if (fn in _NUMERIC_FUNCS and fld in field_to_col) else fld

    agg_kwargs = {
        out: pd.NamedAgg(column=_col_for(fld, fn), aggfunc=fn) for out, fld, fn in named_aggs
    }

    if not group_by:
        # Global aggregation -> a single-row frame in declared order.
        row = {out: work[_col_for(fld, fn)].agg(fn) for out, fld, fn in named_aggs}
        return pd.DataFrame([row], columns=[out for out, _, _ in named_aggs])

    # Grouped aggregation. ``sort_groups`` (default True) orders the group keys deterministically (False keeps first-seen order);
    # ``dropna=False`` keeps groups whose key is null (a real fact, not noise) so
    # the aggregation never silently drops rows. ``as_index=False`` keeps the
    # group keys as columns in a stable left-to-right order.
    result = (
        work.groupby(group_by, as_index=False, sort=sort_groups, dropna=False)
        .agg(**agg_kwargs)
        .reset_index(drop=True)
    )
    return result


@register("aggregate")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    # Chunked fast-path: a LARGE spilled Parquet TableRef is aggregated in row-group
    # batches (per-group partials accumulated, then finalized) so the full frame is
    # never materialized. A non-chunkable agg (nunique/first/last, or a genuinely
    # non-numeric numeric-func field) returns None → materialize + run the normal path.
    from services.runtime.perf import table_io

    if table_io.is_chunkable_ref(data):
        from . import _chunked_ops
        if _chunked_ops.aggregate_is_chunkable(params):
            chunked = _chunked_ops.chunked_aggregate(params, data, ctx)
            if chunked is not None:
                return chunked
        data = table_io.resolve_ref_full(data)  # fall back to materialized

    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"aggregate expects a DataFrame, got {type(data).__name__}", kind="aggregate"
        )

    if data.empty:
        # An EMPTY upstream list (no rows ⇒ no schema, e.g. a source with nothing to
        # report) gets the declared group / field columns it lacks, so it aggregates to
        # "no group" instead of failing "columns absent" — the same rule as ``reconcile``
        # (S1d/S1e). A frame WITH rows that lacks a column still fails loud below.
        declared = [k for k in params.get("group_by") or [] if isinstance(k, str)] + [
            a.get("field") for a in params.get("aggregations") or []
            if isinstance(a, dict) and isinstance(a.get("field"), str)]
        missing = [c for c in dict.fromkeys(declared) if c not in data.columns]
        if missing:
            data = data.reindex(columns=[*data.columns, *missing])
    group_by, named_aggs = _plan_aggregate(params, list(data.columns))
    sort_groups = params.get("sort_groups", True) is not False
    result = _aggregate_frame(data, group_by, named_aggs, sort_groups)
    from services.runtime.reconciliation.provenance import grouped_lineage
    return grouped_lineage(data, result, group_by)
