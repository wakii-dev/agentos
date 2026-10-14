"""Acceptance-criteria evaluation (agent-fidelity spec, R-07).

After the interpreter produces an agent's output tables, the trial asserts the
``acceptance_criteria[]`` — the contract that traces back to BR-*/DP-*. This is
what turns "the spec ran" into "the spec ran AND produced the right thing", and
it is what makes a pre-activation trial meaningful instead of a false green.

Two kinds of check:

- ``output_schema`` — structural: every declared output table must have the
  columns in its declared ``schema`` with a compatible dtype family.
- everything else (``no_nulls`` / ``invariant`` / ``row_count`` / ``value_range``
  / ``custom``) — an ``expr:`` predicate evaluated by the hardened expr engine,
  with the output tables' COLUMNS bound as bare names (pandas Series) plus a small
  set of pure aggregate helpers (``nulls`` / ``max_count`` / ``n_unique`` / …).

Table-qualified references in a predicate (``cqt_clean.txn_id``) are rewritten to
the bare column name (``txn_id``) before evaluation — the engine forbids
arbitrary attribute access, so columns are bound flat and helpers return scalars
(no ``count_by(x).max()`` attribute chains).

A criterion with no machine-checkable form (free-text ``custom``) is reported as
*advisory* (``passed=None``) — never silently counted as a pass.
"""

from __future__ import annotations

import io
import tokenize
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .expr_engine import ExprEngine, ExprError

_EXPR_PREFIX = "expr:"

#: Criterion kinds that MUST be machine-verified. If one of these carries no
#: ``expr:`` predicate (and isn't an ``output_schema``), it is reported as
#: *violated* (unverifiable) — never silently downgraded to advisory, so an
#: author/generator cannot dodge a real check by dropping the ``expr:`` prefix.
_MACHINE_CHECKABLE_KINDS = frozenset(
    {"no_nulls", "invariant", "row_count", "value_range"}
)

#: Separator for a table-qualified column bound as a single flat name
#: (``cqt_clean.txn_id`` -> ``cqt_clean__txn_id``). Chosen so it can never
#: collide with a real qualified ref and never starts with ``_`` (the expr
#: engine rejects underscore-prefixed names).
_QUAL_SEP = "__"


def _series(x: Any) -> pd.Series:
    if isinstance(x, pd.Series):
        return x
    return pd.Series(x)


#: Pure, deterministic aggregate helpers usable inside acceptance predicates.
#: Each takes a column (Series) and returns a plain Python scalar.
ACCEPTANCE_HELPERS = {
    "nulls": lambda s: int(_series(s).isna().sum()),
    "max_count": lambda s: int(_series(s).value_counts().max()) if len(_series(s)) else 0,
    "n_unique": lambda s: int(_series(s).nunique(dropna=True)),
    "n_rows": lambda s: int(len(_series(s))),
    "min_val": lambda s: _scalar(_series(s).min()),
    "max_val": lambda s: _scalar(_series(s).max()),
    "sum_val": lambda s: _scalar(_series(s).sum()),
    "mean_val": lambda s: _scalar(_series(s).mean()),
    "count": lambda s: int(_series(s).notna().sum()),
}


def _scalar(v: Any) -> Any:
    item = getattr(v, "item", None)
    if callable(item):
        try:
            return item()
        except (ValueError, TypeError):
            return v
    return v


@dataclass
class CriterionResult:
    id: str
    kind: str
    passed: bool | None  # True=met, False=violated, None=advisory (not machine-checked)
    detail: str = ""


@dataclass
class AcceptanceReport:
    results: list[CriterionResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True iff no criterion is violated (advisory criteria don't block)."""
        return all(r.passed is not False for r in self.results)

    @property
    def summary(self) -> str:
        met = sum(1 for r in self.results if r.passed is True)
        failed = [r.id for r in self.results if r.passed is False]
        adv = sum(1 for r in self.results if r.passed is None)
        parts = [f"{met}/{len(self.results)} acceptance criteria met"]
        if failed:
            parts.append(f"FAILED: {', '.join(failed)}")
        if adv:
            parts.append(f"{adv} advisory")
        return "; ".join(parts)


def _frame_of(value: Any) -> pd.DataFrame | None:
    if isinstance(value, pd.DataFrame):
        return value
    frame = getattr(value, "frame", None)  # ReportArtifact
    if isinstance(frame, pd.DataFrame):
        return frame
    return None


def _dtype_ok(series: pd.Series, declared: str) -> bool:
    t = (declared or "").strip().lower()
    if t.startswith("decimal") or t in ("float", "number", "double", "int", "integer", "bigint"):
        return pd.api.types.is_numeric_dtype(series)
    if t in ("date", "datetime", "timestamp"):
        return pd.api.types.is_datetime64_any_dtype(series)
    if t in ("string", "str", "text"):
        return pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series)
    if t in ("bool", "boolean"):
        return pd.api.types.is_bool_dtype(series)
    return True  # unknown declared type — don't fail the schema on it


def _check_output_schema(spec: dict, outputs: dict[str, Any]) -> tuple[bool | None, str]:
    declared_with_schema = [o for o in spec.get("outputs", []) if o.get("schema")]
    if not declared_with_schema:
        return None, "no declared output schema to check"
    problems: list[str] = []
    for decl in declared_with_schema:
        name = decl["name"]
        frame = _frame_of(outputs.get(name))
        if frame is None:
            problems.append(f"output {name!r} not produced (or not a table)")
            continue
        for col, decl_type in decl["schema"].items():
            if col not in frame.columns:
                problems.append(f"{name}.{col} missing")
            elif not _dtype_ok(frame[col], decl_type):
                problems.append(f"{name}.{col} dtype {frame[col].dtype} != {decl_type}")
    if problems:
        return False, "; ".join(problems)
    return True, "all declared output schemas match"


def _bind_columns(outputs: dict[str, Any]) -> dict[str, pd.Series]:
    """Bind output columns under two name forms so a predicate can address them.

    For every output table we bind:

    - the **table-qualified** name ``<table>__<col>`` (e.g. ``cqt_clean__txn_id``)
      — unambiguous, one Series per (table, col), never lost to a clash; and
    - the **bare** column name ``<col>`` — convenience for single-output specs.

    A table-qualified reference in the predicate (``cqt_clean.txn_id``) is
    rewritten to the qualified name (``cqt_clean__txn_id``) by
    :func:`_rewrite_table_qualifiers`, so it always resolves to *that table's*
    column. Bare names keep "last table wins" semantics, but that path is only
    reached when the author wrote a bare (deliberately un-disambiguated) name.
    """
    names: dict[str, pd.Series] = {}
    for table_name, value in outputs.items():
        frame = _frame_of(value)
        if frame is None:
            continue
        for col in frame.columns:
            col_key = str(col)
            names[col_key] = frame[col]  # bare (last table wins)
            if table_name:
                names[f"{table_name}{_QUAL_SEP}{col_key}"] = frame[col]  # qualified
    return names


def _rewrite_table_qualifiers(expr: str, output_names: list[str]) -> str:
    """Rewrite ``<table>.<col>`` -> ``<table>__<col>`` for declared output tables.

    Token-aware (uses :mod:`tokenize`) so it only rewrites real ``NAME '.' NAME``
    sequences and NEVER touches the inside of a string literal — a blind regex
    would corrupt e.g. ``tag == 'cqt_clean.batch1'`` into ``tag == 'batch1'`` and
    silently change the predicate's meaning (a false-green vector). Only the
    *first* component is checked against the declared output names, so an
    attribute-looking access on a column (``col.str.len()``) is left intact for
    the engine to accept/reject under its own attribute whitelist.
    """
    targets = {n for n in output_names if n}
    if not targets:
        return expr
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(expr).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # Untokenizable — leave untouched; the engine will reject it cleanly.
        return expr

    out: list[tuple[int, str]] = []  # (token_type, string)
    i = 0
    n = len(toks)
    while i < n:
        t = toks[i]
        if (
            t.type == tokenize.NAME
            and t.string in targets
            and i + 2 < n
            and toks[i + 1].type == tokenize.OP
            and toks[i + 1].string == "."
            and toks[i + 2].type == tokenize.NAME
        ):
            out.append((tokenize.NAME, f"{t.string}{_QUAL_SEP}{toks[i + 2].string}"))
            i += 3
            continue
        out.append((t.type, t.string))
        i += 1

    try:
        return tokenize.untokenize(out)
    except (ValueError, tokenize.TokenError):
        return expr


def evaluate_acceptance(
    spec: dict,
    outputs: dict[str, Any],
    expr_engine: ExprEngine | None = None,
) -> AcceptanceReport:
    """Evaluate every acceptance criterion against the produced outputs."""
    engine = ExprEngine(extra_functions=ACCEPTANCE_HELPERS) if expr_engine is None else _with_helpers(expr_engine)
    column_ctx = _bind_columns(outputs)
    output_names = [o.get("name") for o in spec.get("outputs", []) if o.get("name")]

    report = AcceptanceReport()
    for crit in spec.get("acceptance_criteria", []) or []:
        cid = crit.get("id", "?")
        kind = crit.get("kind", "custom")
        expect = (crit.get("expect") or "").strip()

        if kind == "output_schema":
            passed, detail = _check_output_schema(spec, outputs)
            report.results.append(CriterionResult(cid, kind, passed, detail))
            continue

        if not expect.startswith(_EXPR_PREFIX):
            if kind in _MACHINE_CHECKABLE_KINDS:
                # A check that CLAIMS to be machine-checkable but supplies no
                # expr: predicate is unverifiable — fail it, don't wave it
                # through as advisory (would let an author dodge a real check).
                report.results.append(
                    CriterionResult(
                        cid,
                        kind,
                        False,
                        f"{kind} criterion has no expr: predicate — unverifiable",
                    )
                )
            else:
                report.results.append(
                    CriterionResult(cid, kind, None, "no expr: predicate — advisory, not machine-checked")
                )
            continue

        body = _rewrite_table_qualifiers(expect[len(_EXPR_PREFIX):].strip(), output_names)
        try:
            ok = bool(engine.evaluate_bool(body, column_ctx))
            report.results.append(
                CriterionResult(cid, kind, ok, "met" if ok else f"predicate false: {body}")
            )
        except ExprError as exc:
            report.results.append(CriterionResult(cid, kind, False, f"predicate error: {exc}"))

    return report


def _with_helpers(engine: ExprEngine) -> ExprEngine:
    """Return an engine that has the acceptance helpers, reusing the given one's
    config where possible. Simplest safe path: a fresh engine with the helpers."""
    return ExprEngine(extra_functions=ACCEPTANCE_HELPERS)


__all__ = [
    "ACCEPTANCE_HELPERS",
    "CriterionResult",
    "AcceptanceReport",
    "evaluate_acceptance",
]
