"""#2835 — the computed part of a KB answer, as CODE emits it (part 2 of OQ-24).

Harness components 3 (**Validation**) + 7 (**Orchestration**). The composer is never
asked to compute; this module decides, after the prose (part 1) is verified, what
the turn says about the arithmetic:

* **a proven total exists** (the table plan holds a calculator run the claim layer
  admits — for ``kb_calc``: operands proven + total re-computed) ⇒
  :func:`calc_part` returns the labelled :func:`kb_number_grounding.calculation_block`
  (the caller guards it with ``check_output`` before it ships);
* **a calculation was ATTEMPTED and no proven total ships** (the planner called
  ``kb_calc`` and every run was refused, or the output guard held the block) ⇒ the
  R-10 gap line (:func:`kb_persona.partial_gap_line` with
  :data:`kb_persona.CALC_GAP_ABOUT`) and the turn's reason ``calc_not_computed``
  (verdict stays ``answered`` — owner Q2; never a silent "answered");
* **the question only LOOKS like a calculation** (:func:`asks_a_calculation`, a
  word-shape guess that is also true of a plain lookup such as "làm 4 năm được bao
  nhiêu ngày") and nothing was attempted ⇒ NO line to the employee — a doubt is a
  visible note for us (metric stage :data:`STAGE_INTENT_ONLY`), never a wrong
  "chưa tính được" on a correct answer (ROOT: a gate fires only when certain);
* otherwise nothing changes.

Owner Q1 — the composer refuses although a proven ``kb_calc`` total exists:
(b) :func:`has_proven_calc` makes the composer prompt carry
``kb_answer_prompt.CALC_CONTEXT_NOTE`` up front; (a) if it still refuses,
:func:`fallback_text` builds part 1 from CODE — each passage operand's span quoted
with its ``[c:id]`` — which the caller re-verifies with the one verifier before it
ships with the block.

"Looks like a calculation" is STRUCTURE, not topic (ADR-0080 §Decision 2): a
quantity interrogative ("bao nhiêu", "mấy") together with a stated number or a
comparison/aggregation word ("hơn", "tổng", "cộng", "chênh", "lần"). It only feeds
the metric; what the employee is told depends on what the planner actually did.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from . import kb_calc_expr as expr_mod
from . import kb_number_grounding as number_grounding
from . import kb_persona

_HOW_MANY = re.compile(r"bao nhiêu|\bmấy\b", re.IGNORECASE)
_AGGREGATE = re.compile(r"\bhơn\b|\btổng\b|\bcộng\b|\bchênh\b|\blần\b", re.IGNORECASE)
_DIGIT = re.compile(r"\d")

KB_CALC = "kb_calc"
STAGE_NO_TOTAL = "no_total"
STAGE_BLOCK_GUARDED = "block_guarded"
STAGE_INTENT_ONLY = "intent_only"


def asks_a_calculation(question: str) -> bool:
    """Does the question LOOK like it needs a computed figure? (structural guess —
    observability only, never shown to the employee on its own)"""
    text = str(question or "")
    return bool(_HOW_MANY.search(text)) and bool(
        _DIGIT.search(text) or _AGGREGATE.search(text))


def proven_calcs(turn: Any) -> tuple[number_grounding.ToolNumber, ...]:
    """This turn's ``kb_calc`` totals whose operands are proven and total re-computes."""
    return tuple(n for n in number_grounding.from_turn(turn)
                 if n.tool == KB_CALC and n.calc_reject == "")


#: The operand keys a ``done.calc_runs`` entry carries — exactly the provenance
#: :func:`kb_number_operands.calc_verdict` re-checks, nothing else.
_RUN_OPERAND_KEYS = ("value", "source", "chunk_id", "span")


def calc_runs(turn: Any) -> list[dict[str, Any]]:
    """#2863: this turn's PROVEN ``kb_calc`` runs for the ``done`` frame.

    One entry per :func:`proven_calcs` run — ``{expr, operands{name: {value, source,
    chunk_id, span}}, total}`` — so a reader outside the process (the golden scorer)
    can re-judge the code-built block with the SAME :func:`kb_number_operands.calc_verdict`
    instead of trusting it. A ``question`` span is the employee's own words: it goes
    through THIS turn's redactor (no redactor ⇒ the span is dropped, so the run
    simply cannot be re-proven — fail-closed, never a raw question on the wire).
    Only the operands the expression USES are shipped (data minimisation: an unused
    model-written operand is neither proven nor needed by the re-check).
    """
    red = getattr(turn, "red", None)
    runs: list[dict[str, Any]] = []
    for number in proven_calcs(turn):
        arguments = number.arguments or {}
        given = arguments.get("operands") or {}
        _total, _formula, used = expr_mod.evaluate(arguments.get("expr"), given)
        operands: dict[str, dict[str, Any]] = {}
        for name in used:
            operand = given[name]
            item = {k: operand.get(k) for k in _RUN_OPERAND_KEYS if k in operand}
            if operand.get("source") == expr_mod.SOURCE_QUESTION:
                item["span"] = red.redact_text(str(operand.get("span") or "")) \
                    if red is not None else ""
            operands[str(name)] = item
        runs.append({"expr": arguments.get("expr"), "operands": operands,
                     "total": number.value})
    return runs


def unit_doubts(turn: Any) -> tuple[str, ...]:
    """#2867: what the unit check could NOT judge in this turn's proven ``kb_calc``
    formulas (sorted ``kb_number_operands.DOUBT_*``) — a doubt ships, visibly."""
    from .kb_number_operands import unit_check

    kinds: set[str] = set()
    for number in proven_calcs(turn):
        arguments = number.arguments or {}
        kinds.update(unit_check(arguments.get("expr"), arguments.get("operands") or {})[1])
    return tuple(sorted(kinds))


def has_proven_calc(turn: Any) -> bool:
    """Q1 (b): should the composer prompt carry the "system computes" context line?"""
    return bool(proven_calcs(turn))


def _cited_source(hits: Sequence[dict[str, Any]], cited_ids: Sequence[int]) -> str:
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    return " \n ".join(str(by_id[c].get("text") or "") for c in cited_ids if c in by_id)


@dataclass(frozen=True)
class CalcPart:
    """``block`` = the code-built calculation block to append (or ``None``);
    ``gap`` = a calculation was ATTEMPTED and no proven total ships (said to the
    employee); ``suspected`` = the question only looks like one (counted, not said)."""

    block: str | None = None
    gap: bool = False
    suspected: bool = False
    #: #2867 — sums of the shipped formulas whose units could not be checked.
    doubts: tuple[str, ...] = ()

    def gap_line(self) -> str:
        return kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT) if self.gap else ""


def calc_part(turn: Any, hits: Sequence[dict[str, Any]], *, cited_ids: Sequence[int],
              question: str) -> CalcPart:
    """Part (2) for a VERIFIED answer: the labelled block, or the calculation gap."""
    plan = getattr(turn, number_grounding.TURN_ATTR, None)
    block = number_grounding.calculation_block(
        plan, source=_cited_source(hits, cited_ids), question=question)
    if block is not None:
        return CalcPart(block=block, doubts=unit_doubts(turn))
    if getattr(plan, "calc_attempted", False):
        return CalcPart(gap=True)
    return CalcPart(suspected=asks_a_calculation(question))


def fallback_text(turn: Any) -> str:
    """Q1 (a): part (1) built by CODE from the proven operands — or ``""``.

    One quoted line per PASSAGE operand of a proven ``kb_calc`` run (de-duplicated,
    plan order), each carrying its chunk's ``[c:id]`` marker: the span is a verbatim
    window of an admitted chunk (proven by the claim layer), so the caller's
    ``verify_answer`` can certify it like any composed sentence. A total whose
    operands are all lookups/question figures has no passage to quote ⇒ ``""`` and
    the turn stays a refusal.
    """
    lines: list[str] = []
    for number in proven_calcs(turn):
        operands = (number.arguments or {}).get("operands") or {}
        for operand in operands.values():
            if operand.get("source") != "passage":
                continue
            line = f'- "{" ".join(str(operand.get("span") or "").split())}" ' \
                   f'[c:{int(operand["chunk_id"])}]'
            if line not in lines:
                lines.append(line)
    return "\n".join(lines)


__all__ = [
    "STAGE_BLOCK_GUARDED", "STAGE_INTENT_ONLY", "STAGE_NO_TOTAL", "CalcPart", "asks_a_calculation",
    "calc_part", "calc_runs", "fallback_text", "has_proven_calc", "proven_calcs", "unit_doubts",
]
