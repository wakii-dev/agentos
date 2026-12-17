"""#3355 (wf_ams_inc_12_1 2.9.3): EVERY ICT5 of INC-12.1 and INC-12.3 hands the team the QC template.

The old «Kết quả / Đã kiểm / Kết luận» note had no ask to the Assignee and came with a second reply to
the requester through W1-04. Now ``new_fmt == 1`` for every ``ict5`` (owner: «sửa cả nhánh ICT5 của
INC-12.3»): the 5-column table (#3198), «Dear anh/ chị {assignee},» + the ask, ``reply_*`` empty ⇒ one
comment. The table lists the transactions matched in the partner image; when none matches (the image hides
the code «***», or INC-12.3 has no partner image) it lists the PIS «Đang xử lý» transactions instead, and
«Trạng thái đối tác» is the image's own text, «Theo ảnh đính kèm» when an image is required but unreadable,
«Chưa có thông tin» when no partner image exists.

Real ``s06e`` derivations of the shipped pack + the real W1-02 ``reply_run``; no DB. Synthetic data only.
"""
from __future__ import annotations

import copy

import pytest

from services.tests.test_ams_2302_inc121_comment_table import (
    NEW_HEAD, W3, WF, _code, _derive, _img13, _status, _step, load_pack)
from services.tests.test_ams_3198_inc121_team_handoff import (
    GREETING, REPLY, _s06e, _w1_02_reply_run)

BRANCHES = ["INC-12.1", "INC-12.3"]


@pytest.fixture(scope="module")
def w3() -> dict:
    return load_pack(W3)


def _masked(w3: dict, **kw) -> dict:
    """13 PIS transactions (3 Đang xử lý: 3, 7, 11), the partner image matched none (code masked)."""
    return _img13(_status(w3), [], **kw)


def _table(note: str) -> list[str]:
    return note.split("\n\n")[-3].split("\n")


def _partner_cells(note: str) -> list[str]:
    return [r.split("|")[5] for r in _table(note)[1:]]


@pytest.mark.parametrize("branch", BRANCHES)
def test_masked_code_uses_the_five_column_template_with_the_ask(w3, branch):
    got = _s06e(w3, _masked(w3, branch=branch, partner_text="Đã ghi nhận giao dịch"))
    assert got["new_fmt"] == 1
    lines = got["ticket_note"].split("\n\n")
    assert lines[-2:] == [GREETING, "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    table = _table(got["ticket_note"])
    assert table[0] == NEW_HEAD
    assert [r.split("|")[3:6] for r in table[1:]] == [[_code(i), "Đang xử lý", "Đã ghi nhận giao dịch"]
                                                      for i in (3, 7, 11)]
    assert all(len(r.strip("|").split("|")) == 5 for r in table[1:])
    assert got["team_comment"] == got["ticket_note"]
    for bad in ("Kết quả", "Kết luận", _code(1), _code(2)):
        assert bad not in got["ticket_note"]


@pytest.mark.parametrize("branch", BRANCHES)
def test_matched_code_uses_the_template_on_both_branches(w3, branch):
    """INC-12.3 whose image matches a code used to keep the old note + a second reply."""
    got = _s06e(w3, _img13(_status(w3), [(3, "no"), (7, "yes")], branch=branch))
    assert got["new_fmt"] == 1
    table = _table(got["ticket_note"])
    assert [r.split("|")[3:6] for r in table[1:]] == [[_code(3), "Đang xử lý", "Không ghi nhận"],
                                                      [_code(7), "Đang xử lý", "Có ghi nhận"]]
    assert got["ticket_note"].split("\n\n")[-2:][0] == GREETING
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}


def test_inc123_without_any_partner_image_says_there_is_no_information(w3):
    got = _s06e(w3, _masked(w3, branch="INC-12.3", need_partner="0", partner_text=""))
    assert got["new_fmt"] == 1
    assert _partner_cells(got["ticket_note"]) == ["Chưa có thông tin"] * 3
    assert got["ticket_note"].split("\n\n")[-2:] == [GREETING, "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}


@pytest.mark.parametrize("branch", BRANCHES)
def test_masked_code_sends_no_second_comment(w3, branch):
    got = _s06e(w3, _masked(w3, branch=branch))
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}
    assert _w1_02_reply_run(reply_result=got["reply_result"], reply_cause=got["reply_cause"]) is False


def test_image_required_but_unreadable_points_to_the_attachment(w3):
    got = _s06e(w3, _masked(w3, partner_text="", need_partner="1"))
    assert _partner_cells(got["ticket_note"]) == ["Theo ảnh đính kèm"] * 3


def test_partner_text_is_one_line_and_cut_with_an_ellipsis(w3):
    got = _s06e(w3, _masked(w3, partner_text="a|b\n" + "x" * 300))
    table = _table(got["ticket_note"])
    assert all(len(r.strip("|").split("|")) == 5 for r in table[1:])
    cells = _partner_cells(got["ticket_note"])
    assert all(len(c) == 80 and c.endswith("…") for c in cells)


def test_matched_image_wins_over_the_fallback(w3):
    got = _s06e(w3, _img13(_status(w3), [(3, "no")]))
    assert got["new_fmt"] == 1
    assert [r.split("|")[3] for r in got["ticket_note"].split("\n\n")[1].split("\n")[1:]] == [_code(3)]


@pytest.mark.parametrize("branch", BRANCHES)
def test_not_ict5_never_takes_the_template(w3, branch):
    got = _s06e(w3, _masked(w3, check_id="not_matched", branch=branch))
    assert got["new_fmt"] == 0 and got["team_comment"] == ""


def test_no_branch_condition_is_left_in_new_fmt(w3):
    """Revert guard: the template must not depend on the branch (INC-12.3 ict5 included)."""
    step = copy.deepcopy(_step(w3, WF, "s06e_ticket_text"))
    d = next(x for x in step["params"]["derivations"] if x["as"] == "new_fmt")
    assert "branch" not in d["expr"]
    d["expr"] = d["expr"].replace("col['cid'] == 'ict5'", "col['cid'] == 'ict5' and col['branch'] == 'INC-12.1'")
    row = _img13(_status(w3), [(3, "no")], branch="INC-12.3")
    assert _derive(step, row)["new_fmt"] == 0  # the mutation is what the old pack did
