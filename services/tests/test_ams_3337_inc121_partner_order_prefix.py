"""#3337 (FADS-54119, wf_ams_inc_12_1 2.8.4): the partner image shows the ORDER code, cut at the tail.

Real run ``run_9e2452e62db64b58``: the partner chat says «booking ID : <order code, 24 digits> - …»
(the order code of the ticket). The workflow masks a lone run of 9+ digits before the extractor
reads the OCR text, but a run glued to «-» is no lone run, so the extractor read the CUT line of the
same chat (22 digits) as ``pending_txn_code``. (ii) compared that with ``==`` against the codes of
the order and its raw-text rescue (``rw``) looked only for PIS codes: ``ii_ok`` was false, the
image was dropped and the run asked for the partner image again although the chat held the code.

2.8.4: ``rw`` looks for every all-digit code of the order (``keys_num``: order code + PIS code), and a
cut code that is a prefix (>= 20 digits) of EXACTLY ONE of them matches. The codes below are
synthetic with the shape of the real ones; the expressions are the pack's own, run on the real
ExprEngine (the golden case ``c121_partner_chat_order_code_booking`` runs the whole workflow)."""
from __future__ import annotations

from functools import cache

import pytest

from services.runtime.specs.expr_engine import evaluate
from services.runtime.workforce_seed import load_pack
from services.tests._w3_inc121_doubles import BOOKING_CUT, BOOKING_ORDER, BOOKING_PIS, INC121

PACK_ID = "ams-w3-finance-reconciliation"
FILE = "a.png"
OTHER = BOOKING_ORDER[:-1] + "5"  # a second order code with the same 23-digit head


@cache
def _derivations() -> dict[str, str]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == INC121)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s04c_facts")
    return {d["as"]: d["expr"] for d in step["params"]["derivations"]}


def _ii_ok(codes: list[str], pending_txn_code: str, ocr: str = "", pis: list[str] | None = None,
           ) -> bool:
    """``part_check[0].ii_ok`` of one partner image, on the pack's own expressions."""
    expr = _derivations()
    pis = pis if pis is not None else []
    keys_all = codes + pis
    col = {"keys_all": keys_all, "pis_digits": [p for p in pis if p.isdigit()]}
    col["keys_num"] = evaluate(expr["keys_num"], {"col": col})
    col.update(
        part=[{"file": FILE, "handler": "XPLORI", "result": "bên mình chưa ghi nhận nhé",
               "txn": "***", "is_partner": "yes", "ii": True}],
        read=[{"file": FILE}], imgs=[{"filename": FILE}],
        ex=[{"extraction": {"data": {"pending_txn_code": pending_txn_code}}}],
        ocr=[{"document": {"text": ocr}}])
    rows = evaluate(expr["part_check"], {"col": col})
    assert len(rows) == 1
    return rows[0]["ii_ok"]


def _chat(*lines: str) -> str:
    return "\n".join(["CSKH XPLORI - FRT", *lines, "XPLORI: @FRT bên mình chưa ghi nhận nhé 14:21"])


def test_the_real_shape_the_cut_line_is_a_prefix_of_the_one_order_code():
    ocr = _chat(f"booking ID : {BOOKING_ORDER} - 16/12/2026 14:18:47", f"booking ID : {BOOKING_CUT}-")
    assert _ii_ok([BOOKING_ORDER], BOOKING_CUT, ocr, [BOOKING_PIS]) is True


def test_a_cut_code_alone_matches_when_the_raw_text_has_no_full_code():
    """The prefix rule on its own (no rescue from the raw text)."""
    assert _ii_ok([BOOKING_ORDER], BOOKING_CUT, _chat(f"booking ID : {BOOKING_CUT}-")) is True
    assert _ii_ok([BOOKING_ORDER], BOOKING_CUT, "", [BOOKING_PIS]) is True


def test_the_raw_text_rescues_a_code_the_extractor_got_wrong():
    """The ``rw`` rescue on its own: the order code (not only a PIS code) in the raw OCR text."""
    ocr = _chat(f"booking ID : {BOOKING_ORDER} - 16/12/2026 14:18:47")
    for wrong in ("2036194", "", "***", BOOKING_CUT[:12]):
        assert _ii_ok([BOOKING_ORDER], wrong, ocr, [BOOKING_PIS]) is True, wrong


def test_a_prefix_of_two_codes_is_ambiguous_and_still_asks():
    cut = BOOKING_ORDER[:22]
    assert OTHER.startswith(cut) and OTHER != BOOKING_ORDER
    assert _ii_ok([BOOKING_ORDER, OTHER], cut, _chat(f"booking ID : {cut}-")) is False
    # an order code and the PIS code of ANOTHER order sharing the head count as two codes too
    assert _ii_ok([BOOKING_ORDER], cut, "", [OTHER]) is False


def test_the_same_code_listed_twice_is_one_code():
    assert _ii_ok([BOOKING_ORDER, BOOKING_ORDER], BOOKING_CUT, "", [BOOKING_ORDER]) is True


def test_a_prefix_shorter_than_20_digits_does_not_match():
    assert _ii_ok([BOOKING_ORDER], BOOKING_ORDER[:19], _chat(f"booking ID : {BOOKING_ORDER[:19]}-")) is False
    assert _ii_ok([BOOKING_ORDER], BOOKING_ORDER[:20], "") is True  # the boundary: 20 digits


def test_a_digit_prefix_that_is_not_a_prefix_never_matches():
    wrong = BOOKING_ORDER[:10] + "9" * 12
    assert _ii_ok([BOOKING_ORDER], wrong, _chat(f"booking ID : {wrong}-"), [BOOKING_PIS]) is False
    assert _ii_ok([BOOKING_ORDER], BOOKING_ORDER[1:23], "", [BOOKING_PIS]) is False  # a middle slice


def test_a_code_with_letters_is_compared_with_equality_only():
    mock = "11201-MOCK-ORDER-1210001"
    keys = ["11201mockorder1210001"]
    assert _ii_ok(keys, "11201-MOCK-ORDER-1210001") is True  # unchanged: equal after normalising
    assert _ii_ok(keys, "11201mockorder12100", "") is False  # a prefix of a lettered code: no
    assert _ii_ok(keys, "11201mockorder12100", "", [BOOKING_PIS]) is False
    assert mock.lower().replace("-", "") == keys[0]


def test_equal_code_still_matches_as_before():
    assert _ii_ok([BOOKING_ORDER], BOOKING_ORDER) is True
    assert _ii_ok([BOOKING_ORDER], BOOKING_PIS, "", [BOOKING_PIS]) is True
    assert _ii_ok([BOOKING_ORDER], "99999") is False


@pytest.mark.parametrize("name", ["keys_num", "part_check"])
def test_the_changed_expressions_stay_under_the_engine_limit(name):
    from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH
    assert len(_derivations()[name]) < MAX_EXPRESSION_LENGTH


def test_only_inc_12_1_changed_in_the_pack_and_the_version_is_bumped():
    pack = load_pack(PACK_ID)
    assert next(w for w in pack["workflows"] if w["id"] == INC121)["version"] == "2.9.2"
    for wf in pack["workflows"]:
        if wf["id"] == INC121:
            continue
        steps = {s["id"]: s for s in wf["definition"]["steps"]}
        step = steps.get("s04c_facts")
        if step:
            assert "keys_num" not in {d["as"] for d in step["params"].get("derivations", [])}, wf["id"]
