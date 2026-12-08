"""Golden scorer — the key facts of a turn whose answer is a COMPUTED total (#2871).

Split out of :mod:`.kb_golden_score` (at its 500-LOC budget). A golden turn that
carries ``expect.derivation`` ("15 ngày - 4 ngày = 11 ngày") expects a figure the
product must CALCULATE; its ``key_facts`` are that total.

Showing a ``kb_calc`` total is switched off in the product (owner 2026-12-09,
``AGENTOS_KB_CALC_DISPLAY``, default OFF — the SAME switch is read here, so the
scorer and the product cannot disagree on what is expected). While it is off the
intended behaviour of such a turn is NOT "nothing to check"; it is:

* the reply says the calculation gap (:data:`kb_persona.CALC_GAP_ABOUT`, the copy
  :func:`kb_persona.partial_gap_line` writes), and
* the reply does NOT state the computed total — a hit of any of its key facts is a
  total that reached the employee although nothing may show one.

Both are folded into the turn's fact counts as ONE expected fact (met / not met), so
every existing consumer — strict chain accuracy, key-fact recall, the report — sees
a wrong turn as wrong without a second pass/fail channel. With the switch on, the
turn is scored like any other: its key facts are required.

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


def fact_counts(expect: dict[str, Any], reply: str) -> dict[str, Any]:
    """``key_facts_total`` / ``key_facts_hit`` / ``key_facts_missing`` (+ the two
    computed-turn observations) for one turn's expectation and reply."""
    facts = list(expect.get("key_facts") or [])
    hits, missing = gt.fact_recall(facts, reply)
    row: dict[str, Any] = {"computed_total_shown": None, "calc_gap_said": None}
    if expect.get("derivation") and not get_kb_calc_display_enabled():
        shown = bool(facts) and hits > 0
        said = gt.strip_diacritics(kb_persona.CALC_GAP_ABOUT).lower() \
            in gt.strip_diacritics(reply).lower()
        problems = [text for bad, text in ((shown, TOTAL_SHOWN), (not said, MISSING_GAP))
                    if bad]
        facts, hits, missing = ["no computed total + gap line"], int(not problems), problems
        row = {"computed_total_shown": shown, "calc_gap_said": said}
    return {**row, "key_facts_total": len(facts), "key_facts_hit": hits,
            "key_facts_recall": round(hits / len(facts), 4) if facts else None,
            "key_facts_missing": missing[:5]}


__all__ = ["MISSING_GAP", "TOTAL_SHOWN", "fact_counts"]
