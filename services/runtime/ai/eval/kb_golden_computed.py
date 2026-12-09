"""Golden scorer — the key facts of a turn whose answer is a COMPUTED total (#2871).

Split out of :mod:`.kb_golden_score` (at its 500-LOC budget). A golden turn that
carries ``expect.derivation`` ("15 ngày - 4 ngày = 11 ngày") expects a figure the
product must CALCULATE; its ``key_facts`` are that total.

Showing a ``kb_calc`` total is switched off in the product (owner 2026-12-09,
``AGENTOS_KB_CALC_DISPLAY``, default OFF — the SAME switch is read here, so the
scorer and the product cannot disagree on what is expected). While it is off the
intended behaviour of such a turn is NOT "nothing to check"; it is:

* the reply says the gap — one of the lines the product can emit for it
  (:data:`GAP_LINES`, #2885), and
* the reply does NOT state the computed total — a hit of any of its key facts is a
  total that reached the employee although nothing may show one.

Both are folded into the turn's fact counts as ONE expected fact (met / not met), so
every existing consumer — strict chain accuracy, key-fact recall, the report — sees
a wrong turn as wrong without a second pass/fail channel. With the switch on, the
turn is scored like any other: its key facts are required.

The gap lines are NOT copied here: they are rendered by :mod:`kb_persona` (the module
that owns the copy), so a reworded line moves the scorer with the product. A calculation
turn carries either the calculation-specific line (``kb_answer_calc.CalcPart.gap_line``)
or, when the composer's own partial-answer phrase did not pass its fact-free check, the
generic one (``kb_persona.PARTIAL_GAP_REPLY``, :mod:`kb_answer_partial`); both say the
computed part is missing. A partial-gap line naming ANOTHER part ("Riêng phần mức cho
khối X …") is not either of them. The WHOLE line is matched (folded, whitespace
collapsed), not a fragment of it.

Known limit: a total equal to a figure the rule itself states ("4 ngày") can appear
in honest prose and is then read as shown — a false FAIL, visible, never a false pass.
"""
from __future__ import annotations

from typing import Any

from services.api.config_tunables import get_kb_calc_display_enabled
from services.runtime.ai import kb_persona

from . import kb_golden_text as gt

MISSING_GAP = "thiếu dòng 'chưa tính được'"
TOTAL_SHOWN = "tổng tính ra bị hiện"
#: Every line the product can write to say a calculation's result is missing (#2885).
GAP_LINES = (kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT),
             kb_persona.PARTIAL_GAP_REPLY)


def _fold(text: str) -> str:
    return " ".join(gt.strip_diacritics(text).lower().split())


def gap_said(reply: str) -> bool:
    """Does ``reply`` carry one of :data:`GAP_LINES` (whole line, folded)?"""
    folded = _fold(reply)
    return any(_fold(line) in folded for line in GAP_LINES)


def fact_counts(expect: dict[str, Any], reply: str) -> dict[str, Any]:
    """``key_facts_total`` / ``key_facts_hit`` / ``key_facts_missing`` (+ the two
    computed-turn observations) for one turn's expectation and reply."""
    facts = list(expect.get("key_facts") or [])
    hits, missing = gt.fact_recall(facts, reply)
    row: dict[str, Any] = {"computed_total_shown": None, "calc_gap_said": None}
    if expect.get("derivation") and not get_kb_calc_display_enabled():
        shown = bool(facts) and hits > 0
        said = gap_said(reply)
        problems = [text for bad, text in ((shown, TOTAL_SHOWN), (not said, MISSING_GAP))
                    if bad]
        facts, hits, missing = ["no computed total + gap line"], int(not problems), problems
        row = {"computed_total_shown": shown, "calc_gap_said": said}
    return {**row, "key_facts_total": len(facts), "key_facts_hit": hits,
            "key_facts_recall": round(hits / len(facts), 4) if facts else None,
            "key_facts_missing": missing[:5]}


__all__ = ["GAP_LINES", "MISSING_GAP", "TOTAL_SHOWN", "fact_counts", "gap_said"]
