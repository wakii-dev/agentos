"""#2835 — operand provenance + recompute for ``kb_calc`` (part of the CLAIM layer).

Split out of :mod:`.kb_number_grounding` only for its LOC budget; that module stays
the one door (:func:`~kb_number_grounding.from_plan` calls :func:`calc_verdict`,
:func:`~kb_number_grounding.tool_claims` reads the verdict,
:func:`~kb_number_grounding.calculation_block` renders with :func:`calc_line`).

A ``kb_calc`` total has NO numeric top-level argument, so the R-8 rule "a
calculator grounds when its numeric arguments do" would ground it vacuously. It is
judged on its operands instead, and admitted only when BOTH hold:

1. **every referenced operand is proven where it claims to come from** —

   ``passage``   its ``span`` occurs in admitted chunk ``chunk_id`` (whitespace
                 folded) and the span states ``value`` (digits, grouped thousands,
                 a percent, or a number word: "một ngày" ⇒ 1);
   ``question``  its ``span`` occurs in the employee's question and states ``value``;
   ``lookup``    an EARLIER quotable ``tbl_lookup`` row of the same plan returned
                 ``value`` and its ``evidence_span`` contains ``span``;

2. **the total re-computes** — the SAME evaluator
   (:func:`kb_calc_expr.evaluate`) run on the recorded arguments gives the recorded
   total. A tampered or drifted result is refused.

Provenance proves a figure EXISTS where it says; it does not prove it APPLIES to
the asker (RC #2835 §7). That is why the answer shows the formula with every
input's source (:func:`calc_line`) and the condition audit stays in the path.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, Sequence

from . import kb_calc_expr as expr_mod

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

KB_CALC = "kb_calc"

#: Why a ``kb_calc`` total was NOT admitted — bounded, for the log line only.
REJECT_INVALID = "calc_invalid"
REJECT_SPAN = "operand_span_not_in_source"
REJECT_VALUE = "operand_value_not_in_span"
REJECT_RECOMPUTE = "total_does_not_recompute"


def _fold(text: Any) -> str:
    return " ".join(str(text or "").split())


def readable_values(span: str) -> set[str]:
    """Figures a span STATES WHOLE — the SAME occurrence rule the operand menu is
    cut with (:func:`eval.grounding.numeric_claim_occurrences`: digits, grouped
    thousands, percents, number words; never a fragment of "1,5" or of a date), so
    the menu and this re-check cannot disagree on what a figure is."""
    from .eval.grounding import numeric_claim_occurrences
    from .kb_number_grounding import normalize_claim

    return {normalize_claim(c.value) for c in numeric_claim_occurrences(span)} - {""}


def _operand_reason(operand: Mapping[str, Any], *, evidence: Mapping[int, str],
                    question: str, lookups: Sequence[tuple[str, str]]) -> str:
    from .kb_number_grounding import number_token

    token = number_token(operand.get("value"))
    span = _fold(operand.get("span"))
    source = operand.get("source")
    if source == expr_mod.SOURCE_LOOKUP:
        ok = any(token == value and span in _fold(evidence_span)
                 for value, evidence_span in lookups)
        return "" if ok else REJECT_SPAN
    if source == expr_mod.SOURCE_QUESTION:
        holder = question
    else:
        chunk = operand.get("chunk_id")
        holder = evidence.get(chunk, "") if isinstance(chunk, int) else ""
    if not span or span not in _fold(holder):
        return REJECT_SPAN
    return "" if token and token in readable_values(span) else REJECT_VALUE


def calc_verdict(arguments: Mapping[str, Any], total: Any, *,
                 evidence: Mapping[int, str], question: str,
                 lookups: Sequence[tuple[str, str]]) -> str:
    """``""`` when the ``kb_calc`` run may ground its total, else the reject reason.

    ``evidence`` maps an ADMITTED chunk id to its text, ``question`` is the
    employee's (un-redacted) question, ``lookups`` the ``(value token,
    evidence_span)`` of the quotable row lookups executed BEFORE this run.
    """
    from .kb_number_grounding import number_token

    operands = arguments.get("operands") if isinstance(arguments, Mapping) else None
    try:
        recomputed, _formula, used = expr_mod.evaluate(
            (arguments or {}).get("expr"), operands if isinstance(operands, Mapping) else {})
    except expr_mod.CalcError:
        return REJECT_INVALID
    for name in used:
        reason = _operand_reason(operands[name], evidence=evidence, question=question,
                                 lookups=lookups)
        if reason:
            return reason
    if number_token(expr_mod.as_number(recomputed)) != number_token(total):
        return REJECT_RECOMPUTE
    return ""


def calc_line(formula: str, arguments: Mapping[str, Any]) -> str:
    """One block line for a GROUNDED ``kb_calc`` run: its formula + each input's source.

    Labels come from the operand's PROVEN ``source`` (not from token membership),
    so a figure the employee stated is never presented as the regulation's."""
    from .kb_number_grounding import SOURCE_ASKED, SOURCE_LOOKUP, SOURCE_PASSAGE

    labels = {expr_mod.SOURCE_PASSAGE: SOURCE_PASSAGE, expr_mod.SOURCE_LOOKUP: SOURCE_LOOKUP,
              expr_mod.SOURCE_QUESTION: SOURCE_ASKED}
    operands = arguments.get("operands") or {}
    _total, _f, used = expr_mod.evaluate(arguments.get("expr"), operands)
    inputs = [f"{expr_mod.number_text(operands[n]['value'])} ({labels[operands[n]['source']]})"
              for n in used]
    return f"• {formula}  [" + "; ".join(inputs) + "]"


def input_source(token: str, *, passage_claims: set[str], lookup_claims: set[str],
                 question_claims: set[str]) -> str | None:
    """The label for one ``tbl_*`` calculator input, or ``None`` when NOT grounded.

    A figure the regulation states, a figure an earlier row lookup produced, or a
    figure the user asked with — in that order of preference. ``None`` means the
    input has no legal source, so the block MUST NOT be built (degrade to part 1).
    (Moved verbatim from ``kb_number_grounding._input_source``.)
    """
    from .kb_number_grounding import SOURCE_ASKED, SOURCE_LOOKUP, SOURCE_PASSAGE

    if token in lookup_claims:
        return SOURCE_LOOKUP
    if token in passage_claims:
        return SOURCE_PASSAGE
    if token in question_claims:
        return SOURCE_ASKED
    return None


def formula_of(plan: Any, tool: str, field_name: str, value: Any) -> str:
    """The tool's own ``formula`` string for that run, if it emitted one.

    Read straight off the run result — the calculator writes it, so the block shows
    arithmetic the code produced, never arithmetic the model narrated.
    (Moved from ``kb_number_grounding._formula_of``.)
    """
    for run in getattr(plan, "results", ()) or ():
        result = getattr(run, "result", None) or {}
        if not isinstance(result, Mapping):
            continue
        if getattr(run, "tool", "") == tool and result.get(field_name) == value:
            return str(result.get("formula") or "")
    return ""


__all__ = [
    "KB_CALC", "REJECT_INVALID", "REJECT_RECOMPUTE", "REJECT_SPAN", "REJECT_VALUE",
    "calc_line", "calc_verdict", "formula_of", "input_source", "readable_values",
]
