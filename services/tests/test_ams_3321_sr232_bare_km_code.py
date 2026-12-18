"""#3321 (FADS-54331, AMS 18/12) — SR-23.2: a bare promotion code the requester comments counts.

The requester answered ``KM-1226-0065`` alone in a comment. The W1 gate (``ams_required_fields``,
``km-\\d{4}-\\d{3}`` with no word boundary) found it, so the ticket was "complete"; but
``s00b_ticket_facts.text_codes`` used ``\\bkm-\\d{4}-\\d{3}\\b`` and a 4-digit tail broke the boundary, so
the run read no code and wrote «CTKM cần kiểm tra: ticket không nêu». Same class as SR-22.2 #3189: read
every ``KM-<digits>-<digits>`` and let Promotion say whether it exists.

Offline (no DB). Red when reverted: the first test.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2333_required_data import _GOAL, _USER, _sr_facts

ORDER = "314381061191793593393161"
DESC = " ".join([_USER, _GOAL])


@pytest.mark.parametrize("code", ["KM-1226-0065", "KM-1023-0099", "KM-1026-057888", "KM-230-045"])
def test_a_bare_code_in_a_comment_is_the_code_to_check(code):
    facts = _sr_facts("SR-23.2", DESC, [{"author": "nv.mau02", "body": f"{code}\nChị gửi thông tin nha, "
                                                                     f"cần kiểm tra SO {ORDER}"}],
                      order_code="")
    assert facts["asked_codes"] == [code] and int(facts["has_promo"]) == 1


def test_a_labelled_code_is_still_read_once():
    facts = _sr_facts("SR-23.2", f"CTKM : KM-1226-0065 {DESC}", [], order_code=ORDER)
    assert facts["asked_codes"] == ["KM-1226-0065"]


def test_no_code_anywhere_reads_none():
    facts = _sr_facts("SR-23.2", DESC, [], order_code=ORDER)
    assert (facts["asked_codes"], int(facts["has_promo"])) == ([], 0)
