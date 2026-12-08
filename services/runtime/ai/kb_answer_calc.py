"""#2835 — the computed part of a KB answer, as CODE emits it (part 2 of OQ-24).

Harness components 3 (**Validation**) + 7 (**Orchestration**). The composer is never
asked to compute; this module decides, after the prose (part 1) is verified, what
the turn says about the arithmetic:

* **a proven total exists** (the table plan holds a calculator run the claim layer
  admits — for ``kb_calc``: operands proven + total re-computed) ⇒
  :func:`calc_part` returns the labelled :func:`kb_number_grounding.calculation_block`
  (the caller guards it with ``check_output`` before it ships);
* **showing is switched OFF** (owner 2026-12-09, #2871; ``AGENTOS_KB_CALC_DISPLAY``,
  default off, until #2882): every ``kb_calc`` run reaches this module refused
  (:func:`kb_number_operands.display_verdict`), so no block is built, no prose figure
  is grounded on it and ``done.calc_runs`` is empty. The turn falls into the next
  case — rule + sources + the gap line — and :attr:`CalcPart.withheld` says, for
  us, what each run's verdict was (``display_off`` = it would have shipped);
* **a calculation was ATTEMPTED and no proven total ships** (the planner called
  ``kb_calc`` and every run was refused — a formula left in DOUBT counts as refused,
  #2871 — or the output guard held the block) ⇒ the
  R-10 gap line (:func:`kb_persona.partial_gap_line` with
  :data:`kb_persona.CALC_GAP_ABOUT`) and the turn's reason ``calc_not_computed``
  (verdict stays ``answered`` — owner Q2; never a silent "answered");
* **the question only LOOKS like a calculation** (:func:`asks_a_calculation`, a
  word-shape guess that is also true of a plain lookup such as "làm 4 năm được bao
  nhiêu ngày") and nothing was attempted ⇒ NO line to the employee — a doubt is a
  visible note for us (metric stage :data:`STAGE_INTENT_ONLY`), never a wrong
  "chưa tính được" on a correct answer (ROOT: a gate fires only when certain);
* otherwise nothing changes.

Owner Q1 — the composer refuses although a proven ``kb_calc`` total exists (shown,
or withheld only by the switch — :func:`checked_calcs`):
(b) :func:`has_proven_calc` makes the composer prompt carry
``kb_answer_prompt.CALC_CONTEXT_NOTE`` up front; (a) if it still refuses,
:func:`fallback_text` builds part 1 from CODE — each passage operand's span quoted
with its ``[c:id]`` — which the caller re-verifies with the one verifier before it
ships with the block (or, switched off, with the gap line).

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
#: #2884 — the composer's own computed tail was cut (:mod:`kb_verify_derived`).
STAGE_DERIVED_CUT = "derived_cut"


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


def checked_calcs(turn: Any) -> tuple[number_grounding.ToolNumber, ...]:
    """The ``kb_calc`` runs that passed EVERY check: shown (:func:`proven_calcs`) or
    withheld only because showing is switched off."""
    from .kb_number_operands import REJECT_DISPLAY_OFF

    return tuple(n for n in number_grounding.from_turn(turn)
                 if n.tool == KB_CALC and n.calc_reject in ("", REJECT_DISPLAY_OFF))


def withheld(turn: Any) -> tuple[str, ...]:
    """Why each ``kb_calc`` run the plan kept is NOT shown — the verdict without its
    detail (``display_off``, ``unproven_formula``, a ``REJECT_*``), in plan order."""
    return tuple(str(n.calc_reject).partition(":")[0]
                 for n in number_grounding.from_turn(turn)
                 if n.tool == KB_CALC and n.calc_reject)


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
    """#2867/#2871: what the unit and structure checks could NOT judge in this
    turn's ``kb_calc`` formulas (sorted ``kb_number_operands.DOUBT_*``). Such a
    total is never shown (:data:`kb_number_operands.REJECT_DOUBT`); the kinds are
    read off the verdict of the run (the planner keeps a doubted run in the plan),
    so the turn can count and note them."""
    from .kb_number_operands import doubt_kinds

    kinds: set[str] = set()
    for number in number_grounding.from_turn(turn):
        kinds.update(doubt_kinds(number.calc_reject) if number.tool == KB_CALC else ())
    return tuple(sorted(kinds))


def has_proven_calc(turn: Any) -> bool:
    """Q1 (b): should the composer prompt carry the "system handles the figures, do
    not compute" context line? Also when the total is withheld by the switch: the
    composer must still not do the arithmetic itself."""
    return bool(checked_calcs(turn))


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
    #: #2867/#2871 — why a formula of this turn was withheld as unproven (doubt kinds).
    doubts: tuple[str, ...] = ()
    #: #2871 — the verdict of every kept ``kb_calc`` run that is not shown (shadow).
    withheld: tuple[str, ...] = ()

    def gap_line(self) -> str:
        return kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT) if self.gap else ""


def calc_part(turn: Any, hits: Sequence[dict[str, Any]], *, cited_ids: Sequence[int],
              question: str, derived: bool = False) -> CalcPart:
    """Part (2) for a VERIFIED answer: the labelled block, or the calculation gap.

    ``derived`` (#2884): the salvage dropped the composer's OWN computed sentences
    (:mod:`kb_verify_derived`) — a calculation was attempted, so with no proven block
    the gap is SAID, exactly as when the planner's run was refused."""
    plan = getattr(turn, number_grounding.TURN_ATTR, None)
    block = number_grounding.calculation_block(
        plan, source=_cited_source(hits, cited_ids), question=question)
    shadow = {"doubts": unit_doubts(turn), "withheld": withheld(turn)}
    if block is not None:
        return CalcPart(block=block, **shadow)
    if derived or getattr(plan, "calc_attempted", False):
        return CalcPart(gap=True, **shadow)
    return CalcPart(suspected=asks_a_calculation(question))


def fallback_text(turn: Any) -> str:
    """Q1 (a): part (1) built by CODE from the proven operands — or ``""``.

    One quoted line per PASSAGE operand of a checked ``kb_calc`` run (de-duplicated,
    plan order), each carrying its chunk's ``[c:id]`` marker: the span is a verbatim
    window of an admitted chunk (proven by the claim layer), so the caller's
    ``verify_answer`` can certify it like any composed sentence. A total whose
    operands are all lookups/question figures has no passage to quote ⇒ ``""`` and
    the turn stays a refusal.
    """
    lines: list[str] = []
    for number in checked_calcs(turn):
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
    "STAGE_BLOCK_GUARDED", "STAGE_DERIVED_CUT", "STAGE_INTENT_ONLY", "STAGE_NO_TOTAL", "CalcPart", "asks_a_calculation",
    "calc_part", "calc_runs", "checked_calcs", "fallback_text", "has_proven_calc", "proven_calcs", "unit_doubts", "withheld",
]
