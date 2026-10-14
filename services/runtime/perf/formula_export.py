"""Pure planning and workbook mutation for row-wise Excel formulas."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from types import MappingProxyType
from typing import Any, Mapping

import pandas as pd
from openpyxl.formula.translate import Translator
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

from services.runtime.operations._numeric import to_numeric_locale
from services.runtime.specs.formula_lineage import (
    ColumnLineage,
    FormulaColumnRef,
    FormulaSpec,
    formula_dependencies,
)

_LEADING_ZERO = re.compile(r"^[+-]?0\d+$")
_EXCEL_EXACT_INTEGER_LIMIT = 999_999_999_999_999


@dataclass(frozen=True)
class FormulaExportPlan:
    enabled: bool
    formulas: Mapping[str, FormulaSpec]
    numeric_columns: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "formulas", MappingProxyType(dict(self.formulas)))


def _has_cycle(target: str, specs: Mapping[str, FormulaSpec]) -> bool:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(column: str) -> bool:
        if column in visiting:
            return True
        if column in visited or column not in specs:
            return False
        visiting.add(column)
        if any(visit(dep) for dep in formula_dependencies(specs[column])):
            return True
        visiting.remove(column)
        visited.add(column)
        return False

    return visit(target)


def _numeric_conversion_safe(series: pd.Series) -> bool:
    if pd.api.types.is_numeric_dtype(series):
        if pd.api.types.is_integer_dtype(series):
            present = series.dropna()
            return present.empty or bool(present.abs().le(_EXCEL_EXACT_INTEGER_LIMIT).all())
        return True
    present = series.dropna()
    if present.empty:
        return True  # Excel arithmetic already treats a blank reference as zero.
    text = present.astype("string").str.strip()
    nonblank = text[text != ""]
    if nonblank.empty:
        return True
    # Numeric identifiers such as "00123" carry formatting semantics; converting
    # them to 123 would mutate source meaning even if arithmetic could use the value.
    if nonblank.map(lambda value: bool(_LEADING_ZERO.fullmatch(str(value)))).any():
        return False
    parsed = to_numeric_locale(nonblank)
    return bool(parsed.notna().all())


def _spec_args(spec: FormulaSpec) -> tuple[Any, ...]:
    if spec.args:
        return spec.args
    return tuple(FormulaColumnRef(name) for name in spec.operands)


def _category(value: Any) -> str:
    if isinstance(value, FormulaColumnRef):
        return "column"
    if isinstance(value, FormulaSpec):
        if value.kind == "arith" or value.func in {"ABS", "ROUND", "MIN", "MAX", "SUM", "NUM"}:
            return "number"
        if value.func == "COMPARE":
            return "bool"
        if value.func == "IF" and len(value.args) == 3:
            left, right = _category(value.args[1]), _category(value.args[2])
            return left if left == right else "unknown"
        return "unknown"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "number"
    if isinstance(value, str):
        return "text"
    return "unknown"


def _validate_formula(value: Any) -> None:
    if isinstance(value, FormulaColumnRef):
        if not value.name:
            raise ValueError("empty column reference")
        return
    if isinstance(value, bool) or isinstance(value, str):
        return
    if isinstance(value, int):
        if abs(value) > _EXCEL_EXACT_INTEGER_LIMIT:
            raise ValueError("integer literal exceeds Excel's exact 15-digit range")
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite numeric literal")
        return
    if not isinstance(value, FormulaSpec):
        raise ValueError(f"unsupported formula argument {value!r}")

    args = _spec_args(value)
    for arg in args:
        _validate_formula(arg)
    if value.kind == "arith":
        if value.op not in {"+", "-", "*"} or len(args) != 2:
            raise ValueError("invalid arithmetic formula")
        if any(_category(arg) not in {"number", "column"} for arg in args):
            raise ValueError("arithmetic arguments must be numeric")
        return
    if value.kind != "func":
        raise ValueError(f"unsupported formula kind {value.kind!r}")
    func = value.func
    if func in {"ABS", "NUM"} and len(args) != 1:
        raise ValueError(f"{func} expects one argument")
    elif func == "ROUND":
        if len(args) not in {1, 2}:
            raise ValueError("ROUND expects one or two arguments")
        if len(args) == 2 and (isinstance(args[1], bool) or not isinstance(args[1], int)):
            raise ValueError("ROUND digits must be an integer literal")
    elif func in {"MIN", "MAX", "SUM"} and not args:
        raise ValueError(f"{func} expects at least one argument")
    elif func == "COMPARE":
        if value.op not in {"=", "<>", "<", "<=", ">", ">="} or len(args) != 2:
            raise ValueError("invalid comparison")
    elif func == "IF":
        if len(args) != 3 or _category(args[0]) != "bool":
            raise ValueError("IF expects a boolean comparison and two branches")
        return
    elif func not in {"ABS", "NUM", "ROUND", "MIN", "MAX", "SUM"}:
        raise ValueError(f"unsupported formula function {func!r}")
    numeric_args = args[:1] if func == "ROUND" else args
    if any(_category(arg) not in {"number", "column"} for arg in numeric_args):
        raise ValueError(f"{func} arguments must be numeric")


def _numeric_refs(value: Any) -> set[str]:
    if isinstance(value, FormulaColumnRef):
        return {value.name}
    if not isinstance(value, FormulaSpec):
        return set()
    args = _spec_args(value)
    if value.func == "IF":
        refs = _numeric_refs(args[0])
        for branch in args[1:]:
            if isinstance(branch, FormulaSpec):
                refs.update(_numeric_refs(branch))
        return refs
    if value.kind == "arith" or value.func in {
        "ABS",
        "NUM",
        "ROUND",
        "MIN",
        "MAX",
        "SUM",
        "COMPARE",
    }:
        return set().union(*(_numeric_refs(arg) for arg in args))
    return set()


def _coercible_refs(value: Any) -> set[str]:
    """Refs whose runtime semantics explicitly perform locale numeric coercion."""

    if not isinstance(value, FormulaSpec):
        return set()
    if value.kind == "arith" and not value.args:
        return set(value.operands)  # Phase-1 structured _vec uses to_numeric_locale.
    if value.func == "NUM":
        return _numeric_refs(value)
    refs: set[str] = set()
    for arg in _spec_args(value):
        if isinstance(arg, FormulaSpec):
            refs.update(_coercible_refs(arg))
    return refs


def _cell_value(frame: pd.DataFrame, row: int, ref: FormulaColumnRef) -> Any:
    # Column-then-position, NOT ``frame.iloc[row][name]``: the latter materializes a
    # whole row Series per cell (and object-upcasts a mixed-dtype frame) — the parity
    # gate touches every cell of every candidate column, so this is the hot path.
    value = frame[ref.name].iloc[row]
    return None if pd.isna(value) else value


def _numeric_value(value: Any, frame: pd.DataFrame, row: int) -> float:
    raw = (
        _cell_value(frame, row, value)
        if isinstance(value, FormulaColumnRef)
        else (_evaluate_formula(value, frame, row) if isinstance(value, FormulaSpec) else value)
    )
    if raw is None:
        return 0.0
    if isinstance(raw, bool):
        return float(raw)
    if isinstance(raw, (int, float)):
        return float(raw)
    converted = to_numeric_locale(pd.Series([raw])).iloc[0]
    if pd.isna(converted):
        raise ValueError(f"non-numeric formula value {raw!r}")
    return float(converted)


def _evaluate_arg(value: Any, frame: pd.DataFrame, row: int) -> Any:
    if isinstance(value, FormulaColumnRef):
        return _cell_value(frame, row, value)
    if isinstance(value, FormulaSpec):
        return _evaluate_formula(value, frame, row)
    return value


def _evaluate_formula(spec: FormulaSpec, frame: pd.DataFrame, row: int) -> Any:
    args = _spec_args(spec)
    if spec.kind == "arith":
        left, right = (_numeric_value(arg, frame, row) for arg in args)
        if spec.op == "+":
            return left + right
        if spec.op == "-":
            return left - right
        return left * right
    if spec.func == "COMPARE":
        left, right = (_numeric_value(arg, frame, row) for arg in args)
        return {
            "=": left == right,
            "<>": left != right,
            "<": left < right,
            "<=": left <= right,
            ">": left > right,
            ">=": left >= right,
        }[str(spec.op)]
    if spec.func == "IF":
        condition = bool(_evaluate_arg(args[0], frame, row))
        return _evaluate_arg(args[1] if condition else args[2], frame, row)
    values = [_numeric_value(arg, frame, row) for arg in args]
    if spec.func == "NUM":
        return values[0]
    if spec.func == "ABS":
        return abs(values[0])
    if spec.func == "ROUND":
        digits = int(args[1]) if len(args) == 2 else 0
        quantum = Decimal("1").scaleb(-digits)
        return float(Decimal(str(values[0])).quantize(quantum, rounding=ROUND_HALF_UP))
    if spec.func == "MIN":
        return min(values)
    if spec.func == "MAX":
        return max(values)
    if spec.func == "SUM":
        return sum(values)
    raise ValueError(f"unsupported formula function {spec.func!r}")


def _same_cell_value(actual: Any, expected: Any) -> bool:
    if pd.isna(actual):
        return expected is None or (isinstance(expected, float) and math.isnan(expected))
    if pd.api.types.is_bool(actual) or isinstance(expected, bool):
        return (
            pd.api.types.is_bool(actual) and isinstance(expected, bool) and bool(actual) == expected
        )
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(float(actual), float(expected), rel_tol=1e-9, abs_tol=1e-12)
    return actual == expected


def _result_parity_safe(frame: pd.DataFrame, target: str, spec: FormulaSpec) -> bool:
    actual = frame[target]
    try:
        return all(
            _same_cell_value(actual.iloc[row], _evaluate_formula(spec, frame, row))
            for row in range(len(frame))
        )
    except (ArithmeticError, TypeError, ValueError):
        return False


def plan_formula_export(
    frame: pd.DataFrame,
    lineage: ColumnLineage | None,
    *,
    max_formula_cells: int = 0,
) -> FormulaExportPlan:
    """Create one immutable decision before any workbook cell is changed."""

    if lineage is None:
        return FormulaExportPlan(enabled=False, formulas={})
    columns = set(str(c) for c in frame.columns)
    candidates = {
        column: value
        for column, value in lineage.entries.items()
        if column in columns and isinstance(value, FormulaSpec)
    }
    # Budget short-circuit BEFORE the O(rows) parity gate: a live column needs a formula
    # in EVERY data row, so its minimum cost is ``len(frame)`` cells. When that alone
    # already exceeds the cap, no column can be live and the whole file is value-only
    # regardless of per-column validity — so skip the per-row parity work entirely (this
    # also makes the ``AGENTOPS_XLSX_FORMULA_MAX_CELLS=1`` kill-switch cheap on a large
    # report instead of parity-checking every candidate first). The multi-formula case
    # (``len(frame) <= cap`` but ``len(frame) * n_formulas > cap``) is still handled by the
    # exact budget check after planning below.
    if candidates and max_formula_cells > 0 and len(frame) > max_formula_cells:
        return FormulaExportPlan(
            enabled=False,
            formulas={},
            warnings=(
                f"xlsx formula budget exceeded ({len(frame)} rows > {max_formula_cells} "
                f"cells per column); whole file is value-only",
            ),
        )
    warnings: list[str] = []
    formulas: dict[str, FormulaSpec] = {}
    numeric_columns: set[str] = set()
    for target, spec in candidates.items():
        try:
            _validate_formula(spec)
        except ValueError as exc:
            warnings.append(f"formula column {target!r} is value-only: {exc}")
            continue
        dependencies = formula_dependencies(spec)
        missing = [operand for operand in dependencies if operand not in columns]
        if missing:
            warnings.append(f"formula column {target!r} is value-only: missing operands {missing}")
            continue
        if target in dependencies or _has_cycle(target, candidates):
            warnings.append(f"formula column {target!r} is value-only: circular dependency")
            continue
        numeric_refs = _numeric_refs(spec)
        coercible_refs = _coercible_refs(spec)
        unsafe = [
            operand
            for operand in numeric_refs
            if (
                pd.api.types.is_numeric_dtype(frame[operand])
                and not _numeric_conversion_safe(frame[operand])
            )
            or (
                not pd.api.types.is_numeric_dtype(frame[operand])
                and (operand not in coercible_refs or not _numeric_conversion_safe(frame[operand]))
            )
        ]
        if unsafe:
            warnings.append(
                f"formula column {target!r} is value-only: numeric parity not proven for {unsafe}"
            )
            continue
        if not _result_parity_safe(frame, target, spec):
            warnings.append(
                f"formula column {target!r} is value-only: Excel result parity not proven"
            )
            continue
        formulas[target] = spec

    # A downstream live formula may depend on another derived column only when that
    # upstream column is also live. Otherwise it would silently depend on a frozen value.
    changed = True
    while changed:
        changed = False
        for target, spec in list(formulas.items()):
            frozen = [
                dep
                for dep in formula_dependencies(spec)
                if dep in candidates and dep not in formulas
            ]
            if frozen:
                formulas.pop(target)
                warnings.append(
                    f"formula column {target!r} is value-only: derived dependencies {frozen} are value-only"
                )
                changed = True

    for spec in formulas.values():
        coercible_refs = _coercible_refs(spec)
        numeric_columns.update(
            operand
            for operand in _numeric_refs(spec)
            if operand in coercible_refs
            and operand not in formulas
            and not pd.api.types.is_numeric_dtype(frame[operand])
        )

    formula_cells = len(frame) * len(formulas)
    if max_formula_cells > 0 and formula_cells > max_formula_cells:
        warnings.append(
            f"xlsx formula budget exceeded ({formula_cells} > {max_formula_cells}); whole file is value-only"
        )
        return FormulaExportPlan(enabled=False, formulas={}, warnings=tuple(warnings))
    return FormulaExportPlan(
        enabled=bool(formulas),
        formulas=formulas,
        numeric_columns=tuple(sorted(numeric_columns)),
        warnings=tuple(warnings),
    )


def _render_arg(value: Any, column_indexes: Mapping[str, int], row: int) -> str:
    if isinstance(value, FormulaColumnRef):
        return f"{get_column_letter(column_indexes[value.name])}{row}"
    if isinstance(value, FormulaSpec):
        return _render_spec(value, column_indexes, row)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return f'"{value.replace(chr(34), chr(34) * 2)}"'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("non-finite numeric literal")
        return str(value)
    raise ValueError(f"unsupported formula literal {value!r}")


def _render_spec(spec: FormulaSpec, column_indexes: Mapping[str, int], row: int) -> str:
    args = tuple(_render_arg(arg, column_indexes, row) for arg in _spec_args(spec))
    if spec.kind == "arith":
        rendered = f"{args[0]}{spec.op}{args[1]}"
        return rendered if not spec.args else f"({rendered})"
    if spec.func == "COMPARE":
        return f"({args[0]}{spec.op}{args[1]})"
    if spec.func == "NUM":
        return args[0]
    return f"{spec.func}({','.join(args)})"


def _formula_for_row(spec: FormulaSpec, column_indexes: Mapping[str, int], row: int) -> str:
    _validate_formula(spec)
    return f"={_render_spec(spec, column_indexes, row)}"


def apply_formula_plan(workbook, frame: pd.DataFrame, plan: FormulaExportPlan) -> None:
    """Mutate a legacy pandas-created workbook according to a validated plan."""

    if not plan.enabled:
        return
    sheet = workbook.active
    indexes = {str(column): index + 1 for index, column in enumerate(frame.columns)}
    for column in plan.numeric_columns:
        col_index = indexes[column]
        converted = to_numeric_locale(frame[column])
        for offset, value in enumerate(converted, start=2):
            if pd.notna(value):
                sheet.cell(row=offset, column=col_index).value = float(value)
    # A 0-row report has no data-row to carry a formula, but still gets the calc
    # properties below so its recalc contract matches every other formula workbook.
    if not frame.empty:
        for target, spec in plan.formulas.items():
            col_index = indexes[target]
            letter = get_column_letter(col_index)
            # ONE Translator per column: it is immutable w.r.t. (formula, origin), so
            # re-tokenizing the same formula for every row is pure overhead.
            translator = Translator(_formula_for_row(spec, indexes, 2), origin=f"{letter}2")
            for row in range(2, len(frame) + 2):
                sheet.cell(row=row, column=col_index).value = translator.translate_formula(
                    f"{letter}{row}"
                )
    workbook.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True, calcOnSave=True)


__all__ = ["FormulaExportPlan", "apply_formula_plan", "plan_formula_export"]
