"""Boundary date-parse for ``derive_column`` — parse ONCE, never guess.

Spec: ``docs/specs/derive-date-format.html`` (T-4 · R-6 · R-7 · R-8 · OQ-1).

Why this module exists
----------------------
A free derive expression computes with time through the ``dt_*`` primitives, which only
accept a REAL moment (``coerce_scalar`` returns ``None`` for a string — it never guesses a
format). A date column stored as TEXT must therefore be parsed BEFORE the expression runs,
using the format the USER declared (or Excel's own real-date dtype). This module is that
single boundary step:

1. :func:`date_columns_in_expr` — deterministic AST scan naming the columns a ``dt_*`` call
   reads. This is the harness backstop for OQ-1: it does NOT depend on the LLM having
   flagged the column, so a missed flag becomes a LOUD, precise refusal instead of a column
   of silent nulls.
2. :func:`prepare_date_columns` — for each such column: already real Excel date scalars
   (``datetime64`` or object-backed ``date``/``datetime``) → use as-is (R-6); TEXT + declared
   format → parse vectorised (R-8); TEXT + no
   format → refuse with the machine-readable column list the UI needs (R-7/OQ-1); declared
   format that parses NOTHING → refuse naming the column + format.

Deliberately NOT here: any fallback format, ``dayfirst``, multi-format probing, or a
datetime-specific fast path (the large-file policy stays the generic one — R-3).
"""

from __future__ import annotations

import ast
from typing import Any

import pandas as pd

from services.runtime.datetime_util import is_real_datetime_series, parse_series
from services.runtime.specs.expr_engine import SAFE_FUNCTIONS
from services.runtime.specs.expr_language import ExpressionAnalysisError, analyze_expression
from .base import OperationError

#: Prefix marking a date/time primitive in the expression vocabulary (``expr_engine``
#: SAFE_FUNCTIONS). Kept in lock-step with the naming rule documented there.
_DT_PREFIX = "dt_"

#: Names bound by the engine that are NOT columns (JSON literals) — never a date column.
_NON_COLUMN_NAMES = frozenset({"null", "true", "false", "None", "True", "False"})


class MissingDateFormats(OperationError):
    """Raised when a TEXT column read by a ``dt_*`` call has no declared date format.

    Carries ``columns`` (machine-readable) so the caller/UI can show a format input for
    EXACTLY those columns — the OQ-1 loop that covers an LLM that failed to flag them.
    """

    def __init__(self, message: str, columns: list[str], *, kind: str | None = None) -> None:
        super().__init__(message, kind=kind)
        self.columns = list(columns)


def date_columns_in_expr(expr: str) -> list[str]:
    """Column names read by a ``dt_*`` call inside *expr* (order-stable, deduped).

    Recognises both spellings the engine binds: a bare identifier (``ts_start``) and the
    row-dict subscript (``col['Thời gian vào']`` — required for spaced/accented headers).
    Nested calls are covered (``dt_at_time(dt_add_days(col['x'], 1), 10, 0, 0)``) because the
    whole argument subtree is walked. Returns ``[]`` for a non-string / unparseable expr —
    detection must never crash the op; the expression engine reports syntax errors.
    """
    if not isinstance(expr, str) or not expr.strip():
        return []
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return []

    found: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        if name and name not in seen and name not in _NON_COLUMN_NAMES:
            seen.add(name)
            found.append(name)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Name) and func.id.startswith(_DT_PREFIX)):
            continue
        # Walk every argument subtree of this dt_* call for column references.
        args = list(node.args) + [kw.value for kw in node.keywords]
        # Names that are NOT columns: a subscript BASE (the ``col`` of ``col['x']``) is the
        # row dict, and a CALL target (the ``dt_add_days`` of a nested call) is a function.
        # Collected first so the bare-identifier pass below skips both.
        bases: set[str] = set()
        for arg in args:
            for inner in ast.walk(arg):
                if isinstance(inner, ast.Subscript) and isinstance(inner.value, ast.Name):
                    bases.add(inner.value.id)
                elif isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name):
                    bases.add(inner.func.id)
        for arg in args:
            for inner in ast.walk(arg):
                if isinstance(inner, ast.Subscript):
                    value, sl = inner.value, inner.slice
                    if (
                        isinstance(value, ast.Name)
                        and isinstance(sl, ast.Constant)
                        and isinstance(sl.value, str)
                    ):
                        _add(sl.value)
                elif isinstance(inner, ast.Name) and inner.id not in bases:
                    _add(inner.id)
    return found


def referenced_columns(expr: str) -> list[str]:
    """All bound column references, fail-closed on malformed expressions."""
    try:
        return list(analyze_expression(expr, function_names=SAFE_FUNCTIONS).referenced_columns)
    except ExpressionAnalysisError as exc:
        raise OperationError(
            f"Biểu thức không hợp lệ tại bước chuẩn bị: {exc}", kind="derive_column"
        ) from exc


def known_time_columns(data: "pd.DataFrame", column_formats: Any) -> set[str]:
    formats = column_formats if isinstance(column_formats, dict) else {}
    declared = {str(col) for col in formats if str(col) in data.columns}
    real = {str(col) for col in data.columns if is_real_datetime_series(data[col])}
    return declared | real


def columns_to_prepare(data: "pd.DataFrame", expressions: list[str], column_formats: Any) -> list[str]:
    known = known_time_columns(data, column_formats)
    found: list[str] = []
    seen: set[str] = set()
    for expr in expressions:
        required = set(date_columns_in_expr(expr))
        for col in referenced_columns(expr):
            if (col in known or col in required) and col not in seen:
                seen.add(col)
                found.append(col)
    return found


def _column_ref(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name) and node.id not in set(SAFE_FUNCTIONS) | _NON_COLUMN_NAMES | {"col", "row"}:
        return node.id
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id in {"col", "row"} and isinstance(node.slice, ast.Constant):
            return node.slice.value if isinstance(node.slice.value, str) else None
    return None


def type_mismatch_columns(data: "pd.DataFrame", expressions: list[str]) -> list[str]:
    """Text columns compared directly with a real-moment column."""
    missing: list[str] = []
    for expr in expressions:
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError as exc:
            raise OperationError(f"Biểu thức không hợp lệ: {exc}", kind="derive_column") from exc
        for cmp in (node for node in ast.walk(tree) if isinstance(node, ast.Compare)):
            operands = [cmp.left, *cmp.comparators]
            for left, right in zip(operands, operands[1:]):
                for moment_node, text_node in ((left, right), (right, left)):
                    moment_col, text_col = _column_ref(moment_node), _column_ref(text_node)
                    if not moment_col or not text_col:
                        continue
                    if moment_col not in data.columns or text_col not in data.columns:
                        continue
                    if (is_real_datetime_series(data[moment_col]) and
                            pd.api.types.is_string_dtype(data[text_col].dtype) and
                            text_col not in missing):
                        missing.append(text_col)
    return missing


def prepare_date_columns(
    data: "pd.DataFrame", expressions: list[str], column_formats: Any, *,
    return_prepared: bool = False,
) -> "pd.DataFrame | tuple[pd.DataFrame, list[str]]":
    """Return *data* with every date column read by a ``dt_*`` call prepared as real moments.

    Returns the SAME object when there is nothing to do (no date column read), so a plain
    numeric/text derive pays nothing. Otherwise works on a shallow copy — the caller's frame
    is never mutated.

    Raises :class:`MissingDateFormats` (TEXT column with no declared format) or
    :class:`OperationError` (declared format parses nothing) — both fail LOUD by design:
    the alternative is a silently wrong column (R-7).
    """
    referenced: list[str] = []
    seen: set[str] = set()
    for col in columns_to_prepare(data, expressions, column_formats):
        if col not in seen:
            seen.add(col)
            referenced.append(col)
    if not referenced:
        mismatch = type_mismatch_columns(data, expressions)
        if mismatch:
            raise MissingDateFormats(
                "Một cột chữ đang được so sánh với cột thời gian thật; hãy khai định dạng "
                "cho cột chữ rồi chạy lại.", mismatch, kind="derive_column",
            )
        return (data, []) if return_prepared else data

    formats = column_formats if isinstance(column_formats, dict) else {}
    out: "pd.DataFrame | None" = None
    missing: list[str] = []
    prepared: list[str] = []

    for col in referenced:
        if col not in data.columns:
            # A genuinely absent column is reported by the expression engine with its own
            # precise message (and by the column-fidelity gate upstream) — not our concern.
            continue
        series = data[col]
        if is_real_datetime_series(series):
            continue  # R-6: real Excel date cells need no text format
        raw_format = formats.get(col)
        fmt = raw_format.strip() if isinstance(raw_format, str) else ""
        if not fmt:
            missing.append(col)
            continue
        result = parse_series(series, fmt)
        if result.all_failed:
            raise OperationError(
                f"cột {col!r}: không giá trị nào đọc được theo định dạng ngày {fmt!r}. "
                f"Hãy kiểm tra lại định dạng của cột (ví dụ dd/MM/yyyy hoặc "
                f"dd/MM/yyyy HH:mm:ss).",
                kind="derive_column",
            )
        if out is None:
            out = data.copy(deep=False)
        out[col] = result.series
        prepared.append(col)

    if missing:
        names = ", ".join(repr(c) for c in missing)
        raise MissingDateFormats(
            f"Công thức đang tính trên cột thời gian {names} nhưng cột đó đang là dạng chữ "
            f"và chưa có định dạng ngày. Hãy nhập định dạng ngày cho cột (ví dụ dd/MM/yyyy "
            f"hoặc dd/MM/yyyy HH:mm:ss) rồi chạy lại.",
            columns=missing,
            kind="derive_column",
        )

    prepared_frame = out if out is not None else data
    mismatch = type_mismatch_columns(prepared_frame, expressions)
    if mismatch:
        raise MissingDateFormats(
            "Một cột chữ đang được so sánh với cột thời gian thật; hãy khai định dạng "
            "cho cột chữ rồi chạy lại.", mismatch, kind="derive_column",
        )
    return (prepared_frame, prepared) if return_prepared else prepared_frame


__all__ = [
    "MissingDateFormats",
    "date_columns_in_expr",
    "referenced_columns",
    "known_time_columns",
    "columns_to_prepare",
    "type_mismatch_columns",
    "prepare_date_columns",
]
