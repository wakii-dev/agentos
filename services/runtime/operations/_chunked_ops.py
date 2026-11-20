"""Chunked (row-group) op drivers — process a LARGE spilled Parquet ``TableRef`` without
materializing the full frame at ANY step.

When an op's input is a large Parquet ``TableRef`` (``table_io.is_chunkable_ref``), the
op dispatches here instead of resolving the whole frame:

  * :func:`chunked_transform` (row-wise rules) and :func:`chunked_derive` (vectorised
    ``_vec`` derivations) read one row-group batch, apply the SAME per-frame op logic the
    materialized path uses (``transform._apply_rule`` / ``derive_column._apply_plan`` —
    DRY, so the result is row-for-row identical), and STREAM the batch to an output
    Parquet (``table_io.ParquetStreamWriter``) → a new ``TableRef``.

  * :func:`chunked_aggregate` reads batches, accumulates per-group PARTIALS
    (sum/count/min/max, and mean as sum+count), then COMBINES the partials with a final
    groupby that mirrors the materialized aggregate's output exactly (column order, sort,
    dtypes) — bounding peak memory to ~one batch + the (small) per-group state.

Peak memory is ~one batch + a writer/aggregate-state, independent of total rows. The
INPUT and OUTPUT are both columnar Parquet with a fixed schema, so each batch's dtypes
equal a whole-file read — the chunked result equals the materialized result (PARITY),
modulo floating-point summation ORDER for float sum/mean (associativity).

Non-chunkable shapes return ``None`` (or are rejected by the ``*_is_chunkable`` gate) so
the op falls back to the materialized path — never a regression. This module is imported
LAZILY by the ops (only when a chunkable ref appears), so its top-level imports of the
op helpers are cycle-free (the operations package is already fully loaded by then).

GENERIC: no column names, no use-case markers.
"""
from __future__ import annotations

from typing import Any

from services.runtime.perf import table_io

from ._numeric import to_numeric_locale
from .aggregate import _NUMERIC_FUNCS, _plan_aggregate
from .base import OpContext
from .derive_column import _apply_plan, _build_plan
from .transform import _apply_rule

#: transform rules whose output schema is STABLE per batch (so chunking keeps a fixed
#: Parquet schema). ``dedupe`` needs the WHOLE frame (cross-batch duplicates); a per-row
#: ``derive`` rule's inferred dtype could drift between batches — both fall back.
_CHUNKABLE_TRANSFORM_RULES = frozenset(
    {"keep_rows", "drop_rows", "rename", "cast", "fill", "normalize"}
)

#: aggregate funcs that DECOMPOSE into associative per-group partials. nunique (needs a
#: global distinct set) and first/last (whole-frame order) fall back to materialized.
_CHUNKABLE_AGG_FUNCS = frozenset({"sum", "count", "min", "max", "mean"})

_TMP_PREFIX = "__cagg_num__"


# ── spill target (run/step scope for the chunked output ref) ──────────────────

def _spill_target(ctx: OpContext) -> "tuple[str | None, str | None, str]":
    """``(run_id, step_id, op_id)`` for the chunked output spill key, from the
    interpreter-seeded ctx. ``step_id`` falls back to the op id so a direct/unit call
    still scopes a valid ``runs/<run>/spill/<step>/`` key."""
    extra = ctx.extra or {}
    op_id = str(extra.get("_current_op_id") or "op")
    run_id = extra.get("run_id")
    step_id = extra.get("step_id") or op_id
    return run_id, step_id, op_id


# ── chunkability gates (params-only; no data read) ────────────────────────────

def transform_is_chunkable(params: dict) -> bool:
    rules = params.get("rules") or []
    if not rules:
        return False
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("type") not in _CHUNKABLE_TRANSFORM_RULES:
            return False
    return True


def derive_is_chunkable(params: dict) -> bool:
    derivs = None
    for key in ("derivations", "rules"):
        if key in params:
            derivs = params.get(key)
            break
    if not isinstance(derivs, list) or not derivs:
        return False
    # ALL derivations must be the vectorised structured-arithmetic form (``_vec``):
    # deterministic float64 output → stable Parquet schema across batches. A per-row
    # expr derivation's inferred dtype could drift, so it stays materialized.
    return all(isinstance(d, dict) and isinstance(d.get("_vec"), dict) for d in derivs)


def aggregate_is_chunkable(params: dict) -> bool:
    aggs = params.get("aggregations")
    if not isinstance(aggs, list) or not aggs or params.get("sort_groups", True) is False:
        return False
    for spec in aggs:
        if not isinstance(spec, dict) or spec.get("func") not in _CHUNKABLE_AGG_FUNCS:
            return False
    return True


# ── streaming row-wise drivers (filter / derive) → output TableRef ────────────

def _stream_rowwise(ref: dict, ctx: OpContext, apply_fn, name_suffix: str) -> "dict | None":
    """Shared streaming core for the row-wise ops: lock the output schema from a 0-row
    probe of ``apply_fn`` on the first batch, then apply ``apply_fn`` to every row-group
    batch and stream the result to an output Parquet ``TableRef``. Returns ``None`` to
    signal "cannot chunk here" (no spill scope / empty input) so the op materializes."""
    run_id, step_id, op_id = _spill_target(ctx)
    if not run_id or not step_id:
        return None  # no run/step scope to spill under → materialize fallback
    if table_io.ref_row_count(ref) == 0:
        return None  # empty input → cheap to materialize (and preserves columns there)

    writer = None
    try:
        for batch in table_io.iter_ref_batches(ref, batch_rows=table_io.chunk_rows()):
            if writer is None:
                # Lock the output schema from the op applied to a 0-ROW slice of the real
                # first batch (real input dtypes) — so an all-filtered-out batch still
                # writes the right typed columns, and the schema never drifts.
                schema = table_io.arrow_schema_of(apply_fn(batch.head(0)))
                writer = table_io.ParquetStreamWriter(
                    run_id=run_id, step_id=step_id, name=f"{op_id}{name_suffix}", schema=schema)
            writer.write(apply_fn(batch))
        if writer is None:
            return None  # no batches materialized (defensive) → fallback
        return writer.finalize()
    except Exception:
        if writer is not None:
            writer.abort()
        raise


def chunked_transform(params: dict, ref: dict, ctx: OpContext) -> "dict | None":
    """Stream a transform (row-wise rules) over a Parquet ref → output ref. Reuses
    ``transform._apply_rule`` per batch (DRY → parity)."""
    rules = params.get("rules") or []

    def _apply(frame):
        result = frame
        for rule in rules:
            result = _apply_rule(result, rule, ctx)
        return result

    return _stream_rowwise(ref, ctx, _apply, "_t")


def chunked_derive(params: dict, ref: dict, ctx: OpContext) -> "dict | None":
    """Stream a vectorised derive over a Parquet ref → output ref. Reuses
    ``derive_column._build_plan`` + ``_apply_plan`` per batch (DRY → parity). The plan is
    validated once up front (a malformed spec raises HERE, before materializing)."""
    plan, _group_keys = _build_plan(params)  # validates; all entries are ``_vec``

    # _vec arithmetic columns MUST be float64 in the chunked path. Per-chunk dtype
    # inference yields int64 for an all-whole chunk; the output Parquet schema is then
    # locked int64 (from the 0-row probe / first batch), so a LATER chunk carrying a
    # decimal (e.g. 3532.81) raises "Float value … truncated converting to int64". The
    # materialized path is float64 for any column that carries a decimal anywhere, so
    # float64 is the parity dtype — pin it deterministically across every batch.
    _derived_cols = [
        d.get("as") for d in (params.get("derivations") or [])
        if d.get("as") and (d.get("_vec") or {}).get("op") in ("+", "-", "*")
    ]

    def _apply(frame):
        out = _apply_plan(frame, plan, ctx)
        for _col in _derived_cols:
            if _col in out.columns:
                out[_col] = out[_col].astype("float64")
        return out

    return _stream_rowwise(ref, ctx, _apply, "_d")


# ── chunked aggregate (decompose → per-group partials → combine) ──────────────

def _build_partial_plan(
    named_aggs: "list[tuple[str, str, str]]", coerce_map: "dict[str, bool]"
) -> "tuple[list[tuple[str, str, str, str]], list[tuple[str, str, Any]]]":
    """Decompose each ``(out, field, func)`` into per-batch PARTIALS + a COMBINE func +
    a finalizer:

      * sum/min/max → one partial (same func; combine sum/min/max).
      * count       → one partial count(field); combine SUM (sum of per-batch counts).
      * mean        → two partials sum + count of the (coerced) field; combine sum both;
                       finalize ``out = sum/count`` (the only non-associative func, made
                       associative by carrying sum & count separately).

    ``parts`` = ``(partial_col, source_field, batch_func, combine_func)``;
    ``finals`` = ``(out, "pass"|"mean", partial_col | (sum_col, count_col))``. A numeric
    func's source is the coerced temp column when ``coerce_map[field]`` (locale numbers),
    else the raw field; count always uses the raw field (counts non-null)."""
    parts: list[tuple[str, str, str, str]] = []
    finals: list[tuple[str, str, Any]] = []
    for out, field, func in named_aggs:
        num_src = (_TMP_PREFIX + field) if (func in _NUMERIC_FUNCS and coerce_map.get(field)) else field
        if func == "sum":
            parts.append((out, num_src, "sum", "sum"))
            finals.append((out, "pass", out))
        elif func == "min":
            parts.append((out, num_src, "min", "min"))
            finals.append((out, "pass", out))
        elif func == "max":
            parts.append((out, num_src, "max", "max"))
            finals.append((out, "pass", out))
        elif func == "count":
            parts.append((out, field, "count", "sum"))
            finals.append((out, "pass", out))
        elif func == "mean":
            s_col, c_col = f"{out}{_TMP_PREFIX}s", f"{out}{_TMP_PREFIX}c"
            parts.append((s_col, num_src, "sum", "sum"))
            parts.append((c_col, num_src, "count", "sum"))  # count of NON-NULL coerced
            finals.append((out, "mean", (s_col, c_col)))
    return parts, finals


def _partial_aggregate(
    batch, group_by: "list[str]", parts: "list[tuple[str, str, str, str]]",
    coerce_map: "dict[str, bool]",
):
    """One batch → its per-group partial aggregates (or a single-row partial for a global
    aggregation). Locale-coerces the fields that need it into throwaway temp columns
    (matching the materialized gap-C handling)."""
    import pandas as pd

    work = batch
    for field, needs in coerce_map.items():
        if needs:
            if work is batch:
                work = batch.copy()
            work[_TMP_PREFIX + field] = to_numeric_locale(batch[field])

    if not group_by:
        row = {pcol: work[src].agg(bf) for pcol, src, bf, _cf in parts}
        return pd.DataFrame([row], columns=[pcol for pcol, _s, _b, _c in parts])

    agg_kwargs = {pcol: pd.NamedAgg(column=src, aggfunc=bf) for pcol, src, bf, _cf in parts}
    return (
        work.groupby(group_by, as_index=False, sort=False, dropna=False)
        .agg(**agg_kwargs)
        .reset_index(drop=True)
    )


def _combine_partials(
    combined, group_by: "list[str]", parts: "list[tuple[str, str, str, str]]",
    finals: "list[tuple[str, str, Any]]", named_aggs: "list[tuple[str, str, str]]",
):
    """Combine the accumulated partials into the FINAL aggregate, mirroring the
    materialized aggregate's output exactly (group keys + declared agg order, sorted
    group keys, dropna=False)."""
    import numpy as np
    import pandas as pd

    out_names = [o for o, _f, _fn in named_aggs]

    if not group_by:
        agg = {pcol: combined[pcol].agg(cf) for pcol, _s, _b, cf in parts}
        row: dict[str, Any] = {}
        for out, kind, ref_ in finals:
            if kind == "pass":
                row[out] = agg[ref_]
            else:  # mean = sum / count (NaN when no non-null values, matching pandas mean)
                s_col, c_col = ref_
                cnt = agg[c_col]
                row[out] = (agg[s_col] / cnt) if cnt else float("nan")
        return pd.DataFrame([row], columns=out_names)

    combine_kwargs = {pcol: pd.NamedAgg(column=pcol, aggfunc=cf) for pcol, _s, _b, cf in parts}
    g = (
        combined.groupby(group_by, as_index=False, sort=True, dropna=False)
        .agg(**combine_kwargs)
        .reset_index(drop=True)
    )
    for out, kind, ref_ in finals:
        if kind == "mean":
            s_col, c_col = ref_
            with np.errstate(invalid="ignore", divide="ignore"):
                mean = g[s_col] / g[c_col]
            # NaN where the group had NO non-null values — matches groupby.mean().
            g[out] = mean.where(g[c_col] > 0)
    return g[group_by + out_names].reset_index(drop=True)


def chunked_aggregate(params: dict, ref: dict, ctx: OpContext) -> "Any | None":
    """Aggregate a Parquet ref in row-group batches → a small result DataFrame.

    Returns ``None`` to fall back to the materialized path when: there is no row-group
    streaming benefit (0-row input), or a numeric-func field is GENUINELY non-numeric
    (the materialized path keeps it raw for lexicographic min/max — an edge the chunked
    decomposition does not replicate). Validation (``_plan_aggregate``) runs against the
    ref's declared columns, so an absent group key / field fails-closed WITHOUT a read."""
    import pandas as pd

    columns = list(ref.get("columns") or [])
    group_by, named_aggs = _plan_aggregate(params, columns)
    if table_io.ref_row_count(ref) == 0:
        return None  # empty → materialize (cheap) so _aggregate_frame yields exact parity

    numeric_fields = {f for _o, f, fn in named_aggs if fn in _NUMERIC_FUNCS}
    coerce_map: "dict[str, bool] | None" = None
    parts = finals = None
    partial_frames: list = []

    for batch in table_io.iter_ref_batches(ref, batch_rows=table_io.chunk_rows()):
        if coerce_map is None:
            coerce_map = {}
            for f in numeric_fields:
                if pd.api.types.is_numeric_dtype(batch[f]):
                    coerce_map[f] = False  # already numeric → raw (matches materialized)
                elif to_numeric_locale(batch[f]).notna().any():
                    coerce_map[f] = True   # locale-string numbers → coerce per batch
                else:
                    # Genuinely non-numeric (e.g. a date/text column under min/max): the
                    # materialized path keeps it RAW (lexicographic). Not replicated here
                    # → fall back so parity holds exactly.
                    return None
            parts, finals = _build_partial_plan(named_aggs, coerce_map)
        partial_frames.append(_partial_aggregate(batch, group_by, parts, coerce_map))

    if not partial_frames or parts is None:
        return None
    combined = pd.concat(partial_frames, ignore_index=True)
    return _combine_partials(combined, group_by, parts, finals, named_aggs)


__all__ = [
    "transform_is_chunkable",
    "derive_is_chunkable",
    "aggregate_is_chunkable",
    "chunked_transform",
    "chunked_derive",
    "chunked_aggregate",
]
