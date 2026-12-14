"""#3144: the order number read on a «Chi tiết đơn hàng» picture (the 6–9 last digits of the order
code, e.g. ``8242925``) was always ``unverified`` (``code_crosscheck``): INC-03.1 / INC-03.2 gave
the image reads ``code_candidates = run_codes`` = only the 23-digit codes, and source (c) of
``code_verdict`` (spec ocr-core-quality R-5) can never match a 7-digit read against them.
Reproduced on TADS-68648 (ticket ``…8242925``, vision read ``8242925`` ⇒ unverified).

Fix (pack only, R-5 unchanged): ``s00b_ticket_facts.code_candidates`` = the 23-digit codes + the
6–9 digit tails of each; ``s02d_image_fields`` and ``s02d4_detail_reread`` take it. A tail of a
ticket code ⇒ verified; a number that is not a tail of any ticket code stays unverified.
Red when reverted: the wiring test and the verdict on the pack's candidates.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.extraction_validation import code_verdict
from services.runtime.specs.expr_engine import ExprEngine

ROOT = Path(__file__).resolve().parents[2]
W2 = ROOT / "services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json"
WORKFLOWS = ("wf_ams_inc_03_1", "wf_ams_inc_03_2")
TICKET = "99006239781794888242925"  # synthetic 23-digit code, tail 8242925
OTHER = "99059045461796836596711"  # synthetic, tail 6596711


def _steps(wid: str) -> dict:
    pack = json.loads(W2.read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == wid and w.get("version"))
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _candidates(wid: str, run_codes: list[str]) -> list[str]:
    """``s00b_ticket_facts`` derivations from ``run_codes`` on, evaluated by the real engine."""
    der = _steps(wid)["s00b_ticket_facts"]["params"]["derivations"]
    names = [d["as"] for d in der]
    col = {"run_codes": run_codes}
    engine = ExprEngine()
    for d in der[names.index("run_codes") + 1:names.index("code_candidates") + 1]:
        col[d["as"]] = engine.evaluate(d["expr"], {"col": col})
    return col["code_candidates"]


@pytest.mark.parametrize("wid", WORKFLOWS)
def test_the_order_number_reads_get_the_code_tails(wid):
    steps = _steps(wid)
    for sid in ("s02d_image_fields", "s02d4_detail_reread"):
        wired = json.dumps(steps[sid], ensure_ascii=False)
        assert '"code_candidates": "${s00b_ticket_facts.rows_derived.0.code_candidates}"' in wired, sid
    # the 23-digit code re-read keeps the 23-digit codes only
    assert '"code_candidates": "${s00b_ticket_facts.rows_derived.0.run_codes}"' in json.dumps(
        steps["s02d2_code_reread"], ensure_ascii=False)


@pytest.mark.parametrize("wid", WORKFLOWS)
def test_candidates_are_the_codes_and_their_6_to_9_digit_tails(wid):
    got = _candidates(wid, [TICKET, OTHER])
    assert TICKET in got and OTHER in got
    for n in range(6, 10):
        assert TICKET[-n:] in got and OTHER[-n:] in got
    assert TICKET[-5:] not in got and TICKET[-10:] not in got
    assert _candidates(wid, []) == []


@pytest.mark.parametrize("wid", WORKFLOWS)
def test_a_tail_of_a_ticket_code_is_verified_another_number_is_not(wid):
    cands = _candidates(wid, [TICKET])
    assert code_verdict("8242925", [], cands)[0] is True  # TADS-68648 shape
    assert code_verdict("6596711", [], cands)[0] is False  # not on this ticket ⇒ stays unverified
    assert code_verdict("8242925", [], [TICKET])[0] is False  # the old wiring (23-digit only)
