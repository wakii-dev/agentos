"""``derive_column`` operation — add/overwrite computed columns from safe exprs.

The đối-soát (reconciliation) blocker the live dry-run exposed: after an
outer-join the value columns are SUFFIXED (``Tien_x`` / ``Tien_y``), so a
đối-soát needs a DERIVE step (``CL = Tien_x - Tien_y``) BEFORE the filter — and
the original op vocabulary could not express a parameterised "add a computed
column". The generic ``transform`` op has a ``derive`` RULE, but the intake
``derive`` verb maps to its OWN run-time op (this one) so a column derivation is a
first-class, one-clear-node step the builder can parameterise end-to-end.

Parameters::

    {
      "derivations": [                          # (alias: "rules")
        {"as": <new_col_name>, "expr": "Tien_x - Tien_y"},
        ...
      ]
    }

Each ``expr`` is evaluated by the hardened, sandboxed expression engine
(``services/runtime/specs/expr_engine.py`` — simpleeval-backed, NEVER python
``eval``/``exec``) once per row, with that row's columns bound as names. The
result is written into the named column (added, or OVERWRITING an existing one of
the same name). Derivations apply in DECLARED ORDER, so a later derivation may
reference a column an earlier one produced.

A derivation may instead be ``{"op": "replace_by_table", "as", "column", "table", "from",
"to"}`` — rewrite the phrases of a text column from a reference table of pairs (spec
hr-12-bhxh-decrease-resigned R-17; rules + fail-loud cases in ``_replace_by_table``).

An ``expr`` may carry the ``expr:`` prefix the rest of the spec vocabulary uses
(``"expr: Tien_x - Tien_y"``) or be the bare expression — both are accepted, the
prefix is stripped before evaluation.

Determinism: the engine exposes no clock / no randomness; the per-row evaluation
order follows the input row order and the derivation order follows the declared
list — same input ⇒ same output frame, row order included.

Fail-closed (raises :class:`OperationError`, never silently coerces / drops):

- a non-DataFrame input;
- missing / non-list ``derivations`` (and no ``rules`` alias), or an empty list
  (nothing to compute);
- a derivation that is not an object, or is missing ``as`` / ``expr`` (or has a
  non-string / empty one);
- a duplicate ``as`` within the SAME op (the second would silently shadow the
  first — a malformed derivation);
- an ``as`` that collides with a ``group_key`` declared in params (a derived
  column overwriting a grouping key would corrupt a downstream group-by);
- a bad expression (syntax / security / limit) — the precise engine error is
  surfaced;
- an expression that references a column ABSENT from the input frame — reported
  with the exact undefined name (never a silent NaN column).
"""

from __future__ import annotations

import ast
from copy import deepcopy

import pandas as pd
from simpleeval import NameNotDefined

from services.runtime.specs.expr_engine import ExprError, ExprSecurityError, check_expr
from .base import OpContext, OperationError, register
from ._numeric import to_numeric_locale
from ._predicate import MAX_PREDICATE_ROWS, _cell, strip_expr_prefix


#: Vectorised arithmetic ops the structured-derive fast path supports. div ('/') is
#: deliberately EXCLUDED — divide-by-zero semantics differ from the per-row path, so a
#: division derivation stays on the (capped) per-row engine.
_VEC_ARITH = {"+", "-", "*"}


def _column_ref(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
            and node.value.id == "col" and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)):
        return node.slice.value
    return None


def _literal_mapping(node: ast.AST) -> dict | None:
    if not isinstance(node, ast.Dict):
        return None
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        return None
    return value if isinstance(value, dict) else None


def _infer_lookup_vec(expr: str) -> dict | None:
    """Compile closed literal lookup expressions without exposing pandas to the sandbox."""
    try:
        node = ast.parse(strip_expr_prefix(expr), mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(node, ast.Call) or node.keywords:
        return None
    column: str | None = None
    mapping: dict | None = None
    default = None
    if isinstance(node.func, ast.Attribute) and node.func.attr == "map" and len(node.args) == 1:
        column = _column_ref(node.func.value)
        mapping = _literal_mapping(node.args[0])
    elif (isinstance(node.func, ast.Attribute) and node.func.attr == "get"
          and 1 <= len(node.args) <= 2):
        mapping = _literal_mapping(node.func.value)
        column = _column_ref(node.args[0])
        if len(node.args) == 2:
            try:
                default = ast.literal_eval(node.args[1])
            except (ValueError, TypeError, SyntaxError):
                return None
    if column and mapping is not None:
        return {"op": "lookup", "column": column, "mapping": mapping, "default": default}
    return None


def _params_with_inferred_vecs(params: dict) -> dict:
    """Add safe lookup descriptors without mutating the persisted/user-owned spec."""
    out = deepcopy(params)
    for key in _LIST_KEYS:
        derivations = out.get(key)
        if not isinstance(derivations, list):
            continue
        for derivation in derivations:
            if not isinstance(derivation, dict) or isinstance(derivation.get("_vec"), dict):
                continue
            expr = derivation.get("expr")
            inferred = _infer_lookup_vec(expr) if isinstance(expr, str) else None
            if inferred is not None:
                derivation["_vec"] = inferred
        break
    return out


def _vectorised_arith(df: pd.DataFrame, vec: dict, out_name: str) -> pd.Series:
    """Compute a structured add/sub/mul derivation VECTORISED (no per-row loop, no cap).

    Both operands are coerced locale-aware (thousand-separated strings → numbers); a
    blank/null/non-numeric cell becomes 0.0, matching the per-row ``num()`` fallback so the
    vectorised and per-row paths agree row-for-row. A referenced column ABSENT from the frame
    fails closed with the same precise error shape as the per-row path.
    """
    op = str(vec.get("op") or "")
    left, right = str(vec.get("left") or ""), str(vec.get("right") or "")
    if op not in _VEC_ARITH or not left or not right:
        raise OperationError(
            f"derivation {out_name!r} has an un-vectorisable arithmetic descriptor {vec!r}",
            kind="derive_column",
        )
    missing = [c for c in (left, right) if c not in df.columns]
    if missing:
        raise OperationError(
            f"derivation {out_name!r} references absent column(s) {missing} "
            f"(available columns: {list(df.columns)})",
            kind="derive_column",
        )
    lhs = to_numeric_locale(df[left]).fillna(0.0)
    rhs = to_numeric_locale(df[right]).fillna(0.0)
    if op == "+":
        return lhs + rhs
    if op == "-":
        return lhs - rhs
    return lhs * rhs  # "*"


def _vectorised_lookup(df: pd.DataFrame, vec: dict, out_name: str) -> pd.Series:
    column, mapping = str(vec.get("column") or ""), vec.get("mapping")
    if not column or not isinstance(mapping, dict):
        raise OperationError(f"derivation {out_name!r} has an invalid lookup descriptor",
                             kind="derive_column")
    if column not in df.columns:
        raise OperationError(
            f"derivation {out_name!r} references absent column {column!r} "
            f"(available columns: {list(df.columns)})", kind="derive_column")
    default = vec.get("default")
    result = df[column].map(mapping)
    if default is not None:
        result = result.where(result.notna(), default)
    non_null = [v for v in mapping.values() if v is not None]
    if non_null and all(isinstance(v, str) for v in non_null) and (
            default is None or isinstance(default, str)):
        result = result.astype("string")
    return result


class _ProbeCols(dict):
    """The ``col`` dict used ONLY by the empty-frame / zero-row PROBE.

    A derivation that reaches a column via ``col['Header']`` must fail-CLOSED on a
    MISSING column exactly like a bare ``Header`` name does — but a plain ``dict``
    raises ``KeyError``, which the engine classifies as a benign per-row logic error
    (the ``except ExprError: pass`` soft branch), so a typo'd / absent ``col[...]``
    column would slip through the probe and silently emit an empty derived column on a
    zero-row frame. Raising :class:`simpleeval.NameNotDefined` instead routes a missing
    key down the engine's name-not-defined path → ``ExprSecurityError`` → the probe's
    hard-raise branch, so ``col['Nope']`` and bare ``Nope`` report the SAME precise
    error. Used for the probe only; per-row uses a plain dict of the present columns."""

    def __missing__(self, key: object):  # noqa: D105
        raise NameNotDefined(str(key), f"col[{key!r}]")

#: Accepted param keys for the derivation list, in precedence order. ``derivations``
#: is the canonical name; ``rules`` is the documented alias (the FE/intake picker may
#: emit either). Only ONE may be present (a frame carrying both is ambiguous).
_LIST_KEYS = ("derivations", "rules")


def _require_derivations(params: dict) -> list:
    """Return the non-empty derivation list, fail-closed on a missing/ambiguous one."""
    present = [k for k in _LIST_KEYS if k in params]
    if len(present) > 1:
        raise OperationError(
            f"derive_column accepts exactly one of {list(_LIST_KEYS)}, got {present}",
            kind="derive_column",
        )
    key = present[0] if present else _LIST_KEYS[0]
    value = params.get(key)
    if not isinstance(value, list):
        raise OperationError(
            f"derive_column requires a list {key!r}, got {type(value).__name__}",
            kind="derive_column",
        )
    if not value:
        raise OperationError(
            "derive_column needs at least one derivation", kind="derive_column"
        )
    return value


def _build_plan(params: dict) -> "tuple[list[tuple[str, str, dict | None]], set[str]]":
    """Validate the derivation params and return ``(plan, group_keys)`` where each plan
    entry is ``(out_name, expr_body, vec_or_None)``. The SINGLE validation+planning path
    shared by the materialized op (``execute``) and the CHUNKED driver (``_chunked_ops``),
    so both fail-closed identically. Fail-closed (raises :class:`OperationError`)."""
    derivations = _require_derivations(params)

    # Reject up front a derived name that would clobber a declared group key — a
    # downstream group-by on that key would then group on the DERIVED value, not the
    # original key. ``group_key`` is optional context the builder may pass through.
    group_keys = params.get("group_key") or params.get("group_by") or []
    if not isinstance(group_keys, (list, tuple)):
        group_keys = [group_keys]
    group_keys = {str(k) for k in group_keys if isinstance(k, str) and k}

    # Validate every derivation spec BEFORE mutating, so a malformed op never leaves
    # the frame half-derived. ``seen`` guards against a duplicate ``as`` in this op.
    plan: list[tuple[str, str, dict | None]] = []
    seen: set[str] = set()
    for spec in derivations:
        if not isinstance(spec, dict):
            raise OperationError(
                f"derivation must be an object, got {type(spec).__name__}",
                kind="derive_column",
            )
        out_name = spec.get("as")
        expr = spec.get("expr")
        if not isinstance(out_name, str) or not out_name:
            raise OperationError(
                "derivation needs a non-empty string 'as'", kind="derive_column"
            )
        if "op" in spec:  # a structured derivation (no expression)
            planned = _structured_derivation(spec, out_name)
        elif not isinstance(expr, str) or not expr.strip():
            raise OperationError(
                f"derivation {out_name!r} needs a non-empty string 'expr'",
                kind="derive_column",
            )
        else:
            planned = None
        if out_name in seen:
            raise OperationError(
                f"duplicate derivation output name {out_name!r}", kind="derive_column"
            )
        if out_name in group_keys:
            raise OperationError(
                f"derivation output name {out_name!r} collides with a group key",
                kind="derive_column",
            )
        if planned is not None:
            seen.add(out_name)
            plan.append((out_name, "", planned))
            continue
        vec = spec.get("_vec") if isinstance(spec.get("_vec"), dict) else None
        body = strip_expr_prefix(expr)
        try:
            # A recognised structured lookup is compiled to the audited vector path and
            # never scalar-evaluated; keep syntax/security validation but allow its legacy
            # .map/.get spelling for backward compatibility.
            check_expr(body, strict_vocabulary=vec is None)
        except ExprError as exc:
            raise OperationError(
                f"derivation {out_name!r} expr {body!r} failed validation: {exc}",
                kind="derive_column",
            ) from exc
        seen.add(out_name)
        # ``_vec`` (optional): the structured-arithmetic fast-path descriptor the intake
        # composer attaches for add/sub/mul derivations ({op, left, right}). When present
        # the op computes the column VECTORISED (no per-row loop, no MAX_PREDICATE_ROWS cap)
        # — the twin of the structured-filter vectorisation. Absent → the per-row expr path.
        plan.append((out_name, body, vec))
    return plan, group_keys


def _structured_derivation(spec: dict, out_name: str) -> dict:
    """The planned descriptor of a ``{"op": ...}`` derivation (fail-closed)."""
    from . import _replace_by_table

    if spec.get("op") != _replace_by_table.OP:
        raise OperationError(f"derivation {out_name!r} has unknown op {spec.get('op')!r} "
                             f"(known: {[_replace_by_table.OP]})", kind="derive_column")
    return _replace_by_table.validate_spec(spec, out_name)


def _apply_plan(
    data: pd.DataFrame, plan: "list[tuple[str, str, dict | None]]", ctx: OpContext
) -> pd.DataFrame:
    """Apply a validated derivation ``plan`` to ``data`` (a COPY) — the per-frame core
    shared by ``execute`` and the chunked driver (called once per row-group batch). Each
    derivation is row-independent (vectorised ``_vec`` arithmetic, or a per-row expr), so
    applying it per batch yields the SAME column as applying it to the whole frame."""
    out = data.copy()

    for out_name, body, vec in plan:
        if vec is not None:
            # Vectorised structured arithmetic (add/sub/mul) — no per-row loop, no cap. Both
            # operands are coerced locale-aware (thousand-separated strings → numbers) and a
            # blank/null/non-numeric cell → 0.0, matching the per-row ``num()`` fallback so the
            # two paths agree row-for-row. A referenced column ABSENT from the frame fails
            # closed with the same precise error as the per-row path.
            if vec.get("op") == "lookup":
                out[out_name] = _vectorised_lookup(out, vec, out_name)
            elif vec.get("op") == "replace_by_table":
                from . import _replace_by_table

                out[out_name] = _replace_by_table.apply(out, vec, out_name, ctx)
            else:
                out[out_name] = _vectorised_arith(out, vec, out_name)
            continue

        # Bind the CURRENT columns each derivation (so a later expr can reference a
        # column an earlier one added). NaN/NaT → None via ``_cell`` so an expr can
        # write the natural ``col == null`` and arithmetic on a null is well-defined.
        columns = list(out.columns)

        # Fail-OPEN guard: with ZERO rows the per-row loop below never runs, so a
        # derivation referencing a column ABSENT from the frame would slip through and
        # silently emit an empty derived column (an outer-join CAN legitimately yield
        # 0 rows). Probe every expression ONCE against a context binding the present
        # columns to null, regardless of row count — so a missing column raises the
        # SAME precise error on an empty frame as on a populated one. The probe uses
        # the identical engine path (no second code path); its result is discarded.
        # The probe context MUST mirror the per-row context exactly — including the
        # ``col`` dict alias — or an expr that reaches a spaced/Vietnamese header via
        # ``col['Ký hiệu HĐ']`` would fail the probe with a spurious "col not defined"
        # and abort the whole op (the no-typing builder's headline spaced-column case).
        # A frame with NO column and no row (an upstream list that came back ``[]``: no
        # shape at all, e.g. a project whose roles the reader may not see) has nothing to
        # check a column name against — every derivation of zero rows is zero cells, the
        # same per-row parity the row filters keep (``_conditions_vectorised``).
        untyped_empty = not columns and out.empty
        probe_row = {name: None for name in columns}
        probe_ctx = {**probe_row, "col": _ProbeCols(probe_row)}
        try:
            if not untyped_empty:
                ctx.expr.evaluate(body, probe_ctx)
        except ExprSecurityError as exc:
            raise OperationError(
                f"derivation {out_name!r} expr {body!r} failed: {exc} "
                f"(available columns: {columns})",
                kind="derive_column",
            ) from exc
        except ExprError:
            # A type/logic error against the all-null probe (e.g. ``None - None``) is
            # NOT an authoring error — real rows may carry valid values. Defer to the
            # per-row evaluation, which reports a genuine bad-row failure precisely.
            pass

        # Null degrades PER ROW BY CONSTRUCTION (spec R-5 / clause 2.6): every operator and
        # every null-consuming scalar builtin (abs/round/int/float/len) + all dt_* helpers
        # propagate ``None``, so a valid null in ANY referenced column yields a null cell for
        # that row WITHOUT raising. There is therefore no null-degrade catch here and NO
        # "none"-substring heuristic (R-5): any ExprError that DOES reach the handler below is
        # a genuine authoring/data error (bad cast, div-by-zero, absent column) and fails loud.
        values = []
        for row in out.itertuples(index=False, name=None):
            row_map = {col: _cell(val) for col, val in zip(columns, row)}
            # Also expose the row as a ``col`` dict so an expression can reach a column
            # whose header is NOT a bare identifier (spaces / Vietnamese: ``"Ký hiệu HĐ"``)
            # via ``col['Ký hiệu HĐ']`` — bare names keep working for identifier-safe headers.
            context = {**row_map, "col": row_map}
            try:
                values.append(ctx.expr.evaluate(body, context))
            except ExprSecurityError as exc:
                # An UNDEFINED name (a referenced column not in the frame) surfaces
                # from the engine as a security/whitelist error. Re-message it with
                # the precise expression + the available columns so the author sees
                # exactly which column is missing — never a silent NaN column.
                raise OperationError(
                    f"derivation {out_name!r} expr {body!r} failed: {exc} "
                    f"(available columns: {columns})",
                    kind="derive_column",
                ) from exc
            except ExprError as exc:
                # Fail loud — a null would have propagated to None by construction (above),
                # so reaching here means a genuine authoring/data error, never a valid null.
                raise OperationError(
                    f"derivation {out_name!r} expr {body!r} failed: {exc}",
                    kind="derive_column",
                ) from exc
        out[out_name] = values
    return out


@register("derive_column")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    # Chunked fast-path: a LARGE spilled Parquet TableRef whose derivations are ALL
    # vectorised (``_vec`` add/sub/mul → deterministic float64, stable schema) is derived
    # in row-group batches and re-spilled to a TableRef — the full frame is never
    # materialized. A per-row-expr derivation is NOT chunked (its inferred output dtype
    # could drift between batches): fall back to the materialized path (which also bounds
    # per-row work via MAX_PREDICATE_ROWS).
    from services.runtime.perf import table_io

    params = _params_with_inferred_vecs(params)

    if table_io.is_chunkable_ref(data):
        from . import _chunked_ops
        if _chunked_ops.derive_is_chunkable(params):
            chunked = _chunked_ops.chunked_derive(params, data, ctx)
            if chunked is not None:
                return chunked
        data = table_io.resolve_ref_full(data)  # fall back to materialized

    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"derive_column expects a DataFrame, got {type(data).__name__}",
            kind="derive_column",
        )

    plan, _group_keys = _build_plan(params)

    # Boundary date parse (spec derive-date-format R-8): a free expression computes with
    # time via the ``dt_*`` primitives, which only accept a REAL moment. Any column a
    # ``dt_*`` call reads is parsed ONCE here — vectorised, with the format the USER
    # declared in ``column_formats`` — before a single row is evaluated. A real Excel date
    # column is already ``datetime64`` and is left untouched (R-6); a TEXT column with no
    # declared format REFUSES loudly (R-7) instead of being guessed. This does NOT change
    # the large-file policy: the derivation stays on whichever path it was already on (R-3).
    from ._derive_dates import prepare_date_columns

    expr_bodies = [body for _, body, _ in plan if body]
    eval_frame, prepared = prepare_date_columns(
        data, expr_bodies, params.get("column_formats"), return_prepared=True
    )

    # Per-row evaluation is bounded (a giant frame must not become an unbounded Python
    # loop) — mirrors the predicate engine's MAX_PREDICATE_ROWS guard. The cap applies ONLY
    # to derivations on the per-row expr path; a structured-arithmetic derivation (``_vec``)
    # is computed VECTORISED below and runs on any frame size (the 1M-row gross-margin case).
    has_perrow = any(vec is None for _, _, vec in plan)
    if has_perrow and len(eval_frame) > MAX_PREDICATE_ROWS:
        raise OperationError(
            f"derive_column over {len(eval_frame)} rows exceeds MAX_PREDICATE_ROWS "
            f"({MAX_PREDICATE_ROWS}); pre-filter or split",
            kind="derive_column",
        )

    # Work on a COPY — never mutate the caller's frame (deterministic, no aliasing). Compute
    # against the parsed ``eval_frame`` so the ``dt_*`` primitives see real moments.
    from ._run_zone import bind_run_zone  # run-scoped ``run_zone`` (#2047)

    ctx = bind_run_zone(ctx, expr_bodies, data.columns, "derive_column")
    result = _apply_plan(eval_frame, plan, ctx)

    # spec derive-date-format R-8 (fidelity): the boundary parse turns a referenced TEXT date
    # column into ``datetime64`` FOR EVALUATION ONLY. It must NOT leak into the output — a
    # derive ADDS a computed column, it must not silently change the representation of a
    # column it merely READS (else "31/07/2026 21:35:59" exports as "2026-07-31T21:35:59").
    # Restore the ORIGINAL values for every referenced date column that the user did NOT
    # explicitly target as an output. A real Excel-date column (R-6) was already datetime64 in
    # ``data`` so restoring is a no-op; an explicit ``as`` overwrite is respected (not restored).
    derived_names = {out_name for out_name, _, _ in plan}
    for col in prepared:
        if col in data.columns and col not in derived_names and col in result.columns:
            result[col] = data[col].to_numpy()
    from services.runtime.reconciliation.provenance import derive_lineage
    return derive_lineage(data, result)
