"""``transform`` operation — ordered row/column rules (spec R-03).

Rule types: ``drop_rows`` / ``keep_rows`` (a row filter — EITHER a legacy ``expr``
``predicate`` string OR a structured ``conditions[]`` + ``match`` the executor evaluates
natively via the shared composer, Q3 Depth-2), ``rename`` (column
map), ``cast`` (typed coercion incl. dated parsing), ``derive`` (new column from
an expr), ``fill`` (null fill), ``dedupe``, ``normalize`` (no-expression column
cleanup — the messy-Excel-export fixes: strip the Excel TEXT-guard apostrophe,
reformat a date to ``dd/MM/yyyy``, trim, upper/lower, strip leading zeros, keep
alnum), ``select`` (keep / rename / order a column subset — spec teach-compose-v2
R-2), ``sort`` (stable multi-key row sort — spec hr-16 G-3, ``_sort_rows.py``), ``explode``
(one row per element of a list column — spec ams-inc-08-1-aegis AD-54, ``_explode_rows.py``),
``window`` (rows around the rows a row filter matches, + flag / row-number columns — spec
ams-inc-15-1-aegis R-10, ``_window_rows.py``). Rules apply in declared order.

``run_date`` (spec teach-compose-v2 R-2): a ``predicate`` / ``derive`` expression may name
the run's calendar date. It is taken ONLY from the run's frozen parameter clock
(``run_inputs[_param_clock]`` = ``{at, tz}``, ``run_param_check.clock_of``) — the local
date of ``at`` in ``tz``, as a naive midnight ``datetime`` (the ``coerce_scalar`` moment
convention) — so every row, chunk, retry and re-run of one run sees the same date. No
clock ⇒ fail-loud (never the wall clock); a frame column literally named ``run_date``
keeps the bare name (pre-R-2 meaning; v2 risk ledgered).
"""

from __future__ import annotations

import ast
import dataclasses
import datetime as _dt
import re
from zoneinfo import ZoneInfo

import pandas as pd

from services.runtime.specs.expr_engine import RUN_DATE, ExprError
from .base import OpContext, OperationError, register
from ._conditions_vectorised import ConditionError, conditions_mask
from ._numeric import to_numeric_locale
from ._predicate import row_mask, strip_expr_prefix
from ._sort_rows import sort_rows
from ._explode_rows import explode_rows
from ._window_rows import window_rows
from ._run_zone import bind_run_zone
from services.runtime.reconciliation.provenance import derive_lineage, select_lineage


#: User-facing date-format token → strftime directive. Replaced longest-first so
#: ``yyyy`` wins over ``yy``. ``MM``/``mm`` are case-distinct (month vs minute), so a
#: case-SENSITIVE replace is required — do NOT lower-case the format string.
_DATE_FMT_TOKENS: tuple[tuple[str, str], ...] = (
    ("yyyy", "%Y"), ("yy", "%y"), ("MM", "%m"), ("dd", "%d"),
    ("HH", "%H"), ("mm", "%M"), ("ss", "%S"),
)


def _to_strftime(fmt: str | None) -> str:
    """Translate a friendly date format (``dd/MM/yyyy``) to a Python strftime pattern
    (``%d/%m/%Y``). Defaults to ``dd/MM/yyyy`` (the đối-soát output convention)."""
    out = (fmt or "dd/MM/yyyy").strip() or "dd/MM/yyyy"
    for tok, directive in _DATE_FMT_TOKENS:
        out = out.replace(tok, directive)
    return out


#: One full calendar date inside a cell: ``yyyy-M-d`` (ISO / ``str(Timestamp)``) or
#: day-first ``d/M/yyyy``, each with an optional ``H:mm[:ss]`` time. Digits must not
#: continue on either side, so ``T3`` / ``2026`` / ``12345`` never qualify.
_DATE_TOKEN = re.compile(
    r"(?<!\d)(?:(?P<iy>\d{4})[-/.](?P<im>\d{1,2})[-/.](?P<id>\d{1,2})"
    r"|(?P<dd>\d{1,2})[-/.](?P<dm>\d{1,2})[-/.](?P<dy>\d{4}))"
    r"(?:[ T]+(?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?)?(?!\d)"
)


def _single_date_token(value: str) -> "_dt.datetime | None":
    """The moment named by the ONE date token in ``value`` — ``None`` when there is no
    token, more than one (ambiguous), or it is not a real calendar date (31/02)."""
    hits = list(_DATE_TOKEN.finditer(str(value)))
    if len(hits) != 1:
        return None
    g = hits[0].groupdict()
    year, month, day = (g["iy"], g["im"], g["id"]) if g["iy"] else (g["dy"], g["dm"], g["dd"])
    try:
        return _dt.datetime(int(year), int(month), int(day),
                            int(g["H"] or 0), int(g["M"] or 0), int(g["S"] or 0))
    except ValueError:
        return None


def _normalize_series(
    s: pd.Series, ops: list, date_format: str | None, field: str | None = None,
) -> pd.Series:
    """Apply a sequence of no-expression cleanups to a column (the ``normalize`` rule).

    Each op is a cheap, reversible value-format fix the real exports need — mirrors the
    join-key normalize vocabulary (``strip_apostrophe`` / ``strip`` / ``upper`` /
    ``alnum`` / ``lstrip_zeros``) plus ``lower`` and ``date``. ``date`` strips the Excel
    apostrophe, parses day-first (``17/05/2026 08:00:38``), then reformats to
    ``date_format`` (default ``dd/MM/yyyy``) — and PRESERVES the cleaned original where a
    value cannot be parsed, so a stray non-date never becomes a silent blank."""
    from ._key_normalize import series_text

    text = series_text(s)
    for op in ops:
        o = str(op).strip().lower()
        if o in ("strip_apostrophe", "apostrophe"):
            text = text.str.replace(r"^\s*'+", "", regex=True).str.strip()
        elif o in ("trim", "strip", "whitespace"):
            text = text.str.strip()
        elif o == "upper":
            text = text.str.upper()
        elif o == "lower":
            text = text.str.lower()
        elif o in ("lstrip_zeros", "strip_zeros"):
            text = text.str.lstrip("0")
        elif o == "alnum":
            text = text.str.replace(r"[^A-Za-z0-9]", "", regex=True)
        elif o in ("date", "datetime"):
            cleaned = text.str.replace(r"^\s*'+", "", regex=True).str.strip()
            # Deterministic: a value is a date only when it holds EXACTLY ONE full date
            # token (d/M/yyyy — day-first — or yyyy-M-d, optional time). No dateutil
            # guessing: ``format="mixed"`` turned a weekday label "T3" into a date, and a
            # different one per pandas major. The token is also what makes a flattened
            # 2-row pivot header ("T3 01/09/2026") usable after unpivot.
            unique = cleaned.dropna().unique()
            moments = {v: _single_date_token(v) for v in unique}
            parsed = pd.to_datetime(cleaned.map(moments), errors="coerce")
            attempted = cleaned.notna() & (cleaned != "")
            if bool(attempted.any()) and not bool((parsed.notna() & attempted).any()):
                sample = ", ".join(repr(v) for v in list(cleaned[attempted].unique())[:3])
                raise OperationError(
                    f"chuẩn hoá ngày{f' cột {field!r}' if field else ''}: không giá trị nào "
                    f"là ngày đầy đủ (ví dụ: {sample}). Kiểm tra lại cột được chọn, hoặc dòng "
                    f"tiêu đề của tệp.", kind="transform",
                )
            formatted = parsed.dt.strftime(_to_strftime(date_format))
            # Keep the cleaned original where the parse failed (NaT) — never silently
            # blank a value the user did not intend to drop.
            text = formatted.astype("string").where(parsed.notna(), cleaned)
        else:
            raise OperationError(f"unknown normalize op {op!r}", kind="transform")
    return text


def _cast_series(s: pd.Series, to_type: str, fmt: str | None) -> pd.Series:
    t = (to_type or "").strip().lower()
    if t.startswith("decimal") or t in ("float", "number", "double"):
        # Force float64: a float cast must ALWAYS yield a float dtype. Bare
        # ``to_numeric_locale`` returns whatever pandas infers — and pandas 3.0 infers
        # nullable ``Int64`` for whole-number strings ("100" → Int64, not float64),
        # which silently changes a "price" column's dtype (breaks is_float_dtype
        # consumers + downstream float math). Version-agnostic: on pandas 2.x this is a
        # no-op float→float, on 3.0 it collapses the Int64 inference back to float64.
        return to_numeric_locale(s).astype("float64")
    if t in ("int", "integer", "bigint"):
        return to_numeric_locale(s).astype("Int64")
    if t in ("date", "datetime", "timestamp"):
        return pd.to_datetime(s, format=fmt, errors="coerce")
    if t in ("string", "str", "text"):
        return s.astype("string")
    if t in ("bool", "boolean"):
        return s.astype("boolean")
    raise OperationError(f"unsupported cast to_type {to_type!r}", kind="transform")


def _rule_expr(rule: dict) -> str:
    """The expression body a rule evaluates (``predicate`` / ``derive`` value), else ''."""
    if rule.get("type") in ("drop_rows", "keep_rows", "window") and not rule.get("conditions"):
        raw = rule.get("predicate")
    elif rule.get("type") == "derive":
        raw = rule.get("value")
    else:
        return ""
    return strip_expr_prefix(raw) if isinstance(raw, str) else ""


def _uses_run_date(body: str) -> bool:
    """True when ``body`` names :data:`RUN_DATE` as a bare name. Unparseable ⇒ False: the
    evaluator itself reports the syntax error, named."""
    try:
        tree = ast.parse(body, mode="eval")
    except SyntaxError:
        return False
    return any(isinstance(n, ast.Name) and n.id == RUN_DATE for n in ast.walk(tree))


def _bind_run_date(rule: dict, df: pd.DataFrame, ctx: OpContext) -> OpContext:
    """``ctx`` whose engine binds :data:`RUN_DATE` from the run's frozen clock — only when
    ``rule`` names it as a bare name AND the frame has no column of that name; a missing /
    malformed clock then fails the rule, named. A frame column ``run_date`` keeps its
    pre-R-2 meaning (a bare name is the row's column — MR !25 default-safety: a rule that
    ran before ``run_date`` existed runs the same)."""
    if RUN_DATE in df.columns or not _uses_run_date(_rule_expr(rule)):
        return ctx
    from services.runtime.run_param_check import PARAM_CLOCK_KEY, ParamClockInvalid, clock_of

    try:
        at, zone = clock_of(ctx.extra.get("run_inputs"))
    except ParamClockInvalid as exc:
        raise OperationError(f"run_date: {exc}", kind="transform") from exc
    if at is None:
        raise OperationError(
            f"run_date needs the run's frozen clock ({PARAM_CLOCK_KEY}) and this run has "
            "none — start the run through a run door that stamps it", kind="transform",
        )
    local = at.astimezone(ZoneInfo(zone))
    day = _dt.datetime(local.year, local.month, local.day)
    return dataclasses.replace(ctx, expr=ctx.expr.with_names({RUN_DATE: day}))


def _select(df: pd.DataFrame, rule: dict) -> pd.DataFrame:
    """``select``: keep ONLY the listed columns, in the listed order, each optionally
    renamed (``{"field": <source>, "as": <new name>}``). Fail-closed on an absent source
    column (named) and on a duplicate output name — never a silent drop or collision."""
    entries = rule.get("columns")
    if not isinstance(entries, list) or not entries:
        raise OperationError("select rule needs a non-empty columns list", kind="transform")
    sources: list = []
    names: list = []
    for entry in entries:
        if isinstance(entry, str) and entry:
            src, name = entry, entry
        elif isinstance(entry, dict) and isinstance(entry.get("field"), str) and entry["field"]:
            src = entry["field"]
            name = entry.get("as") or src
        else:
            raise OperationError(
                f"select column entry {entry!r} must be a column name or {{field, as}}",
                kind="transform",
            )
        sources.append(src)
        names.append(str(name))
    nested = {c: _nested_source(df, c) for c in sources if c not in df.columns}
    missing = [c for c, head in nested.items() if head is None]
    if missing:
        raise OperationError(
            f"select columns absent: {missing}; available: {list(df.columns)}", kind="transform"
        )
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise OperationError(f"select produces duplicate column name(s) {dupes}", kind="transform")
    out = pd.DataFrame({name: (_nested_values(df, src, nested[src]) if src in nested
                               else df[src]) for src, name in zip(sources, names)},
                       index=df.index)
    return derive_lineage(df, out)


def _nested_source(df: pd.DataFrame, source: str) -> str | None:
    """S2c: the column a DOTTED select source starts with (``bhxh.insurance_no`` → the
    object column ``bhxh``; longest column-name prefix wins), else ``None``."""
    parts = source.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        head = ".".join(parts[:cut])
        if head in df.columns:
            return head
    return None


def _nested_values(df: pd.DataFrame, source: str, head: str) -> pd.Series:
    """The field at ``source``'s path inside each row's object in column ``head`` (the ONE
    ref path walk, ``refs.walk_path``). An empty cell or an absent field is empty (an
    OPTIONAL nested field); a non-object cell fails loud — never a silent ``None``."""
    from services.runtime.refs import walk_path

    rest = source[len(head) + 1:].split(".")
    out = []
    for i, cell in enumerate(df[head].tolist()):
        if cell is None or (isinstance(cell, float) and cell != cell):
            out.append(None)
            continue
        if not isinstance(cell, dict):
            raise OperationError(
                f"select {source!r}: row {i} column {head!r} is a {type(cell).__name__}, "
                "not an object — cannot read a nested field", kind="transform")
        out.append(walk_path(cell, rest))
    return pd.Series(out, index=df.index, dtype=object)  # values as read (no int→float)


def _row_filter_mask(df: pd.DataFrame, rule: dict, ctx: OpContext, rtype: str) -> pd.Series:
    """The boolean row mask of a row-filter rule (``keep_rows`` / ``drop_rows`` / ``window``)."""
    # Depth-2 (Q3): a row-filter rule carries EITHER structured ``conditions`` (the
    # canonical stored representation the executor evaluates directly) OR a legacy
    # ``predicate`` string (raw/expert mode). Conditions take precedence; the
    # predicate path is byte-for-byte UNCHANGED (backward-compat for every existing
    # spec + golden). The composed expr for ``conditions`` is derived HERE at eval
    # time and never persisted — no lossy compose-then-store artifact.
    conditions = rule.get("conditions")
    predicate = rule.get("predicate")
    if isinstance(conditions, list) and conditions:
        # Structured conditions (no-expression filter builder) → VECTORISED mask: a
        # closed op vocabulary, so the boolean mask is built with pandas directly — no
        # per-row Python loop, no MAX_PREDICATE_ROWS cap. A 1M-row đối-soát report
        # filters in ms instead of blowing the predicate guard, and the result is
        # row-for-row identical to the per-row path (test_conditions_vectorised_parity).
        try:
            mask = conditions_mask(df, conditions, str(rule.get("match") or "all"))
        except ConditionError as exc:
            if "un-buildable" in str(exc):
                raise OperationError(
                    f"{rtype} conditions are empty or un-buildable — each needs a "
                    "column + op (and a value for contains/not_contains/startswith/in)",
                    kind="transform",
                ) from exc
            raise OperationError(f"conditions failed: {exc}", kind="transform") from exc
    elif predicate:
        try:
            mask = row_mask(df, predicate, ctx.expr)
        except ExprError as exc:
            raise OperationError(f"predicate failed: {exc}", kind="transform") from exc
    else:
        raise OperationError(
            f"{rtype} rule missing predicate or conditions", kind="transform"
        )
    return mask


def _apply_rule(df: pd.DataFrame, rule: dict, ctx: OpContext) -> pd.DataFrame:
    rtype = rule.get("type")
    ctx = _bind_run_date(rule, df, ctx)
    ctx = bind_run_zone(ctx, [_rule_expr(rule)], df.columns, "transform")
    if rtype in ("drop_rows", "keep_rows"):
        mask = _row_filter_mask(df, rule, ctx, rtype)
        keep = ~mask if rtype == "drop_rows" else mask
        selected = select_lineage(df, df[keep])
        return selected.reset_index(drop=True)

    if rtype == "rename":
        mapping = rule.get("map") or {}
        # Fail-closed on a rename that would collapse two columns into one name
        # (pandas would silently create duplicate-named columns, corrupting every
        # later df[name] / cast / dedupe). Detect by simulating the final names.
        present = [m for m in mapping if m in df.columns]
        final_names = [mapping.get(c, c) for c in df.columns]
        if len(set(final_names)) != len(final_names):
            dupes = sorted({n for n in final_names if final_names.count(n) > 1})
            raise OperationError(
                f"rename produces duplicate column name(s) {dupes}; "
                f"map={ {k: mapping[k] for k in present} }",
                kind="transform",
            )
        return derive_lineage(df, df.rename(columns=mapping))

    if rtype == "cast":
        field = rule.get("field")
        if field not in df.columns:
            raise OperationError(f"cast target column {field!r} absent", kind="transform")
        out = df.copy()
        out[field] = _cast_series(out[field], rule.get("to_type", ""), rule.get("format"))
        return derive_lineage(df, out)

    if rtype == "derive":
        field = rule.get("field")
        body = strip_expr_prefix(rule.get("value", ""))
        if not field or not body:
            raise OperationError("derive rule needs field + value", kind="transform")
        out = df.copy()
        columns = list(out.columns)
        try:
            values = []
            for row in out.itertuples(index=False, name=None):
                # Bare names bound to the raw cells, as before R-2 (MR !25 default-safety:
                # a derive that ran before keeps its exact values). ``col`` is ADDED — a
                # ``col`` dict so a header with spaces/diacritics is addressable
                # (``_conditions.col_ref``) — unless the frame has a column named ``col``.
                row_map = dict(zip(columns, row))
                values.append(ctx.expr.evaluate(
                    body, row_map if "col" in row_map else {**row_map, "col": row_map}))
        except ExprError as exc:
            raise OperationError(f"derive expr failed: {exc}", kind="transform") from exc
        out[field] = values
        return derive_lineage(df, out)

    if rtype == "normalize":
        field = rule.get("field")
        if field not in df.columns:
            raise OperationError(f"normalize target column {field!r} absent", kind="transform")
        ops = rule.get("ops") or []
        if not ops:
            raise OperationError("normalize rule needs at least one op", kind="transform")
        out = df.copy()
        # In-place by default; an explicit ``as`` writes the cleaned values to a new
        # column (leaving the source intact) — the intake/advanced authoring shape.
        target = rule.get("as") or field
        out[target] = _normalize_series(
            out[field], list(ops), rule.get("date_format"), field=str(field),
        )
        return out

    if rtype == "fill":
        field = rule.get("field")
        if field not in df.columns:
            raise OperationError(f"fill target column {field!r} absent", kind="transform")
        out = df.copy()
        out[field] = out[field].fillna(rule.get("value"))
        return derive_lineage(df, out)

    if rtype == "dedupe":
        subset = rule.get("key")
        # Fail-closed with a clean diagnostic when a key column is absent — mirrors
        # merge's dedupe_key check, instead of leaking a raw pandas KeyError.
        if subset:
            missing = [k for k in subset if k not in df.columns]
            if missing:
                raise OperationError(f"dedupe key columns absent: {missing}", kind="transform")
        keep = "first" if rule.get("strategy", "keep_first") != "keep_last" else "last"
        selected = select_lineage(df, df.drop_duplicates(subset=subset, keep=keep))
        return selected.reset_index(drop=True)

    if rtype == "select":
        return _select(df, rule)

    if rtype == "sort":
        return sort_rows(df, rule)

    if rtype == "explode":
        return explode_rows(df, rule)

    if rtype == "window":
        return window_rows(df, rule, _row_filter_mask(df, rule, ctx, rtype))

    raise OperationError(f"unknown transform rule type {rtype!r}", kind="transform")


@register("transform")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    # Chunked fast-path: a LARGE spilled Parquet TableRef whose rules are ALL row-wise
    # and schema-stable (keep_rows/drop_rows/rename/cast/fill/normalize — NOT dedupe,
    # which needs the whole frame, and NOT a per-row derive whose dtype could drift) is
    # streamed in row-group batches and re-spilled to a TableRef — the full frame is
    # never materialized. Anything else falls back to the materialized path.
    from services.runtime.perf import table_io

    if table_io.is_chunkable_ref(data):
        from . import _chunked_ops
        if _chunked_ops.transform_is_chunkable(params):
            chunked = _chunked_ops.chunked_transform(params, data, ctx)
            if chunked is not None:
                return chunked
        data = table_io.resolve_ref_full(data)  # fall back to materialized

    if not isinstance(data, pd.DataFrame):
        raise OperationError(f"transform expects a DataFrame, got {type(data).__name__}", kind="transform")
    rules = params.get("rules") or []
    result = data
    for rule in rules:
        result = _apply_rule(result, rule, ctx)
    return result
