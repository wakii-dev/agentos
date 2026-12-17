"""#2538 (spec ams-use-case-contract R-2) — SR-23.2: an order code the requester answers in a COMMENT counts.

E2E FADS-52748 (2026-11-27): the first round asked "thiếu mã đơn hàng" (#2524); the requester answered
``314381061191793593393161`` in a comment and nothing happened. Two layers, data only:

* W1 ``ams_required_fields`` 1.1.13: the SR-23.2 ``order_code`` row has a pattern (an ICT order code of
  20–25 digits, the INC-08.1 class) read on summary + description + comments — it was EMPTY, so only a
  W1-01 extraction (summary / description / attachment, never a comment) could satisfy it;
* ``wf_ams_sr_23_2`` 1.3.7 ``s00b_ticket_facts``: ``code`` = the hand-over order code when valid, else the
  same pattern on the gate's ticket text — W1-01 hands no order code over for a comment answer.

Offline (no DB). Red when reverted: each test.
"""
from __future__ import annotations

import re

from services.tests.test_ams_2121_sr23_gapfix import _pack as _w2, _steps
from services.tests.test_ams_2333_required_data import (
    TABLE, W1, _GOAL, _USER, _load, _run, _sr_facts, lib,  # noqa: F401 (lib: the W1 skill fixture)
)

CODE = "314381061191793593393161"  # the FADS-52748 answer (24 digits)
WF = "wf_ams_sr_23_2"
DESC = " ".join(["Mã KM: KM230045.", "Áp lúc 10:02 ngày 04/11/2026.", _USER, _GOAL])


def _row():
    table = next(t for t in _load(W1)["tables"] if t["name"] == TABLE)
    return table, next(r for r in table["rows"] if r["use_case"] == "SR-23.2" and r["field"] == "order_code")


def test_the_sr232_order_code_row_reads_an_ict_order_code_in_the_text():
    table, row = _row()
    assert row["source"] == "text"  # the W1 table version moves with every W1 MR
    assert row["pattern"] == "(?<![0-9])[0-9]{20,25}(?![0-9])"  # the INC-08.1 class
    rx = re.compile(row["pattern"])
    assert rx.search(CODE) and rx.search(f"ma don {CODE}.")
    for not_an_order in ("0901234567", "84901234567", "106119", "02/11/2026", "9" * 26):
        assert not rx.search(not_an_order), not_an_order


def test_w1_01_counts_an_order_code_answered_in_a_comment(lib):
    """The gate W1-01 s03r_required: the description lacks the order code, the comment has it."""
    asked = _run(lib, "SR-23.2", text=DESC, comments=[])["s03r_required"]["rows_derived"][0]
    assert int(asked["complete"]) == 0 and list(asked["missing_list"]) == ["mã đơn hàng (20–25 chữ số)"]
    got = _run(lib, "SR-23.2", text=DESC,
               comments=[{"author": "nv.mau02", "body": CODE}])["s03r_required"]["rows_derived"][0]
    assert int(got["complete"]) == 1, got["missing_list"]


def test_sr232_reads_the_order_code_from_the_comment_when_none_is_handed_over():
    facts = _sr_facts("SR-23.2", DESC, [{"author": "nv.mau02", "body": CODE}], order_code="")
    assert (facts["code"], int(facts["code_valid"]), int(facts["complete"])) == (CODE, 1, 1)
    assert [x["order_code"] for x in facts["lookup"]] == [CODE]


def test_a_valid_hand_over_order_code_wins_over_the_text():
    facts = _sr_facts("SR-23.2", DESC, [{"author": "nv.mau02", "body": CODE}], order_code="ICT-MOCK-0201")
    assert facts["code"] == "ICT-MOCK-0201"


def test_no_order_code_anywhere_still_asks():
    facts = _sr_facts("SR-23.2", DESC, [], order_code="")
    assert (facts["code"], int(facts["code_valid"]), facts["lookup"]) == ("", 0, [])


def test_versions():
    assert next(w for w in _w2()["workflows"] if w["id"] == WF)["version"] == "1.12.1"  # 1.8.0 R-13 compact image (#3171); #2991 resync: 1.5.0 promotion log (#2912), 1.5.1 scoped log skill (#2987), 1.5.2 unread-order reason (#2972)
    assert "code" in [x["as"] for x in _steps(WF)["s00b_ticket_facts"]["params"]["derivations"]]
