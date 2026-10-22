"""A rule taught in words, checked and dry-run on the sample file (spec
``teach-recorded-workflow-e2e`` R-9, Q6).

Harness mapping (rules §0): **Validation** — reliability comes from this deterministic
check, never from the prompt that produced the op. A rule the person states ("bỏ hoá đơn
huỷ") is ONE operation the assistant proposes; before the person is asked to confirm it:

1. the op is a single-table rule kind (:data:`RULE_KINDS`) and passes the ONE skill-spec
   validator (``specs.validator.validate_skill_spec`` — the same gate the Đặc tả form
   and ``edit_skill_operations`` use);
2. every column it reads exists in the sample (``intake_column_check.referenced_columns``,
   the complete column-reference parser);
3. it RUNS on the sample through the real operation registry (``operations.get``), the
   result is non-empty and the rule changes something;
4. the person sees rows before / after and up to :data:`AFFECTED_ROWS` affected rows.

Any failure is a named reason (:data:`REASONS`) the assistant turns into ONE question —
never a silently "repaired" op. Pure apart from running the op on an in-memory frame;
nothing here is specific to any business process.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

#: Rule kinds that act on ONE table (fan-in rules — merge / reconcile — are structure,
#: proposed by the composer, not taught sentence by sentence).
RULE_KINDS: frozenset[str] = frozenset({"transform", "derive_column", "aggregate"})
#: How many affected rows the person is shown.
AFFECTED_ROWS = 3
#: Longest cell text shown back (a dry-run preview, not an export).
_CELL_CHARS = 80
_INPUT = "input_data"
REASONS: tuple[str, ...] = (
    "kind_unsupported", "op_invalid", "column_missing", "op_failed", "result_empty",
    "no_effect")


@dataclass
class RuleCheck:
    """Outcome of one rule check. ``ok`` ⇔ ``reason is None``."""

    ok: bool
    reason: str | None = None
    detail: str = ""
    rows_before: int = 0
    rows_after: int | None = None
    affected: list[dict[str, str]] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "reason": self.reason, "detail": self.detail,
                "rows_before": self.rows_before, "rows_after": self.rows_after,
                "affected_rows": self.affected, "missing_columns": self.missing_columns}


def _fail(reason: str, detail: str, frame: pd.DataFrame, **kw: Any) -> RuleCheck:
    return RuleCheck(ok=False, reason=reason, detail=detail[:300], rows_before=len(frame), **kw)


def _spec_errors(op: dict[str, Any]) -> list[str]:
    from services.runtime.specs.validator import validate_skill_spec

    from ._skill_factory import NO_CODE_GEN

    probe = {**op, "input_ref": _INPUT}
    probe.setdefault("id", "op_rule")
    spec = {"skill_id": "rule_check", "name": "rule_check", "skill_type": "transform",
            "mission": "rule check", "inputs": [{"name": _INPUT, "type": "table",
                                                 "source": "skill"}],
            "outputs": [{"name": "rule_out", "type": "table"}], "operations": [probe],
            "acceptance_criteria": [], "code_gen": dict(NO_CODE_GEN), "version": 1}
    result = validate_skill_spec(spec)
    return [] if result.ok else [str(e) for e in result.errors]


def _run(op: dict[str, Any], frame: pd.DataFrame) -> Any:
    from services.runtime import operations
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    fn = operations.get(str(op.get("kind")))
    params = dict(op.get("params") or {})

    def _call() -> Any:
        return asyncio.run(fn(params, frame.copy(), OpContext(expr=ExprEngine())))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _call()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:  # inside a loop
        return pool.submit(_call).result()


def _cell(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)[:_CELL_CHARS]


def _rows(frame: pd.DataFrame) -> list[dict[str, str]]:
    return [{str(k): _cell(v) for k, v in row.items()}
            for row in frame.head(AFFECTED_ROWS).to_dict(orient="records")]


def _affected(before: pd.DataFrame, after: pd.DataFrame) -> tuple[list[dict[str, str]], bool]:
    """``(up to 3 affected rows, changed?)`` — rows a filter removed, rows whose values a
    rewrite changed, or the first rows of a reshaped (aggregated / new-column) result."""
    common = [c for c in before.columns if c in after.columns]
    if list(after.columns) != list(before.columns) and len(after) == len(before):
        return _rows(after), True      # a derived column
    if len(after) < len(before) and len(common) == len(before.columns):
        key = before[common].astype(str).agg("\x1f".join, axis=1)
        kept = after[common].astype(str).agg("\x1f".join, axis=1).value_counts().to_dict()
        removed = []
        for idx, k in key.items():
            if kept.get(k, 0) > 0:
                kept[k] -= 1
            else:
                removed.append(idx)
        return _rows(before.loc[removed]), True
    if len(after) == len(before) and common:
        b = before[common].reset_index(drop=True).astype(str)
        a = after[common].reset_index(drop=True).astype(str)
        changed = (a != b).any(axis=1)
        return _rows(after.reset_index(drop=True)[changed]), bool(changed.any())
    return _rows(after), len(after) != len(before)


def check_rule(op: Any, frame: pd.DataFrame) -> RuleCheck:
    """Check ONE proposed rule op against ONE sample frame (see the module docstring)."""
    from .intake_column_check import referenced_columns

    if not isinstance(op, dict) or str(op.get("kind") or "") not in RULE_KINDS:
        kind = op.get("kind") if isinstance(op, dict) else None
        return _fail("kind_unsupported", f"kind {kind!r} is not one of {sorted(RULE_KINDS)}",
                     frame)
    errors = _spec_errors(op)
    if errors:
        return _fail("op_invalid", "; ".join(errors), frame)
    missing = sorted(c for c in referenced_columns(op) if c not in set(map(str, frame.columns)))
    if missing:
        return _fail("column_missing", f"columns not in the sample: {missing}", frame,
                     missing_columns=missing)
    try:
        out = _run(op, frame)
    except Exception as exc:  # noqa: BLE001 - any op failure is a named answer to the person
        return _fail("op_failed", f"{type(exc).__name__}: {exc}", frame)
    if not isinstance(out, pd.DataFrame):
        return _fail("op_failed", f"the rule produced {type(out).__name__}, not a table", frame)
    if out.empty:
        return _fail("result_empty", "no row is left after the rule", frame, rows_after=0)
    affected, changed = _affected(frame, out)
    if not changed:
        return _fail("no_effect", "the rule changes no row of the sample", frame,
                     rows_after=len(out))
    return RuleCheck(ok=True, rows_before=len(frame), rows_after=len(out), affected=affected)


__all__ = ["AFFECTED_ROWS", "REASONS", "RULE_KINDS", "RuleCheck", "check_rule"]
