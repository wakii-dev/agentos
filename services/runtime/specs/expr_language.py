"""Versioned, machine-readable contract and static analysis for safe expressions.

This module is intentionally AST-only.  Runtime type evidence (pandas dtype and
column formats) belongs to the operation boundary, but every caller shares the
same parse/bind result and diagnostics defined here.
"""

from __future__ import annotations

import ast
from functools import lru_cache
from dataclasses import dataclass
from typing import Any, Iterable


LANGUAGE_VERSION = "1.1.0"


@dataclass(frozen=True)
class CallShape:
    min_args: int
    max_args: int | None
    clock_literals: tuple[int, ...] = ()
    boolean_literals: tuple[int, ...] = ()
    integer_literals: tuple[int, ...] = ()
    allowed_keywords: tuple[str, ...] = ()


@dataclass(frozen=True)
class VocabEntry:
    signature: str
    group: str
    null_policy: str
    description_vi: str
    description_en: str
    example: str
    call_shapes: tuple[CallShape, ...] = ()


@dataclass(frozen=True)
class ExpressionDiagnostic:
    code: str
    message: str
    lineno: int | None = None
    col_offset: int | None = None
    element: str | None = None
    replacement: str | None = None


class ExpressionAnalysisError(ValueError):
    def __init__(self, diagnostic: ExpressionDiagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class ExpressionAnalysis:
    source: str
    tree: ast.Expression
    referenced_columns: tuple[str, ...]
    language_version: str = LANGUAGE_VERSION


_LITERALS = frozenset({"null", "true", "false"})
_BASE_NAMES = frozenset({"col", "row"})
_REPLACEMENTS = {
    "hour": "dt_hour(x)", "minute": "dt_minute(x)", "second": "dt_second(x)",
    "year": "dt_year(x)", "month": "dt_month(x)", "day": "dt_day(x)",
    "weekday": "dt_weekday(x)", "isoweekday": "dt_weekday(x)",
    "total_seconds": "dt_seconds_between(a, b)",
    "normalize": "dt_at_time(x, 0, 0, 0)",
    "isnull": "is_null(x)", "notnull": "not_null(x)",
    "isna": "is_null(x)", "notna": "not_null(x)",
    "replace": "text_replace(value, old, new)", "upper": "upper_text(value)", "lower": "lower_text(value)",
    "get": "map_value(x, {...}, default)",
}


def _fail(code: str, node: ast.AST | None, message: str, *, element: str | None = None,
          replacement: str | None = None) -> None:
    raise ExpressionAnalysisError(ExpressionDiagnostic(
        code=code, message=message, lineno=getattr(node, "lineno", None),
        col_offset=getattr(node, "col_offset", None), element=element,
        replacement=replacement,
    ))


def _column_refs(tree: ast.AST, function_names: set[str]) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    call_names = {
        n.func.id for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    for node in ast.walk(tree):
        name: str | None = None
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            if node.value.id in _BASE_NAMES and isinstance(node.slice, ast.Constant):
                if isinstance(node.slice.value, str):
                    name = node.slice.value
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id not in function_names | call_names | _LITERALS | _BASE_NAMES:
                name = node.id
        if name is not None and name not in seen:
            seen.add(name)
            ordered.append(name)
    return tuple(ordered)


def analyze_expression(source: str, *, function_names: Iterable[str],
                       strict_vocabulary: bool = False) -> ExpressionAnalysis:
    if not isinstance(source, str) or not source.strip():
        _fail("ERR_EXPR_SYNTAX", None, "Biểu thức không được để trống.")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ExpressionAnalysisError(ExpressionDiagnostic(
            code="ERR_EXPR_SYNTAX", message=str(exc), lineno=exc.lineno,
            col_offset=exc.offset,
        )) from exc

    functions = set(function_names)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id.startswith("func_")):
            replacement = "is_null(x)" if node.id == "__import__" else None
            _fail("ERR_EXPR_VOCABULARY", node,
                  f"Tên {node.id!r} không thuộc từ vựng biểu thức an toàn."
                  + (f" Hãy dùng {replacement}." if replacement else ""),
                  element=node.id, replacement=replacement)
        if strict_vocabulary and isinstance(node, ast.Attribute):
            repl = _REPLACEMENTS.get(node.attr)
            suffix = f" Hãy dùng {repl}." if repl else " Construct này chưa được hỗ trợ."
            _fail("ERR_EXPR_VOCABULARY", node,
                  f"Attribute .{node.attr} không dùng được trong biểu thức.{suffix}",
                  element=f".{node.attr}", replacement=repl)
        if strict_vocabulary and isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id not in functions:
                _fail("ERR_EXPR_VOCABULARY", node,
                      f"Hàm {node.func.id!r} chưa được hỗ trợ trong biểu thức.",
                      element=node.func.id)
            if node.func.id == "dt_of":
                if len(node.args) != 2 or not all(
                    isinstance(arg, ast.Constant) and (isinstance(arg.value, str) or arg.value is None)
                    for arg in node.args
                ):
                    _fail("ERR_EXPR_VOCABULARY", node,
                          "dt_of chỉ nhận text literal và format literal; định dạng cột phải khai ở ô định dạng.",
                          element="dt_of")

    return ExpressionAnalysis(
        source=source, tree=tree,
        referenced_columns=_column_refs(tree, functions),
    )


@lru_cache(maxsize=1_024)
def has_ambiguous_concat_truthiness(source: str) -> bool:
    """Whether Excel ``&`` feeds boolean truth *directly* instead of a comparison.

    ``&`` is Excel string concatenation here, not bitwise/boolean AND. It is
    ambiguous only when its result is consumed as truthiness with no explicit
    conversion — i.e. it is (or is nested inside) the predicate itself, a
    ``and``/``or`` operand, a ``not`` operand, or an ``if/else`` branch.

    Explicit forms are intentionally *allowed* (they are the documented escape
    hatch, so they are not flagged): comparing the concat (``(a & b) == x``),
    or coercing it (``bool(a & b)``). ``&`` inside a value/derive expression is
    also fine — this gate only runs for boolean predicates via
    :func:`~services.runtime.specs.expr_engine.check_bool_expr`.

    ``source`` is always syntactically valid here: :func:`check_bool_expr` calls
    :func:`~services.runtime.specs.expr_engine.check_expr` first, which parses
    and rejects a syntax error before this runs.
    """
    def ambiguous(node: ast.AST) -> bool:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitAnd):
            return True
        if isinstance(node, ast.BoolOp):
            return any(ambiguous(value) for value in node.values)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return ambiguous(node.operand)
        if isinstance(node, ast.IfExp):
            return any(ambiguous(part) for part in (node.test, node.body, node.orelse))
        return False

    return ambiguous(ast.parse(source, mode="eval").body)


def language_artifact(entries: dict[str, VocabEntry], *, operators: dict[str, Any],
                      limits: dict[str, int]) -> dict[str, Any]:
    return {
        "language_version": LANGUAGE_VERSION,
        "functions": {
            name: {
                "signature": entry.signature, "group": entry.group,
                "null_policy": entry.null_policy,
                "description_vi": entry.description_vi,
                "description_en": entry.description_en, "example": entry.example,
                "call_shapes": [
                    {
                        "min_args": shape.min_args, "max_args": shape.max_args,
                        "clock_literals": list(shape.clock_literals),
                        "boolean_literals": list(shape.boolean_literals),
                        "integer_literals": list(shape.integer_literals),
                        "allowed_keywords": list(shape.allowed_keywords),
                    }
                    for shape in entry.call_shapes
                ],
            }
            for name, entry in sorted(entries.items())
        },
        "operators": operators,
        "literals": ["null", "true", "false"],
        "bindings": ["col", "bare_column_name"],
        "limits": limits,
    }


__all__ = [
    "LANGUAGE_VERSION", "CallShape", "VocabEntry", "ExpressionDiagnostic", "ExpressionAnalysis",
    "ExpressionAnalysisError", "analyze_expression", "has_ambiguous_concat_truthiness",
    "language_artifact",
]
