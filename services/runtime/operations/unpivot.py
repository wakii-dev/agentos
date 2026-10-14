"""``unpivot`` operation — wide-to-long reshape (pandas ``melt``), the inverse of ``pivot``.

The generic capability the đối-soát vocabulary lacked: turn a WIDE table whose columns
carry values-in-headers (e.g. a weekly shift schedule with columns ``Mã NV | Thứ 2 …
| Thứ 3 … | … | CN …``) into a LONG frame ``id_vars + var_name + value_name``, so every
subsequent op (``transform`` / ``derive_column`` / ``report``) — all of which work
row-wise on flat columns — can process each value uniformly. Without this, a user
whose input arrives wide either hand-authors N ``derive_column`` steps per column (a
per-case chain that drifts week-to-week when headers change) or asks for a per-use-case
composer (a `§architecture-conformance` §2 violation). ``unpivot`` is the generic answer.

Parameters::

    {
      "id_vars":     [col, ...],    # columns to KEEP as identifiers (the pivot's
                                    # left edge — e.g. "Mã NV").
      "value_vars":  [col, ...],    # columns to UNPIVOT. Omitted / null → every column
                                    # NOT in id_vars, preserving the frame's column order.
      "var_name":    <str>,         # output column carrying the ORIGINAL column name
                                    # (default "variable").
      "value_name":  <str>,         # output column carrying the cell VALUE
                                    # (default "value").
      "dropna":      <bool>,        # drop rows whose value is NaN (default true — a
                                    # blank cell in the wide export usually means "no
                                    # value for that variable"). Empty-string / other
                                    # tokens ("Off", "N/A") are user-domain filters —
                                    # do them in a follow-up ``transform.drop_rows``.
    }

Determinism (the spec forbids randomness / wall-clock, requires stable row + column
order): ``value_vars`` order is preserved (the caller's "column order" IS the intended
authoring order — Thứ 2 → Chủ nhật, or Jan → Dec — so we do NOT sort it); for each
input row we emit output rows in ``value_vars`` order; the row index is reset to a plain
RangeIndex. Same input ⇒ byte-identical output.

Fail-closed (raises :class:`OperationError`, never silently coerces / drops):

- non-DataFrame input;
- ``id_vars`` / ``value_vars`` not a list (when present); a non-string / empty-string /
  duplicate entry; a REQUIRED ``id_vars`` present but EMPTY (an identifier-less melt would
  fold every column and destroy row identity — mirrors the schema's ``minItems: 1``);
- an ``id_vars`` or ``value_vars`` column absent from the frame;
- an ``id_vars`` column also listed in ``value_vars`` (ambiguous role — a column cannot
  be both an identifier AND a value cell);
- ``var_name`` / ``value_name`` collides with an ``id_vars`` name (would silently
  overwrite an identifier column in the output);
- ``value_vars`` omitted AND every column belongs to ``id_vars`` (no values to melt →
  empty pivot has no shape, mirrors ``pivot``'s empty-shape guard).
"""

from __future__ import annotations

import pandas as pd

from .base import OpContext, OperationError, register


def _require_str_list(value, *, label: str, required: bool) -> list[str] | None:
    """Return a validated non-empty ``list[str]`` (or ``None`` when ``required`` is False
    and the param is missing/None). Fail-closed on wrong type / empty entry / duplicates."""
    if value is None:
        if required:
            raise OperationError(f"unpivot {label!r} is required", kind="unpivot")
        return None
    if not isinstance(value, list):
        raise OperationError(
            f"unpivot requires a list {label!r}, got {type(value).__name__}",
            kind="unpivot",
        )
    if required and not value:
        # A REQUIRED list present-but-EMPTY is fail-closed: an ``id_vars=[]`` would make
        # pandas.melt fold EVERY column into var/value (no identifier survives), silently
        # destroying row identity. The schema (``minItems: 1``) + ``validate_agent_spec``
        # guard the build/run path; this guards the OP itself so a direct ``execute()``
        # (a future lane / test / hand-authored spec) can never slip an identifier-less
        # melt through — the op contract now matches ``params_unpivot.id_vars.minItems``.
        raise OperationError(f"unpivot {label!r} must be a non-empty list", kind="unpivot")
    bad = [k for k in value if not isinstance(k, str) or not k]
    if bad:
        raise OperationError(
            f"unpivot {label!r} keys must be non-empty strings, got {bad!r}",
            kind="unpivot",
        )
    if len(set(value)) != len(value):
        raise OperationError(
            f"duplicate unpivot {label!r} keys: {value!r}", kind="unpivot"
        )
    return list(value)


def _require_str(value, *, label: str, default: str) -> str:
    """Return ``value`` as a non-empty string (falling back to ``default`` when absent).

    Fail-closed on a non-string or explicit empty-string value — an empty column name
    would produce an anonymous column that every downstream ``rename`` / ``report`` /
    ``derive`` reference-by-name step could not address."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise OperationError(
            f"unpivot {label!r} must be a string, got {type(value).__name__}",
            kind="unpivot",
        )
    if not value:
        raise OperationError(f"unpivot {label!r} must be a non-empty string", kind="unpivot")
    return value


@register("unpivot")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"unpivot expects a DataFrame, got {type(data).__name__}", kind="unpivot"
        )

    id_vars = _require_str_list(params.get("id_vars"), label="id_vars", required=True) or []
    value_vars = _require_str_list(params.get("value_vars"), label="value_vars", required=False)
    var_name = _require_str(params.get("var_name"), label="var_name", default="variable")
    value_name = _require_str(params.get("value_name"), label="value_name", default="value")
    dropna_param = params.get("dropna", True)
    if not isinstance(dropna_param, bool):
        raise OperationError(
            f"unpivot 'dropna' must be a bool, got {type(dropna_param).__name__}",
            kind="unpivot",
        )

    cols = list(data.columns)
    # id_vars presence gate — every declared identifier must exist on the frame; a
    # missing one would otherwise slip through and pandas.melt would emit a KeyError we
    # cannot re-message with the same precision the rest of the op vocabulary uses.
    missing_id = [c for c in id_vars if c not in cols]
    if missing_id:
        raise OperationError(f"unpivot id_vars columns absent: {missing_id}", kind="unpivot")

    if value_vars is None:
        # Default: every column NOT in id_vars, preserving the frame's declared column
        # order (the intended authoring order — e.g. Thứ 2 → Chủ nhật in a weekly schedule).
        value_vars = [c for c in cols if c not in set(id_vars)]
    else:
        missing_val = [c for c in value_vars if c not in cols]
        if missing_val:
            raise OperationError(
                f"unpivot value_vars columns absent: {missing_val}", kind="unpivot"
            )

    # A column may belong to exactly ONE role (identifier XOR value). The same field
    # in two roles is ambiguous — the same cell would appear as both an id and a value
    # in the output, corrupting later joins.
    overlap = sorted(set(id_vars) & set(value_vars))
    if overlap:
        raise OperationError(
            f"unpivot column(s) {overlap} listed in both id_vars and value_vars",
            kind="unpivot",
        )

    if not value_vars:
        # Nothing to melt — an unpivot without values has no shape (mirrors pivot's
        # "empty pivot has no shape" guard). Fail-closed rather than emit a 0-row frame.
        raise OperationError(
            "unpivot has no columns to melt (value_vars is empty and every column is an id_var)",
            kind="unpivot",
        )

    # var_name / value_name must NOT collide with an id_var, or the pandas.melt result
    # would carry TWO columns with the same name and every downstream df[name] access
    # would silently pick one and corrupt the frame.
    id_set = set(id_vars)
    if var_name in id_set:
        raise OperationError(
            f"unpivot var_name {var_name!r} collides with an id_var", kind="unpivot"
        )
    if value_name in id_set:
        raise OperationError(
            f"unpivot value_name {value_name!r} collides with an id_var", kind="unpivot"
        )
    if var_name == value_name:
        raise OperationError(
            f"unpivot var_name and value_name must differ (both {var_name!r})",
            kind="unpivot",
        )

    try:
        melted = pd.melt(
            data,
            id_vars=id_vars,
            value_vars=value_vars,
            var_name=var_name,
            value_name=value_name,
        )
    except (KeyError, ValueError, TypeError) as exc:
        # Any pandas-side surprise (e.g. a mixed-type value_var it cannot align) is
        # surfaced as a precise fail-closed error, never a crash escaping the op.
        raise OperationError(f"melt failed: {exc}", kind="unpivot") from exc

    if dropna_param:
        # Drop rows whose value cell is NaN — the common "blank cell = no value" meaning
        # in a wide Excel export. Empty-string / other domain tokens ("Off", "N/A") are
        # NOT dropped here — that is a user-domain filter for a follow-up
        # ``transform.drop_rows`` step, so this op stays generic (a "drop Off" clause
        # inside unpivot would leak use-case vocabulary into the reshape primitive).
        melted = melted[melted[value_name].notna()]

    return melted.reset_index(drop=True)
