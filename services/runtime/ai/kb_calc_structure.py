"""#2871 — does a ``kb_calc`` formula have the STRUCTURE the quoted text states?

Part of the CLAIM layer (harness component 3, **Validation**), called by the one
judge :func:`kb_number_operands.calc_verdict` after provenance and the unit check.
Those prove the figures exist and that no sum mixes two units; the tree is still
the MODEL's, and ci shipped unit-consistent formulas that are not the rule's:

* ``7 ÷ 5 = 1.4 lần`` for "làm 7 năm được mấy ngày phép" — a number of periods,
  not days, and not even a whole number of them;
* ``12 + 1 × (7 ÷ 5) = 13.4`` — the text says "cho MỖI 5 năm", so periods count whole;
* ``12 − 1 × ⌊7 ÷ 5⌋ = 11`` — the text says "CỘNG THÊM một ngày", the tree subtracts.

Three checks, each read off the operand's PROVEN span or the question with a closed
vocabulary (no rule template, no per-document case), each blocking ONLY when certain:

1. **whole periods** — a quotient of two figures of the same unit is a count of
   periods. When the divisor's span introduces it as a step ("mỗi/cứ/đủ/trọn 5
   năm") the count is of COMPLETE steps: a non-whole value that is not directly
   inside ``⌊⌋`` is refused. Without the step word it is a doubt.
2. **direction** — a figure the span introduces as an increment ("cộng thêm/tăng")
   that is accrued per period and SUBTRACTED from a figure that is not an increment
   is refused. The un-accrued cases ("16 − thêm 3" may be an honest inverse
   question; a "giảm/trừ" figure inside a sum) are a doubt.
3. **asked unit** — every "bao nhiêu/mấy <đơn vị>" of the question names a known
   unit and the formula's result has another known unit (days asked, a pure count
   or đồng computed) ⇒ refused: the total does not answer the question. A rate
   beside its amount, or any unknown, is not judged.

A doubt is not a proof either: :func:`kb_number_operands.calc_verdict` withholds
the total (``unproven_formula:<kinds>``) and the turn counts and notes the kinds.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from . import kb_calc_expr as expr_mod
from . import kb_number_operands as ops
from .eval.grounding import Claim, claim_unit, numeric_claim_occurrences

#: The words that introduce a figure as a STEP counted whole ("cho mỗi 5 năm",
#: "cứ đủ 5 năm", "trọn 12 tháng"), right before the figure.
_STEP_BEFORE = re.compile(r"(?<![^\W\d_])(?:mỗi|cứ|đủ|trọn|tròn)\s+$", re.IGNORECASE)
#: … as an increment / a decrement, right before the figure.
_UP_BEFORE = re.compile(r"(?<![^\W\d_])(?:thêm|tăng|cộng)\s+$", re.IGNORECASE)
_DOWN_BEFORE = re.compile(r"(?<![^\W\d_])(?<!ngoại )(?:trừ|giảm|bớt)(?:\s+đi)?\s+$",
                          re.IGNORECASE)
_ASKS = re.compile(r"bao\s+nhiêu|(?<![^\W\d_])mấy(?![^\W\d_])", re.IGNORECASE)
UP, DOWN = "+", "-"


def _lead_ins(operand: Mapping[str, Any]) -> list[str]:
    """The text before each occurrence of the operand's figure in its span."""
    from .kb_number_grounding import normalize_claim, number_token

    token = number_token(operand.get("value"))
    span = str(operand.get("span") or "")
    return [span[:claim.span[0]] for claim in numeric_claim_occurrences(span)
            if token and (normalize_claim(claim.value).lstrip("0") or "0") == token]


def _introduced(operand: Mapping[str, Any], pattern: re.Pattern[str]) -> bool:
    """Is the figure introduced by ``pattern`` at EVERY place the span states it?
    (two occurrences that disagree ⇒ not known ⇒ ``False``, never a guess)"""
    leads = _lead_ins(operand)
    return bool(leads) and all(pattern.search(lead) for lead in leads)


def _leaf(node: Any, operands: Mapping[str, Any]) -> Mapping[str, Any] | None:
    return operands[str(node["ref"])] if "ref" in node else None


def is_step(node: Any, operands: Mapping[str, Any]) -> bool:
    operand = _leaf(node, operands)
    return operand is not None and _introduced(operand, _STEP_BEFORE)


def _direction(node: Any, operands: Mapping[str, Any]) -> str | None:
    """The direction ONE term carries: its figures' "thêm"/"trừ" lead-in, through
    products only (a nested sum is judged on its own; a divisor carries none)."""
    operand = _leaf(node, operands)
    if operand is not None:
        if _introduced(operand, _UP_BEFORE):
            return UP
        return DOWN if _introduced(operand, _DOWN_BEFORE) else None
    op, args = node["op"], node["args"]
    if op in ("+", "-"):
        return None
    found = {_direction(a, operands) for a in (args[:1] if op in ("/", "floor") else args)}
    found.discard(None)
    return found.pop() if len(found) == 1 else None


def _per_period(node: Any, operands: Mapping[str, Any]) -> bool:
    """Is the term scaled by a count of steps (it holds ``x ÷ <a step figure>``)?"""
    if "ref" in node or node["op"] in ("+", "-"):
        return False
    if node["op"] == "/" and is_step(node["args"][1], operands):
        return True
    return any(_per_period(a, operands) for a in node["args"])


def _walk(node: Any, operands: Mapping[str, Any], doubts: set[str], *,
          floored: bool = False) -> None:
    if "ref" in node:
        return
    op, args = node["op"], node["args"]
    for arg in args:
        _walk(arg, operands, doubts, floored=op == "floor")
    if op == "/" and not floored:
        value = expr_mod.evaluate(node, operands)[0]
        units = [ops.node_unit(a, operands) for a in args]
        periods = units[0] == units[1] and units[0] not in (None, ops.UNIT_COUNT)
        if value.denominator != 1 and (periods or is_step(args[1], operands)):
            if periods and is_step(args[1], operands):
                raise ValueError(ops.REJECT_STEPS)
            doubts.add(ops.DOUBT_FRACTION)
    if op == "-" and _direction(args[1], operands) == UP \
            and _direction(args[0], operands) != UP:
        if _per_period(args[1], operands):
            raise ValueError(ops.REJECT_SIGN)
        doubts.add(ops.DOUBT_SIGN)
    if op == "+":
        directions = [_direction(a, operands) for a in args]
        if DOWN in directions and set(directions) != {DOWN}:
            doubts.add(ops.DOUBT_SIGN)


def asked_units(question: str) -> list[str | None]:
    """The unit after each "bao nhiêu"/"mấy" of the question, read with the ONE
    closed vocabulary (:func:`eval.grounding.claim_unit`); ``None`` = not a unit."""
    text = str(question or "")
    return [claim_unit(text, Claim(kind="numeric", value="", span=m.span()))
            for m in _ASKS.finditer(text)]


def _answers_another_unit(expr: Any, operands: Mapping[str, Any], question: str) -> bool:
    asked = asked_units(question)
    result = ops.node_unit(expr, operands)
    if not asked or None in asked or result is None or result in asked:
        return False
    return not any("/" in unit for unit in (result, *asked))     # a rate may be implied


def structure_check(expr: Any, operands: Mapping[str, Any],
                    question: str) -> tuple[str, tuple[str, ...]]:
    """``(reject, doubts)`` for a well-formed, unit-consistent expression: ``reject``
    ∈ ``kb_number_operands.REJECT_STEPS / REJECT_SIGN / REJECT_ASKED_UNIT`` or
    ``""``; ``doubts`` are what it could not judge (sorted ``DOUBT_*``)."""
    doubts: set[str] = set()
    try:
        _walk(expr, operands, doubts)
    except ValueError as exc:
        return str(exc), ()
    if _answers_another_unit(expr, operands, question):
        return ops.REJECT_ASKED_UNIT, ()
    return "", tuple(sorted(doubts))


__all__ = ["asked_units", "is_step", "structure_check"]
