"""``pivot`` operation — pandas ``pivot_table`` cross-tab (đối-soát domain capability).

The cross-tab the original op vocabulary could NOT express. A đối-soát / báo cáo
frequently needs a wide pivot (e.g. "doanh thu theo cửa hàng × tháng") that a
``group``/``aggregate`` (which stays long) cannot produce. This op wraps
``pandas.pivot_table`` and *flattens* its (possibly MultiIndex) result back to a
flat-column DataFrame so every downstream op (``transform`` / ``report`` /
``reconcile``) — all of which assume single-level string columns — keeps working.

Parameters::

    {
      "index":   [col, ...],   # row keys (the pivot's left edge)
      "columns": [col, ...],   # column keys (spread WIDE across the top)
      "values":  [col, ...],   # the measure(s) aggregated into each cell
      "aggfunc": <agg>         # sum | count | mean | min | max | nunique |
                               # first | last | median (default: sum)
    }

At least ONE of ``index`` / ``columns`` MUST be non-empty (an empty pivot has no
shape — fail-closed rather than emit a meaningless single-cell frame). ``values``
may be empty: then EVERY non-key numeric/other column is aggregated (pandas
default), mirroring ``df.pivot_table(index=..., columns=...)``.

Determinism (the spec forbids wall-clock / randomness, requires stable row+column
order): we pass ``sort=True`` + ``observed=True`` to ``pivot_table`` (sorted index
keys, no cartesian explosion of unobserved categoricals), reset the row index to a
plain RangeIndex, and FLATTEN the columns with a fixed, sorted naming scheme — so
the same input always yields the byte-identical frame (column order included).

Flat-column naming (deterministic):

- single ``values`` + single ``columns`` key → ``"<col_value>"`` (the spread key
  value only — the measure is implied by the single value);
- single ``values`` + multiple ``columns`` keys → ``"<v1>__<v2>"`` (the column-key
  tuple joined by ``__``);
- multiple ``values`` → ``"<value_field>__<col_value...>"`` (the measure prefix
  disambiguates the columns), or just ``"<value_field>"`` when there are no
  ``columns`` keys.

The ``index`` keys are emitted as leading flat columns (in declared order); the
spread columns follow, **sorted** by their flattened name for a stable layout.

Fail-closed (raises :class:`OperationError`, never silently coerces / drops):

- a non-DataFrame input;
- non-list ``index`` / ``columns`` / ``values``;
- BOTH ``index`` and ``columns`` empty (no pivot shape);
- a non-string / empty / duplicate key in any of the three lists;
- a key absent from the input columns;
- the same column named in more than one of index/columns/values (an ambiguous
  pivot pandas would handle opaquely);
- an unknown ``aggfunc``;
- a flattened column-name collision (two spread cells map to one name — would
  silently overwrite a column).
"""

from __future__ import annotations

import pandas as pd

from .base import OpContext, OperationError, register

#: aggfunc -> pandas aggregation name. Mirrors ``aggregate._AGG_FUNCS`` (same safe,
#: deterministic set) plus ``median`` (a natural pivot measure). Every entry is a
#: pure, order-stable reduction — no clock, no randomness.
_AGG_FUNCS: dict[str, str] = {
    "sum": "sum",
    "count": "count",
    "mean": "mean",
    "min": "min",
    "max": "max",
    "nunique": "nunique",
    "first": "first",
    "last": "last",
    "median": "median",
}

#: Joins the parts of a flattened (MultiIndex) column name. A double underscore is
#: unlikely to clash with a real column token and reads clearly in a report header.
_FLAT_SEP = "__"


def _require_list(params: dict, key: str) -> list:
    """Return ``params[key]`` as a list (missing → empty list), else fail-closed."""
    value = params.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise OperationError(
            f"pivot requires a list {key!r}, got {type(value).__name__}",
            kind="pivot",
        )
    return value


def _validate_keys(keys: list, label: str, columns) -> None:
    """Reject non-string / empty / duplicate keys, or keys absent from the frame."""
    bad = [k for k in keys if not isinstance(k, str) or not k]
    if bad:
        raise OperationError(
            f"pivot {label} keys must be non-empty strings, got {bad!r}", kind="pivot"
        )
    if len(set(keys)) != len(keys):
        raise OperationError(f"duplicate pivot {label} keys: {keys!r}", kind="pivot")
    missing = [k for k in keys if k not in columns]
    if missing:
        raise OperationError(f"pivot {label} columns absent: {missing}", kind="pivot")


def _flatten_label(label, *, value_prefix_needed: bool) -> str:
    """Flatten one ``pivot_table`` column label to a deterministic flat name.

    ``label`` is either a scalar (single-level columns) or a tuple (MultiIndex:
    ``(value_field, col_value, ...)`` when ``values`` has >1 entry, else
    ``(col_value, ...)``). When only ONE measure is pivoted we drop the redundant
    measure prefix (``value_prefix_needed`` False) so the header reads as just the
    spread-key value(s) — the natural cross-tab look.
    """
    if isinstance(label, tuple):
        parts = list(label)
        if not value_prefix_needed and parts:
            # Single measure: the first level IS the value field — redundant. Drop it
            # UNLESS dropping would leave nothing (no columns keys → keep the measure).
            if len(parts) > 1:
                parts = parts[1:]
        return _FLAT_SEP.join(str(p) for p in parts)
    return str(label)


@register("pivot")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"pivot expects a DataFrame, got {type(data).__name__}", kind="pivot"
        )

    index = _require_list(params, "index")
    columns = _require_list(params, "columns")
    values = _require_list(params, "values")

    # Fail-closed: a pivot with NO row keys AND NO column keys has no shape.
    if not index and not columns:
        raise OperationError(
            "pivot needs at least one of index / columns (empty pivot has no shape)",
            kind="pivot",
        )

    cols = data.columns
    _validate_keys(index, "index", cols)
    _validate_keys(columns, "columns", cols)
    _validate_keys(values, "values", cols)

    # A column may belong to exactly ONE role (index XOR columns XOR values). The
    # same field in two roles is an ambiguous pivot pandas resolves opaquely.
    seen: dict[str, str] = {}
    for role, keys in (("index", index), ("columns", columns), ("values", values)):
        for k in keys:
            if k in seen:
                raise OperationError(
                    f"pivot column {k!r} used in both {seen[k]} and {role}", kind="pivot"
                )
            seen[k] = role

    aggfunc_name = params.get("aggfunc", "sum")
    if not isinstance(aggfunc_name, str):
        raise OperationError(
            f"pivot aggfunc must be a string, got {type(aggfunc_name).__name__}",
            kind="pivot",
        )
    pandas_func = _AGG_FUNCS.get(aggfunc_name)
    if pandas_func is None:
        raise OperationError(
            f"unknown pivot aggfunc {aggfunc_name!r}; known: {sorted(_AGG_FUNCS)}",
            kind="pivot",
        )

    # ``values`` empty → pivot every remaining (non-key) column, like pandas default.
    values_arg = values or None
    # Multiple measures need a value prefix to disambiguate the flattened columns;
    # a single measure (explicit or the lone remaining column) does not.
    value_prefix_needed = bool(values_arg) and len(values) > 1

    try:
        pivoted = pd.pivot_table(
            data,
            index=index or None,
            columns=columns or None,
            values=values_arg,
            aggfunc=pandas_func,
            sort=True,         # deterministic key order
            observed=True,     # no cartesian blow-up over unobserved categoricals
            dropna=True,       # drop all-NaN spread columns (no phantom columns)
        )
    except (KeyError, ValueError, TypeError) as exc:
        # pandas raises e.g. on an aggfunc that cannot apply to a column's dtype
        # (sum over strings). Surface as a precise fail-closed error, never a crash.
        raise OperationError(f"pivot_table failed: {exc}", kind="pivot") from exc

    # ``index`` empty → pivot_table returns a single-row frame whose index is the
    # default 0; otherwise the index holds the (possibly Multi) row keys. Move the
    # row keys back to columns so the result is a flat, RangeIndexed frame.
    if index:
        pivoted = pivoted.reset_index()

    # Flatten the (possibly MultiIndex) columns to deterministic flat names. The
    # leading ``index`` keys keep their literal names; the spread columns are
    # flattened + then sorted for a stable layout.
    flat_names: list[str] = []
    for label in pivoted.columns:
        if isinstance(label, tuple):
            # A reset_index of a MultiIndex-column frame pads index keys to tuples
            # like ``("grp", "")`` — collapse those back to the bare key name.
            non_empty = [p for p in label if p != ""]
            if len(non_empty) == 1 and non_empty[0] in index:
                flat_names.append(str(non_empty[0]))
                continue
        flat_names.append(_flatten_label(label, value_prefix_needed=value_prefix_needed))

    # Fail-closed on a flatten collision (two cells → one name would silently
    # overwrite a column, corrupting the cross-tab).
    if len(set(flat_names)) != len(flat_names):
        dupes = sorted({n for n in flat_names if flat_names.count(n) > 1})
        raise OperationError(
            f"pivot produced duplicate flat column name(s) {dupes}", kind="pivot"
        )
    pivoted.columns = flat_names

    # Stable column layout: index keys first (declared order), then the spread
    # columns sorted by their flat name. Determinism — same input ⇒ same column order.
    spread = sorted(n for n in flat_names if n not in index)
    ordered = [k for k in index if k in flat_names] + spread
    result = pivoted.loc[:, ordered].reset_index(drop=True)
    # ``columns.name`` carries the spread-key name (e.g. "month") off pivot_table;
    # clear it so the flat frame has a plain, nameless column axis (deterministic
    # equality with a hand-built frame in tests).
    result.columns = pd.Index(list(result.columns))
    return result
