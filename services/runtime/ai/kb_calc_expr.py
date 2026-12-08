"""#2835 — the ONE evaluator of a ``kb_calc`` expression (pure, no I/O).

Harness component 2 (**Tool**) and 3 (**Validation**) share this module on
purpose: the tool handler (:mod:`services.runtime.tools.kb_calc`) evaluates an
expression with it, and the claim layer (:mod:`.kb_number_grounding`) RE-evaluates
the same arguments with it before a computed total may be stated. One function,
two callers, so "what the tool computed" and "what the verifier re-computed" can
never be two different arithmetics. It imports nothing heavier than the standard
library, which keeps the verifier path free of ``jsonschema`` and the tool registry.

**The model never writes a number.** An expression is a small tree whose leaves
are REFERENCES to named operands; every operand carries its provenance
(``value`` · ``source`` · ``chunk_id`` · ``span``) filled in by code from a menu the
code extracted. The tree itself only says how to combine them::

    {"op": "+", "args": [{"ref": "p1"},
                         {"op": "*", "args": [{"op": "floor", "args": [
                             {"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]},
                             {"ref": "p3"}]}]}

Bounded (fail-loud, never best-effort): at most :data:`MAX_OPS` operator nodes,
:data:`MAX_ARGS` arguments to an n-ary node, a closed operator set
(:data:`OPS`), division by zero refused, no literal constants. Exact arithmetic
(``Fraction``), so ``310000 + 30% × 310000`` is ``403000`` and not ``402999.99…``.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

#: ``+``/``*`` are n-ary (2..:data:`MAX_ARGS`), ``-``/``/`` binary, ``%`` is
#: "percent of" (``%(a, p)`` = a × p / 100) and ``floor`` unary. A closed set: an
#: operator outside it is invalid input, never interpreted.
OPS: tuple[str, ...] = ("+", "-", "*", "/", "%", "floor")
_ARITY: dict[str, tuple[int, int]] = {
    "+": (2, 4), "*": (2, 4), "-": (2, 2), "/": (2, 2), "%": (2, 2), "floor": (1, 1)}
#: Operator nodes one expression may hold. Eight covers a step rule
#: (``12 + floor(7 / 5) × 1`` is four) with room, and bounds the tree.
MAX_OPS = 8
MAX_ARGS = 4

#: Where an operand's value was read. ``passage`` = an admitted chunk (``chunk_id``
#: required), ``lookup`` = an earlier ``tbl_lookup`` row of the same plan,
#: ``question`` = the employee's own words.
SOURCE_PASSAGE = "passage"
SOURCE_LOOKUP = "lookup"
SOURCE_QUESTION = "question"
SOURCES: tuple[str, ...] = (SOURCE_PASSAGE, SOURCE_LOOKUP, SOURCE_QUESTION)


class CalcError(ValueError):
    """The expression or an operand is unusable — the handler counts it
    ``invalid_input`` and the planner hands the message back once."""


def operand_problem(name: str, operand: Any) -> str | None:
    """Why ``operand`` lacks usable provenance, or ``None`` when it is complete."""
    if not isinstance(operand, Mapping):
        return f"toán hạng {name!r} không có trong operands"
    value = operand.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        return f"toán hạng {name!r} thiếu value là số"
    if operand.get("source") not in SOURCES:
        return f"toán hạng {name!r} có source {operand.get('source')!r}, không thuộc {SOURCES}"
    if not str(operand.get("span") or "").strip():
        return f"toán hạng {name!r} thiếu span (đoạn chữ chứa con số)"
    chunk = operand.get("chunk_id")
    if operand.get("source") == SOURCE_PASSAGE and (
            isinstance(chunk, bool) or not isinstance(chunk, int)):
        return f"toán hạng {name!r} lấy từ văn bản nhưng thiếu chunk_id"
    return None


def fraction_of(value: Any) -> Fraction:
    """An operand value as an exact fraction (``0.3`` is 3/10, not a binary float)."""
    try:
        return Fraction(Decimal(str(value)))
    except (InvalidOperation, ValueError) as exc:
        raise CalcError(f"giá trị {value!r} không phải số") from exc


def number_text(value: Fraction | int | float) -> str:
    """A figure as written in a formula: no trailing ``.0`` on a whole number."""
    frac = value if isinstance(value, Fraction) else fraction_of(value)
    if frac.denominator == 1:
        return str(frac.numerator)
    return repr(float(frac))


def as_number(value: Fraction) -> int | float:
    """The JSON value of a result: ``int`` when whole, else ``float``."""
    return value.numerator if value.denominator == 1 else float(value)


class _Walk:
    """One evaluation: counts operator nodes and collects referenced names."""

    def __init__(self, operands: Mapping[str, Any]) -> None:
        self.operands = operands
        self.ops = 0
        self.refs: list[str] = []

    def node(self, node: Any, *, top: bool = False) -> tuple[Fraction, str]:
        if not isinstance(node, Mapping):
            raise CalcError(f"nút biểu thức phải là object, nhận {type(node).__name__}")
        if set(node) == {"ref"}:
            return self._ref(node["ref"])
        if set(node) != {"op", "args"}:
            raise CalcError(
                f"nút biểu thức chỉ được là {{'ref'}} hoặc {{'op','args'}}, nhận {sorted(node)}")
        op, args = node["op"], node["args"]
        if op not in OPS:
            raise CalcError(f"phép {op!r} không thuộc {OPS}")
        self.ops += 1
        if self.ops > MAX_OPS:
            raise CalcError(f"biểu thức vượt {MAX_OPS} phép tính")
        low, high = _ARITY[op]
        if not isinstance(args, list) or not low <= len(args) <= high:
            raise CalcError(f"phép {op!r} cần {low}..{high} đối số")
        parts = [self.node(a) for a in args]
        values, texts = [p[0] for p in parts], [p[1] for p in parts]
        value, text = _apply(op, values, texts)
        return value, (text if top or op == "floor" else f"({text})")

    def _ref(self, name: Any) -> tuple[Fraction, str]:
        key = str(name or "")
        operand = self.operands.get(key) if isinstance(self.operands, Mapping) else None
        problem = operand_problem(key, operand)
        if problem:
            raise CalcError(problem)
        if key not in self.refs:
            self.refs.append(key)
        value = fraction_of(operand["value"])
        return value, number_text(value)


def _apply(op: str, values: list[Fraction], texts: list[str]) -> tuple[Fraction, str]:
    if op == "+":
        return sum(values, Fraction(0)), " + ".join(texts)
    if op == "*":
        product = Fraction(1)
        for value in values:
            product *= value
        return product, " × ".join(texts)
    if op == "-":
        return values[0] - values[1], f"{texts[0]} − {texts[1]}"
    if op == "/":
        if values[1] == 0:
            raise CalcError("chia cho 0")
        return values[0] / values[1], f"{texts[0]} ÷ {texts[1]}"
    if op == "%":
        return values[0] * values[1] / 100, f"{texts[0]} × {texts[1]}%"
    inner = texts[0][1:-1] if texts[0].startswith("(") and texts[0].endswith(")") else texts[0]
    return Fraction(math.floor(values[0])), f"⌊{inner}⌋"


def evaluate(expr: Any, operands: Mapping[str, Any] | None) -> tuple[Fraction, str, tuple[str, ...]]:
    """``(total, formula without "= total", referenced operand names)``.

    Raises :class:`CalcError` on any unusable input — an unknown operator, a
    reference with no complete provenance, more than :data:`MAX_OPS` operators,
    a division by zero. Never returns a partial result.
    """
    walk = _Walk(operands or {})
    total, formula = walk.node(expr, top=True)
    if not walk.ops:
        raise CalcError("biểu thức không có phép tính nào (một con số không cần kb_calc)")
    return total, formula, tuple(walk.refs)


__all__ = [
    "MAX_ARGS", "MAX_OPS", "OPS", "SOURCES", "SOURCE_LOOKUP", "SOURCE_PASSAGE",
    "SOURCE_QUESTION", "CalcError", "as_number", "evaluate", "fraction_of",
    "number_text", "operand_problem",
]
