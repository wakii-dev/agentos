"""#3167 - SR-09.1 3.7.0: «Mã Inside đúng: X» is read, AgentOS comments are the ledger's (#2403), two codes take the first.

TADS-68920 (E2E dev 14/12, ``wf_ams_sr_09_1`` 3.6.0): the description said «Mã Inside: 70001» (not on IAM FLC), the bot asked the
requester to check the code, the requester commented «Mã Inside đúng: 70002», and the next scan looked up 70001 again. Three gaps,
each fixed the way SR-18.1 ``s00b`` does it (``wf_ams_sr_18_1`` 2.x):

* no rule for the sentence «mã … đúng: X» (SR-18.1 ``new_codes``) - the Inside pattern allows only non-letters between the keyword
  and the digits, so «inside đúng: 70002» matched nothing and the description won;
* an AgentOS comment was told apart by a list of sentences (column ``bot``), so a new sentence of the bot counted as the requester's -
  now only the ledger (``excluded_indexes`` of ``s00l_comment_history``, as SR-18.1 ``req_comments``) says which comment is AgentOS's;
* ``inside_code`` needed exactly one code in the winning source; SR-18.1 takes the first (``<x>_pick = <x>_list[0]``).

Red when reverted: the «đúng» rule, the ledger exclusion, or the first-code pick fails the vectors below.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2757_sr091_pack import _steps
from services.tests.test_ams_3153_sr091_source_priority import REPORTER, _comment, _facts

DESC = "Phân quyền cho user mã Inside: 70001, chức danh 01096"


# ── «mã Inside đúng: X» ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("sentence", [
    "Mã Inside đúng: 70002",
    "mã inside đúng là 70002 ạ",
    "Mã NV đúng 70002",
    "Mã đúng: 70002",
    "mã Inside đúng : 70002",
])
def test_the_sentence_with_the_right_code_is_the_code_to_look_up(sentence):
    rec = _facts(description=DESC, comments=[_comment(sentence, 5)])
    assert (rec["inside_codes"], rec["inside_code"]) == (["70002"], "70002")  # TADS-68920
    assert rec["can_read"] == 1


def test_the_sentence_beats_the_other_codes_of_its_own_source():
    rec = _facts(description=DESC, comments=[_comment("Mã Inside 70001 sai ạ. Mã Inside đúng: 70002", 5)])
    assert (rec["inside_codes"], rec["inside_code"]) == (["70002"], "70002")  # the wrong code of the same comment is dropped


def test_the_sentence_is_read_in_the_description_and_the_title_too_and_the_newest_comment_still_wins():
    assert _facts(description="Mã Inside đúng: 70002")["inside_code"] == "70002"
    assert _facts(summary="Phân quyền, mã Inside đúng: 70002")["inside_code"] == "70002"
    older_newer = _facts(description=DESC, comments=[_comment("Mã Inside đúng: 11111", 1), _comment("Mã Inside đúng: 22222", 9)])
    assert older_newer["inside_code"] == "22222"


def test_a_sentence_without_a_code_or_with_a_short_one_is_not_a_code():
    assert _facts(description=DESC, comments=[_comment("Mã Inside đúng rồi ạ", 5)])["inside_code"] == "70001"
    assert _facts(description=DESC, comments=[_comment("Mã Inside đúng: 123", 5)])["inside_code"] == "70001"
    assert _facts(description=DESC, comments=[_comment("Mã Inside đúng: 1234567", 5)])["inside_code"] == "70001"  # 7 digits


# ── two codes: the first one ─────────────────────────────────────────────────────────────────────────


def test_two_codes_in_the_winning_source_look_up_the_first_one():
    rec = _facts(description="mã Inside 80001 và user mã Inside 67890")
    assert (rec["inside_codes"], rec["inside_code"], rec["can_read"]) == (["80001", "67890"], "80001", 1)
    twice = _facts(description="mã Inside 80001, nhắc lại mã Inside 80001")
    assert (twice["inside_codes"], twice["inside_code"]) == (["80001"], "80001")


# ── AgentOS comment = a row of the ledger ────────────────────────────────────────────────────────────


def test_a_comment_of_the_ledger_is_never_a_source_whatever_its_wording():
    ask = _comment("Nhờ anh chị kiểm tra lại giúp em user mã Inside 77777 nhé", 5)  # a sentence no list ever knew
    assert _facts(description=DESC, comments=[ask], excluded="0")["inside_code"] == "70001"
    assert _facts(description=DESC, comments=[ask])["inside_code"] == "77777"  # not in the ledger: a comment like any other


def test_every_comment_of_the_ticket_but_the_ledger_ones_is_a_source_not_only_the_reporters():
    other = _comment("Mã Inside đúng: 70002", 5, "nhi.nth5")
    assert _facts(description=DESC, comments=[other])["inside_code"] == "70002"
    ask = _comment("Em kiểm tra mã Inside 77777", 9)
    assert _facts(description=DESC, comments=[other, ask], excluded="1")["inside_code"] == "70002"


def test_an_excluded_index_is_matched_whole_and_newest_first_is_kept_with_the_ledger():
    cm = [_comment(f"mã Inside {c}", m) for c, m in (("10001", 1), ("20002", 2))]
    assert _facts(comments=cm, excluded="10")["inside_code"] == "20002"  # index 10 does not exclude comment 1
    assert _facts(comments=cm, excluded="1")["inside_code"] == "10001"
    assert _facts(comments=cm, excluded="0\n1")["inside_code"] == ""


def test_the_own_conclusion_note_is_not_a_source_even_when_the_ledger_has_no_row_for_it():
    note = _comment("\n\nPhân quyền IAM: đã có confirm, chuyển dự án cập nhật tài liệu phân quyền.\nNgười dùng: mã Inside 90006.", 5, "monitor.m")
    rec = _facts(description="mã Inside 90001", comments=[note])
    assert rec["inside_code"] == "90001" and rec["conclusion_exists"] == 1


def test_the_project_comment_after_the_note_ignores_the_ledger_rows():
    note = _comment("Phân quyền IAM: đã có confirm, chuyển dự án cập nhật tài liệu phân quyền.", 1, "monitor.mau09")
    reply = _comment("Đã update tài liệu", 5, "nhi.nth5")
    bot = _comment("Em nhắc dự án giúp em nhé", 6, "nhi.nth5")
    rec = _facts(comments=[note, reply, bot], excluded="2")
    assert (rec["conclusion_exists"], rec["project_commented"]) == (1, 1) and rec["project_text"] == "Đã update tài liệu"
    only_bot = _facts(comments=[note, bot], excluded="1")
    assert only_bot["project_commented"] == 0


# ── shape of the workflow ────────────────────────────────────────────────────────────────────────────


def test_the_ledger_steps_are_wired_like_sr_18_1_and_s00b_reads_them():
    steps = _steps()
    reader, hist, facts = steps["s00r_agent_comments"], steps["s00l_comment_history"], steps["s00b_ticket_facts"]
    assert reader["skill_ref"] == {"skill_id": "ticket_agent_comments", "version": "1.0.0"}
    assert reader["inputs"] == {"issue_key": "${issue_key}"}
    assert hist["skill_ref"] == {"skill_id": "ams_ticket_required_check", "version": "1.2.0"}
    assert hist["guard"] == "s00r_agent_comments.rows.0"
    row = hist["inputs"]["rows"][0]
    assert row["agent_comment_times"] == "${s00r_agent_comments.rows}" and row["comments"] == "${ib_ticket.comments?}"
    assert {"s00l_comment_history", "ib_ticket"} <= set(facts["depends_on"])
    assert facts["inputs"]["rows"][0]["excluded_indexes"] == "${s00l_comment_history.rows_derived.0._excluded_indexes?}"
    expr = {d["as"]: d["expr"] for d in facts["params"]["derivations"]}
    assert "da nhac 3 lan" not in json.dumps(expr["cm"])  # no list of sentences any more
    assert "excluded_indexes" in expr["cm"]


def test_the_name_of_the_reporter_does_not_filter_the_sources_any_more():
    rec = _facts(description=DESC, comments=[_comment("Mã Inside đúng: 70002", 5, "someone.else")])
    assert rec["inside_code"] == "70002" and REPORTER != "someone.else"

