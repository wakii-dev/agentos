"""#3355 (wf_ams_inc_12_1 2.9.5): EVERY ICT5 of INC-12.1 and INC-12.3 hands the team the QC template.

The old «Kết quả / Đã kiểm / Kết luận» note had no ask to the Assignee and came with a second reply to
the requester through W1-04. Now ``new_fmt == 1`` for every ``ict5`` (owner: «sửa cả nhánh ICT5 của
INC-12.3»): the 5-column table (#3198), «Dear anh/ chị {assignee},» + the ask, ``reply_*`` empty ⇒ one
comment. The table lists the transactions matched in the partner image; when none matches (the image hides
the code «***», or INC-12.3 has no partner image) it lists the PIS «Đang xử lý» transactions instead, and
«Trạng thái đối tác»: a MATCHED row = the code's own status on the image, else «Theo ảnh đính kèm» (never
the image's text, #3071); a FALLBACK row = the image's text, else «Theo ảnh đính kèm» when a partner image
exists (``has_part``), else «Chưa có thông tin».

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
    got = _s06e(w3, _masked(w3, branch="INC-12.3", need_partner="0", has_part=0, partner_text=""))
    assert got["new_fmt"] == 1
    assert _partner_cells(got["ticket_note"]) == ["Chưa có thông tin"] * 3
    assert got["ticket_note"].split("\n\n")[-2:] == [GREETING, "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}


@pytest.mark.parametrize("branch", BRANCHES)
def test_masked_code_sends_no_second_comment(w3, branch):
    got = _s06e(w3, _masked(w3, branch=branch))
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}
    assert _w1_02_reply_run(reply_result=got["reply_result"], reply_cause=got["reply_cause"]) is False


@pytest.mark.parametrize("branch,need", [("INC-12.1", "1"), ("INC-12.3", "0")])
def test_a_partner_image_that_is_not_readable_points_to_the_attachment(w3, branch, need):
    """INC-12.3 has no required partner image (need_partner 0) but may still carry one (masked «***»,
    not through part_ok): the cell must follow the image that is there, not the branch."""
    got = _s06e(w3, _masked(w3, branch=branch, need_partner=need, has_part=1, partner_text=""))
    assert got["new_fmt"] == 1
    assert _partner_cells(got["ticket_note"]) == ["Theo ảnh đính kèm"] * 3


@pytest.mark.parametrize("branch", BRANCHES)
def test_matched_row_never_takes_the_image_text(w3, branch):
    """#3071: a matched code's cell is its OWN status on the image (st); without one it points to the image
    (or says there is none). The image's free text is for the fallback rows only: it may be about
    another code."""
    st = _status(w3)
    imgs = [(3, "no"), (7, ""), (11, "yes")]
    cells = lambda **kw: _partner_cells(  # noqa: E731
        _s06e(w3, _img13(st, imgs, branch=branch, **kw))["ticket_note"])
    assert cells(has_part=1, partner_text="Đối tác đã xử lý mã khác") == [
        "Không ghi nhận", "Theo ảnh đính kèm", "Có ghi nhận"]
    assert cells(has_part=1, partner_text="") == ["Không ghi nhận", "Theo ảnh đính kèm", "Có ghi nhận"]
    assert cells(has_part=0, partner_text="") == ["Không ghi nhận", "Chưa có thông tin", "Có ghi nhận"]


def test_fallback_overflow_line_does_not_claim_the_rows_are_in_the_image(w3):
    st = _status(w3)
    from services.tests.test_ams_2302_inc121_comment_table import _row, _txn
    row = _row(txns=[_txn(st, i, 2) for i in range(1, 16)], txn_img=[])
    note = _s06e(w3, row)["ticket_note"]
    assert "|… và 3 giao dịch khác đang xử lý" in note or "... và 3 giao dịch khác đang xử lý" in note
    assert "trong ảnh" not in note
    matched = _row(txns=[_txn(st, i, 2) for i in range(1, 16)],
                   txn_img=[{"code": _code(i), "st": "yes"} for i in range(1, 16)])
    assert "giao dịch khác trong ảnh" in _s06e(w3, matched)["ticket_note"]


def test_partner_text_is_one_line_and_cut_with_an_ellipsis(w3):
    got = _s06e(w3, _masked(w3, partner_text="a|b\n" + "x" * 300))
    assert got["new_fmt"] == 1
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
