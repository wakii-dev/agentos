"""Arithmetic on a TEXT column — the derive that dies mid-chain (TD-0207).

WHY: a free-expression derive such as ``col['PHÁT SINH CÓ'] - col['DebitAmount']`` binds the
RAW cells. When the real upload stores an amount as text (``"4.641.000"``) — or an upstream
``normalize`` step turned it into text (``_normalize_series`` always returns strings) — the
chain raises ``unsupported operand type(s) for -: 'int' and 'str'`` in the middle of the run.
Whether the chain carried a ``cast``/``number`` step used to rest on the extractor (LLM)
emitting the right token: the wrong layer. This module is the deterministic backstop in the
Validation layer: it reads the REAL sample types and refuses, BEFORE the chain runs, a
derive that does arithmetic on a column whose values at that point are text — naming the
column and the fix (a "chuyển về dạng số" step, or ``num(...)``).

Type tracking walks the built definition's ops in step order over ONE column namespace
(seeded from the uploaded frames): ``cast`` to a number makes a column numeric, ``cast`` to
string / ``normalize`` makes it text, ``rename`` moves the type, a derive's output becomes
unknown (or numeric for the coerced ``_vec`` fast-path), and a join adds pandas' default
``_x`` / ``_y`` suffixed names. Unknown never refuses — only a column KNOWN to be text does.
Operands wrapped in a call (``num(...)``, ``cell_text(...)``) are the expression's own
conversion and are left alone. Pure: no I/O, no LLM.
"""
from __future__ import annotations

import ast
from typing import Any

from services.runtime.operations._derive_dates import _column_ref
from services.runtime.operations._predicate import strip_expr_prefix

#: Binary operators that raise (or silently repeat a string) when one side is text.
#: ``+`` is NOT here: text + text is a legitimate concatenation — see ``_add_operands``.
_ARITH_OPS = (ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_TEXT_CASTS = frozenset({"string", "str", "text"})
_NUMBER_CASTS = frozenset({"float", "number", "double", "int", "integer", "bigint"})
_JOIN_SUFFIXES = ("_x", "_y")  # pandas merge defaults (``operations/merge.py``)


def _series_kind(series: Any) -> str | None:
    """``"number"`` / ``"text"`` / ``None`` (unknown) for one sample column."""
    import pandas as pd

    if not isinstance(series, pd.Series) or pd.api.types.is_bool_dtype(series):
        return None
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    return "text" if any(isinstance(v, str) for v in series.dropna()) else None


def _sample_types(frames: dict[str, Any] | None) -> dict[str, str]:
    """Column → kind across every uploaded frame. A name whose kind differs between two
    samples is dropped (unknown) — never refuse on a guess."""
    types: dict[str, str] = {}
    conflicting: set[str] = set()
    for frame in (frames or {}).values():
        for column in getattr(frame, "columns", []):
            kind = _series_kind(frame[column])
            name = str(column)
            if kind is None:
                continue
            if types.setdefault(name, kind) != kind:
                conflicting.add(name)
    for name in conflicting:
        types.pop(name, None)
    return types


def _is_numeric_operand(node: ast.AST, types: dict[str, str]) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id == "num"
    ref = _column_ref(node)
    return ref is not None and types.get(ref) == "number"


def _text_operands(expr: str, types: dict[str, str]) -> list[str]:
    """Columns KNOWN to be text that ``expr`` uses directly as an arithmetic operand."""
    try:
        tree = ast.parse(strip_expr_prefix(expr), mode="eval")
    except SyntaxError:
        return []  # a malformed expr is the op's own (loud) validation error
    found: list[str] = []
    for node in ast.walk(tree):
        candidates: list[str | None] = []
        if isinstance(node, ast.BinOp) and isinstance(node.op, _ARITH_OPS):
            candidates = [_column_ref(node.left), _column_ref(node.right)]
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            # text + text concatenates (legit); text + a NUMBER is the amount bug.
            candidates = [_column_ref(side) for side, other in
                          ((node.left, node.right), (node.right, node.left))
                          if _is_numeric_operand(other, types)]
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            candidates = [_column_ref(node.operand)]
        for col in candidates:
            if col and types.get(col) == "text" and col not in found:
                found.append(col)
    return found


def _cast_kind(to_type: Any) -> str | None:
    t = str(to_type or "").strip().lower()
    if t in _NUMBER_CASTS or t.startswith("decimal"):
        return "number"
    return "text" if t in _TEXT_CASTS else None


def _set(types: dict[str, str], column: Any, kind: str | None) -> None:
    if not isinstance(column, str) or not column:
        return
    if kind is None:
        types.pop(column, None)
    else:
        types[column] = kind


def _check(expr: Any, types: dict[str, str], step: str, target: Any,
           findings: list[dict[str, Any]]) -> None:
    if isinstance(expr, str) and expr.strip():
        for col in _text_operands(expr, types):
            findings.append({"step": step, "field": str(target or ""), "column": col})


def _transform_rules(rules: Any, types: dict[str, str], step: str,
                     findings: list[dict[str, Any]]) -> None:
    for rule in rules if isinstance(rules, list) else []:
        if not isinstance(rule, dict):
            continue
        rtype = rule.get("type")
        if rtype == "derive":
            _check(rule.get("value"), types, step, rule.get("field"), findings)
            _set(types, rule.get("field"), None)
        elif rtype == "cast":
            _set(types, rule.get("field"), _cast_kind(rule.get("to_type")))
        elif rtype == "normalize":
            _set(types, rule.get("as") or rule.get("field"), "text")
        elif rtype == "rename" and isinstance(rule.get("map"), dict):
            moved = {new: types.pop(old) for old, new in rule["map"].items() if old in types}
            for new, kind in moved.items():
                _set(types, new, kind)


def _derivations(params: dict, types: dict[str, str], step: str,
                 findings: list[dict[str, Any]]) -> None:
    items = params.get("derivations")
    if not isinstance(items, list):
        items = params.get("rules")
    for d in items if isinstance(items, list) else []:
        if not isinstance(d, dict):
            continue
        target = d.get("as") or d.get("field")
        if isinstance(d.get("_vec"), dict):
            # The vectorised fast-path coerces both operands (``to_numeric_locale``).
            _set(types, target, "number" if d["_vec"].get("op") else None)
            continue
        _check(d.get("expr"), types, step, target, findings)
        _set(types, target, None)


def text_arithmetic_derives(
    definition: Any, frames: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Findings ``{step, field, column}`` for every derive that does arithmetic on a column
    whose sample values are text at that point of the chain. ``[]`` when none. Pure."""
    findings: list[dict[str, Any]] = []
    types = _sample_types(frames)
    if not types or not isinstance(definition, dict):
        return findings
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        sid = str(step.get("id") or "")
        spec = (step.get("config") or {}).get("skill_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict):
                continue
            kind = op.get("kind") or op.get("type")
            params = op.get("params") if isinstance(op.get("params"), dict) else {}
            if kind == "derive_column":
                _derivations(params, types, sid, findings)
            elif kind == "transform":
                _transform_rules(params.get("rules"), types, sid, findings)
            elif kind == "merge" and str(params.get("mode") or "").lower() == "join":
                for name, col_kind in list(types.items()):
                    for suffix in _JOIN_SUFFIXES:
                        types.setdefault(f"{name}{suffix}", col_kind)
    return findings


def text_arithmetic_issues(findings: list[dict[str, Any]]) -> list[str]:
    """One BLOCKING VI issue per finding — names the step, the derived column, the text
    column and the fix. Never quotes a cell value (customer data stays out of the issue)."""
    return [
        f"❌ Bước '{f['step']}' tính cột '{f['field']}' bằng phép toán trên cột '{f['column']}', "
        f"nhưng dữ liệu mẫu của cột này là CHỮ (không phải số) — phép tính sẽ dừng giữa chừng. "
        f"Hãy thêm bước Chuẩn hóa cột '{f['column']}' → chuyển về dạng số (number) TRƯỚC bước "
        f"này, hoặc viết num(col['{f['column']}']) trong công thức."
        for f in findings or []
    ]


__all__ = ["text_arithmetic_derives", "text_arithmetic_issues"]
