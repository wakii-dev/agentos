"""#3334 (INC-09.1, FADS-54183) — the order code in a comment is read from anyone but the bot.

``s00c_order_code`` took a code from a comment only when its author was the ticket's reporter.
FADS-54183 (run_8354b61757c94879): W1-01 handed no ``order_code`` (``typed`` empty) and the
24-digit code was written by another person (not the reporter) ⇒ ``comment_groups == []`` ⇒
``ready == 0`` ⇒ the requester was asked again for a code already on the ticket.

Owner 2026-12-17: take the extra information from the comments of everyone except the bot
(#3087). Same cure as INC-06.1 #3163 / INC-07.1 #3164 / INC-19.1 #3165: the shared
``ams_agent_comments`` block (the ledger ``tool_invocations``, NOT the author's name — the bot
writes under the Monitor's name) gives ``excluded_indexes``.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests import _inc091_pipeline as P

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
CODE = "314381048821772182130671"  # the 24-digit code of FADS-54183 (built, not a real order)
OTHER = "314381048821772182130999"
ASK = {"body": "[~toaind1] AMS đã tiếp nhận ticket FADS-54183. Nhờ anh/chị bổ sung: thiếu mã đơn "
                "hàng (số đơn 20–25 chữ số).", "author": "Nguyễn Ngọc Ngân", "author_name": "106123"}
KHAI = {"body": f"{CODE}\r\n ", "author": "Đỗ Duy Khải", "author_name": "39668"}  # not the reporter
REPORTER = {"body": f"đơn {CODE}", "author": "toaind1", "author_name": "toaind1"}
DESC_NO_CODE = "|*Mô tả*|Đơn trả gói máy + BH báo lỗi.|\r\n|*Ghi chú*|ticket kiểm thử|"


@pytest.fixture(scope="module")
def pack() -> dict:
    return P.load_pack()


def _s00c(pack: dict, comments: list, excluded: str = "", description: str = DESC_NO_CODE,
          single=None) -> dict:
    row = {"issue_key": "FADS-54183", "single": single, "summary": "Đơn trả máy + bảo hành báo lỗi",
           "description": description, "comments": comments, "excluded_indexes": excluded}
    return P.derive(P.steps(pack)["s00c_order_code"], [row])[0]


def test_a_a_code_another_person_than_the_reporter_wrote_is_read(pack):
    """FADS-54183: red when the reporter-only filter comes back (ready was 0)."""
    got = _s00c(pack, [ASK, ASK, KHAI])
    assert (got["codes"], got["ready"], got["code"]) == ([CODE], 1, CODE)


def test_b_a_code_in_a_comment_of_the_bot_is_not_read(pack):
    bot = {"body": f"Kết luận: đơn {CODE} đã chuyển team.", "author": "Nguyễn Ngọc Ngân",
           "author_name": "106123"}
    got = _s00c(pack, [ASK, bot], excluded="1")
    assert (got["codes"], got["ready"]) == ([], 0)
    # the bot's comment 0 (the question) is skipped too: a person's code at index 2 is the answer
    got = _s00c(pack, [bot, ASK, KHAI], excluded="0\n1")
    assert got["codes"] == [CODE]
    # an empty ledger (the guard skipped ib_comment_history): every comment is read
    assert _s00c(pack, [bot])["codes"] == [CODE]
    assert _s00c(pack, [bot], excluded=None)["codes"] == [CODE]  # the ledger ref did not resolve


def test_c_the_reporters_own_comment_is_still_read(pack):
    got = _s00c(pack, [ASK, REPORTER])
    assert (got["codes"], got["ready"]) == ([CODE], 1)


def test_the_old_order_of_precedence_holds(pack):
    # the field W1 handed wins; one code in the description wins over a comment; the NEWEST
    # comment holding a code answers; two codes in the description still ask (A5)
    assert _s00c(pack, [KHAI], single=OTHER)["codes"] == [OTHER]
    assert _s00c(pack, [KHAI], description=f"đơn {OTHER}")["codes"] == [OTHER]
    assert _s00c(pack, [{"body": f"đơn {OTHER}"}, KHAI])["codes"] == [CODE]
    two = _s00c(pack, [ASK], description=f"đơn {OTHER} và {CODE[:-1]}7")
    assert (two["count"], two["ready"]) == (2, 0)
    assert _s00c(pack, [ASK])["count"] == 0  # no code anywhere still asks


def test_d_the_shared_bot_comment_block_is_wired_and_the_reporter_is_gone(pack):
    st = P.steps(pack)
    ids = list(st)
    assert ids.index("ib_agent_comments") < ids.index("ib_comment_history") < ids.index("s00c_order_code")
    s00c = st["s00c_order_code"]
    row = s00c["inputs"]["rows"][0]
    assert row["comments"] == "${s00a_jira_get_issue.comments?}"
    assert row["excluded_indexes"] == "${ib_comment_history.rows_derived.0._excluded_indexes?}"
    assert "reporter" not in row and "reporter_name" not in row
    assert "ib_comment_history" in s00c["depends_on"]
    expr = next(d["expr"] for d in s00c["params"]["derivations"] if d["as"] == "comment_groups")
    assert "reporter" not in expr and "excluded_indexes" in expr
    assert P.steps(pack)["s00c_order_code"]["params"]["derivations"][-1] == {
        "as": "excluded_indexes", "expr": "None"}


def test_the_block_is_declared_in_the_overlay_and_both_versions_agree(pack):
    overlay = json.loads((PACKS / "authoring/ams-w4-channel-integration-check.json")
                         .read_text("utf-8"))["workflows"]["wf_ams_inc_09_1"]
    # #3340 round 2 adds the review-card block (ams_clip_review) after the comment block
    assert [(b["block"], b["before"]) for b in overlay["include_blocks"]] == [
        ("ams_agent_comments", "s00c_order_code"), ("ams_clip_review", "s01a_get_order_trace_by_order_code")]
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_09_1")
    assert overlay["version"] == wf["version"]  # not pinned: every later change of the workflow bumps it
    assert "reporter" not in json.dumps(overlay["steps"]["s00c_order_code"])
