"""#2835 — operand provenance + recompute for ``kb_calc`` (part of the CLAIM layer).

Split out of :mod:`.kb_number_grounding` only for its LOC budget; that module stays
the one door (:func:`~kb_number_grounding.from_plan` calls :func:`calc_verdict`,
:func:`~kb_number_grounding.tool_claims` reads the verdict,
:func:`~kb_number_grounding.calculation_block` renders with :func:`calc_line`).

A ``kb_calc`` total has NO numeric top-level argument, so the R-8 rule "a
calculator grounds when its numeric arguments do" would ground it vacuously. It is
judged on its operands instead, and admitted only when ALL FIVE hold:

1. **every referenced operand is proven where it claims to come from** —

   ``passage``   its ``span`` occurs in admitted chunk ``chunk_id`` (whitespace
                 folded) and the span states ``value`` (digits, grouped thousands,
                 a percent, or a number word: "một ngày" ⇒ 1);
   ``question``  its ``span`` occurs in the employee's question and states ``value``;
   ``lookup``    an EARLIER quotable ``tbl_lookup`` row of the same plan returned
                 ``value`` and its ``evidence_span`` contains ``span``;

2. **no sum adds figures of two different units** (#2867, :func:`unit_check`) —
   the tree is the MODEL's, and proven operands in a wrong structure still give a
   wrong number "with sources": ``12 ngày + (một ngày + ⌊7 năm ÷ 5 năm⌋)`` = 14
   where the rule says 13. Units are read with one closed vocabulary
   (:func:`eval.grounding.claim_unit`); a ratio of two same-unit figures, a percent
   or a count of times is a pure count, which may scale a quantity (``×``) but
   never be an addend beside one. :data:`REJECT_UNITS` ONLY when both units are
   KNOWN and differ; a sum with an unknown unit is a doubt (condition 4), never
   silent (ROOT). This is a necessary condition, not a proof the
   formula is the rule's (a missing ``⌊⌋`` or a wrong sign is unit-consistent);

3. **the formula has the structure the quoted text states** (#2871,
   :func:`kb_calc_structure.structure_check`) — periods the span counts whole are
   inside ``⌊⌋``, an accrued "cộng thêm" figure is not subtracted, and the result
   has the unit the question asks for. Certain ⇒ refused; unsure ⇒ a doubt;

4. **nothing is left in doubt** (#2871, owner 2026-12-09) — a formula the unit or
   structure check could NOT judge is not proven, so its total is never shown: the
   verdict is :data:`REJECT_DOUBT` with the doubt kinds
   (``unproven_formula:unit_product``). The employee sees the "chưa tính được" gap
   line; the kinds are counted and noted on the turn (:func:`doubt_kinds`). No
   repair turn is spent on a doubt (:func:`repair_hint`);

5. **the total re-computes** — the SAME evaluator
   (:func:`kb_calc_expr.evaluate`) run on the recorded arguments gives the recorded
   total. A tampered or drifted result is refused.

**Showing is switched OFF (owner 2026-12-09, #2871).** Three rounds of checks still
admitted wrong totals (``12 × ⌊7 ÷ 12⌋ = 0``) and withheld right ones, so until rule
templates built by code replace model-built formulas (#2882), NO ``kb_calc`` total is
shown: :func:`display_verdict` — the one door the answer path reads
(:func:`kb_number_grounding.from_plan`) — turns an admitted total into
:data:`REJECT_DISPLAY_OFF` unless ``AGENTOS_KB_CALC_DISPLAY`` is on. :func:`calc_verdict`
itself keeps judging (shadow), so the turn still records what WOULD have shipped.

Provenance proves a figure EXISTS where it says; it does not prove it APPLIES to
the asker (RC #2835 §7). That is why the answer shows the formula with every
input's source (:func:`calc_line`) and the condition audit stays in the path.
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
from collections.abc import Iterator, Mapping
from typing import Any, Sequence

from . import kb_calc_expr as expr_mod
from .eval.grounding import UNIT_COUNT

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

KB_CALC = "kb_calc"

#: Why a ``kb_calc`` total was NOT admitted — bounded, for the log line only.
REJECT_INVALID = "calc_invalid"
REJECT_SPAN = "operand_span_not_in_source"
REJECT_VALUE = "operand_value_not_in_span"
REJECT_RECOMPUTE = "total_does_not_recompute"
#: #2867 — a ``+``/``−`` whose addends carry two DIFFERENT known units (a pure
#: count beside a quantity, days beside years): the formula is not the rule's.
REJECT_UNITS = "adds_figures_of_different_units"
#: Why a sum could not be unit-checked (bounded: the metric label + the turn note).
DOUBT_UNREADABLE = "unreadable_unit"      # an addend whose unit the span does not give
DOUBT_PRODUCT = "unit_product"            # an addend that is an unnamed product
DOUBT_RATE = "rate_beside_amount"         # "đ mỗi ngày" added to "đ"
#: #2871 — the formula is unit-consistent but NOT the structure the text states.
REJECT_STEPS = "whole_periods_need_floor"            # "mỗi 5 năm": 7 ÷ 5 outside ⌊⌋
REJECT_SIGN = "subtracts_an_accrued_increment"       # "cộng thêm …" × periods, subtracted
REJECT_ASKED_UNIT = "result_unit_is_not_the_asked_unit"   # days asked, a count computed
DOUBT_FRACTION = "fractional_count"       # a non-whole count, no step word in the span
DOUBT_SIGN = "sign_against_wording"       # "thêm" subtracted / "trừ" added, not accrued
#: #2871 — the formula could not be fully judged: ``unproven_formula:<kind>,<kind>``.
REJECT_DOUBT = "unproven_formula"
DOUBT_KINDS = (DOUBT_FRACTION, DOUBT_PRODUCT, DOUBT_RATE, DOUBT_SIGN, DOUBT_UNREADABLE)
#: An ADMITTED total the answer path must still not show: display is switched off.
REJECT_DISPLAY_OFF = "display_off"
#: What the planner hands back for ONE repair turn — CERTAIN rejects only. A doubt
#: gets none: a hint written from a doubt ("dùng floor") steered the model into
#: ``12 × ⌊7 ÷ 12⌋ = 0``, a formula every check then admitted (review of !1258).
_HINTS = {
    REJECT_UNITS: "chỉ cộng/trừ các số cùng đơn vị; số lần phải nhân với mức mỗi lần",
    REJECT_STEPS: "số chu kỳ trọn (\"cho mỗi N…\") phải làm tròn xuống: floor(a / N)",
    REJECT_SIGN: "văn bản ghi \"cộng thêm/tăng\" thì phải cộng, không trừ",
    REJECT_ASKED_UNIT: "kết quả phải có đúng đơn vị câu hỏi đang hỏi (vd số ngày), "
                       "không phải số lần hay đơn vị khác",
}


def doubt_kinds(verdict: Any) -> tuple[str, ...]:
    """The doubt kinds a :data:`REJECT_DOUBT` verdict names; any other verdict ⇒ ``()``."""
    head, _sep, tail = str(verdict or "").partition(":")
    named = tail.split(",") if head == REJECT_DOUBT else ()
    return tuple(kind for kind in DOUBT_KINDS if kind in named)


def repair_hint(verdict: str) -> str:
    """What the planner hands back for its ONE repair turn, or ``""`` when there is
    nothing to repair: an admitted run, and a run left in DOUBT (kept in the plan so
    the answer path can record the kinds — it is never shown)."""
    if not verdict or doubt_kinds(verdict):
        return ""
    return f"{verdict} — {_HINTS[verdict]}" if verdict in _HINTS else verdict


_JUDGE_ONLY: contextvars.ContextVar[bool] = contextvars.ContextVar("kb_calc_judge", default=False)


@contextlib.contextmanager
def judge_only() -> Iterator[None]:
    """For an EVAL lane that measures the judge, not what an employee is shown
    (``eval.kb_tool_calc``): inside, :func:`display_verdict` is :func:`calc_verdict`.
    Never used on the answer path."""
    token = _JUDGE_ONLY.set(True)
    try:
        yield
    finally:
        _JUDGE_ONLY.reset(token)


def display_verdict(arguments: Mapping[str, Any], total: Any, **proof: Any) -> str:
    """:func:`calc_verdict` as the ANSWER path reads it: ``""`` only when the total is
    proven AND showing is switched on; a proven total with the switch off is
    :data:`REJECT_DISPLAY_OFF`, so nothing downstream builds a block from it, grounds
    prose on it or ships it in ``done.calc_runs``."""
    from services.api.config_tunables import get_kb_calc_display_enabled

    verdict = calc_verdict(arguments, total, **proof)
    shown = _JUDGE_ONLY.get() or get_kb_calc_display_enabled()
    return verdict if verdict or shown else REJECT_DISPLAY_OFF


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


def operand_unit(operand: Mapping[str, Any]) -> str | None:
    """The unit an operand's span writes for its figure, read with the ONE closed
    vocabulary (:func:`eval.grounding.claim_unit`): "12 ngày" / "một ngày" ⇒
    ``ngày``, "30.000đ" / "30.000 VNĐ" ⇒ ``đ``, "30.000 đồng mỗi ngày" ⇒ ``đ/ngày``,
    "20%" / "20 phần trăm" / "2 lần" ⇒ :data:`UNIT_COUNT`. ``None`` = unknown: no listed unit follows the figure, or
    the value occurs in the span with two different units."""
    from .eval.grounding import claim_unit, numeric_claim_occurrences
    from .kb_number_grounding import normalize_claim, number_token

    token = number_token(operand.get("value"))
    span = str(operand.get("span") or "")
    units = {claim_unit(span, claim) for claim in numeric_claim_occurrences(span)
             if token and (normalize_claim(claim.value).lstrip("0") or "0") == token}
    units.discard(None)
    return units.pop() if len(units) == 1 else None


#: Internal: the unit of a product the algebra cannot name (two quantities that are
#: not a rate and its base). Not a doubt by itself — only when it reaches a sum.
_PRODUCT = "×"


def _divide(a: str | None, b: str | None) -> str | None:
    if a is None or b is None or _PRODUCT in (a, b):
        return _PRODUCT if _PRODUCT in (a, b) else None
    if a == b:
        return UNIT_COUNT
    if b == UNIT_COUNT:
        return a
    if a == UNIT_COUNT:
        return None
    if b == f"{a}/{b.rpartition('/')[2]}":     # amount ÷ its rate = the base
        return b.rpartition("/")[2]
    return f"{a}/{b}" if "/" not in a + b else None


def _multiply(units: list[str | None]) -> str | None:
    scaled = [u for u in units if u != UNIT_COUNT]      # a count only scales
    if not scaled:
        return UNIT_COUNT
    if len(scaled) == 1:
        return scaled[0]
    if None in scaled:
        return None
    if len(scaled) == 2:
        for rate, base in (scaled, scaled[::-1]):       # đ/ngày × ngày = đ
            if "/" in rate and rate.rpartition("/")[2] == base:
                return rate.rpartition("/")[0]
    return _PRODUCT


def _rate_beside_its_amount(known: set[str]) -> bool:
    if len(known) != 2:
        return False
    amount, rate = sorted(known, key=len)
    return amount != UNIT_COUNT and rate.rpartition("/")[0] == amount


def _node_unit(node: Any, operands: Mapping[str, Any], doubts: set[str]) -> str | None:
    """Unit of one (already evaluated, so well-formed) node. Raises ``ValueError``
    on the CERTAIN mismatch — one sum, two different known units; collects into
    ``doubts`` what it could not judge."""
    if "ref" in node:
        return operand_unit(operands[str(node["ref"])])
    op = node["op"]
    units = [_node_unit(arg, operands, doubts) for arg in node["args"]]
    if op in ("floor", "%"):          # ⌊x⌋ and "p percent of x" keep x's unit
        return units[0]
    if op == "/":
        return _divide(units[0], units[1])
    if op == "*":
        return _multiply(units)
    known = {u for u in units if u not in (None, _PRODUCT)}
    if _rate_beside_its_amount(known):
        doubts.add(DOUBT_RATE)        # "đ mỗi ngày" beside "đ": the "per" may be implied
        return None
    if len(known) > 1:
        raise ValueError(REJECT_UNITS)
    if _PRODUCT in units:
        doubts.add(DOUBT_PRODUCT)
    if None in units:
        doubts.add(DOUBT_UNREADABLE)
    return units[0] if known and len(set(units)) == 1 else None


def unit_check(expr: Any, operands: Mapping[str, Any]) -> tuple[str, tuple[str, ...]]:
    """``(reject, doubts)`` for a well-formed expression: ``reject`` is
    :data:`REJECT_UNITS` when a sum adds figures of two different known units, else
    ``""``; ``doubts`` are the sums it could NOT judge (sorted ``DOUBT_*``). A doubt
    is not a proof: :func:`calc_verdict` withholds the total (:data:`REJECT_DOUBT`)
    and the turn counts and notes the kinds (:func:`kb_turn_outcome.park_calc_doubt`)."""
    doubts: set[str] = set()
    try:
        _node_unit(expr, operands, doubts)
    except ValueError:
        return REJECT_UNITS, ()
    return "", tuple(sorted(doubts))


def node_unit(node: Any, operands: Mapping[str, Any]) -> str | None:
    """The KNOWN unit of a sub-expression, else ``None`` (unknown, an unnamed
    product, or a sum the unit check refuses)."""
    try:
        unit = _node_unit(node, operands, set())
    except ValueError:
        return None
    return None if unit == _PRODUCT else unit


def unit_problem(expr: Any, operands: Mapping[str, Any]) -> str:
    """The reject half of :func:`unit_check`."""
    return unit_check(expr, operands)[0]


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
    if unit_problem(arguments.get("expr"), operands):
        return REJECT_UNITS
    from .kb_calc_structure import structure_check

    structure, doubts = structure_check(arguments.get("expr"), operands, question)
    if structure:
        return structure
    if number_token(expr_mod.as_number(recomputed)) != number_token(total):
        return REJECT_RECOMPUTE
    doubts = sorted({*doubts, *unit_check(arguments.get("expr"), operands)[1]})
    return f"{REJECT_DOUBT}:{','.join(doubts)}" if doubts else ""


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
    "DOUBT_FRACTION", "DOUBT_KINDS", "DOUBT_PRODUCT", "DOUBT_RATE", "DOUBT_SIGN",
    "DOUBT_UNREADABLE", "KB_CALC", "REJECT_ASKED_UNIT", "REJECT_DISPLAY_OFF", "REJECT_DOUBT",
    "REJECT_INVALID", "display_verdict", "judge_only", "repair_hint", "REJECT_RECOMPUTE", "REJECT_SIGN", "REJECT_SPAN",
    "REJECT_STEPS", "REJECT_UNITS", "REJECT_VALUE", "UNIT_COUNT", "calc_line", "calc_verdict",
    "doubt_kinds", "formula_of", "input_source", "node_unit", "operand_unit", "readable_values",
    "unit_check", "unit_problem",
]
