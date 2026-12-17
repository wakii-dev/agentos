"""#3355 (wf_ams_inc_12_1 2.8.5): the partner image HIDES the transaction code («***»).

ICT5 still holds (partner image valid, a PIS transaction is «Đang xử lý»), but no code can be matched in
the image ⇒ ``txn_img`` empty. It used to fall back to the old «Kết quả / Đã kiểm / Kết luận» note with
no ask to the Assignee, plus a second reply to the requester through W1-04. Now ``tx_img`` falls back to
the PIS «Đang xử lý» transactions: the QC 5-column template (#3198), ``reply_*`` empty (one comment),
for INC-12.1 AND INC-12.3. «Trạng thái đối tác» = the partner image's own text, else «Chưa đọc được phản hồi».

Real ``s06e`` derivations of the shipped pack + the real W1-02 ``reply_run``; no DB. Synthetic data only.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2302_inc121_comment_table import (
    NEW_HEAD, ORDER, W3, WF, _code, _img13, _status, load_pack)
from services.tests.test_ams_3198_inc121_team_handoff import (
    GREETING, PH, REPLY, _s06e, _w1_02_reply_run)


@pytest.fixture(scope="module")
def w3() -> dict:
    return load_pack(W3)


def _masked(w3: dict, **kw) -> dict:
    """13 PIS transactions (3 Đang xử lý: 3, 7, 11), the partner image matched none (code masked)."""
    return _img13(_status(w3), [], **kw)


@pytest.mark.parametrize("branch", ["INC-12.1", "INC-12.3"])
def test_masked_code_uses_the_five_column_template_with_the_ask(w3, branch):
    got = _s06e(w3, _masked(w3, branch=branch, partner_text="Đã ghi nhận giao dịch"))
    assert got["new_fmt"] == 1
    lines = got["ticket_note"].split("\n\n")
    assert lines[-2:] == [GREETING, "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    table = lines[-3].split("\n")
    assert table[0] == NEW_HEAD
    assert [r.split("|")[3:6] for r in table[1:]] == [[_code(i), "Đang xử lý", "Đã ghi nhận giao dịch"]
                                                      for i in (3, 7, 11)]
    assert all(len(r.strip("|").split("|")) == 5 for r in table[1:])
    assert got["team_comment"] == got["ticket_note"]
    for bad in ("Kết quả", "Kết luận", _code(1), _code(2)):
        assert bad not in got["ticket_note"]


@pytest.mark.parametrize("branch", ["INC-12.1", "INC-12.3"])
def test_masked_code_sends_no_second_comment(w3, branch):
    got = _s06e(w3, _masked(w3, branch=branch))
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}
    assert _w1_02_reply_run(reply_result=got["reply_result"], reply_cause=got["reply_cause"]) is False


def test_partner_cell_without_readable_text_says_unread(w3):
    got = _s06e(w3, _masked(w3, partner_text=""))
    assert [r.split("|")[5] for r in got["ticket_note"].split("\n\n")[-3].split("\n")[1:]] == \
        ["Chưa đọc được phản hồi"] * 3


def test_partner_text_is_one_line_and_cut(w3):
    got = _s06e(w3, _masked(w3, partner_text="a|b\n" + "x" * 300))
    table = got["ticket_note"].split("\n\n")[-3].split("\n")
    assert all(len(r.strip("|").split("|")) == 5 for r in table[1:])
    assert all(len(r.split("|")[5]) <= 80 for r in table[1:])


def test_matched_image_wins_over_the_fallback(w3):
    got = _s06e(w3, _img13(_status(w3), [(3, "no")]))
    assert got["new_fmt"] == 1
    assert [r.split("|")[3] for r in got["ticket_note"].split("\n\n")[1].split("\n")[1:]] == [_code(3)]


def test_inc123_with_a_matched_image_is_unchanged(w3):
    assert _s06e(w3, _img13(_status(w3), [(3, "no")], branch="INC-12.3"))["new_fmt"] == 0


def test_not_ict5_never_takes_the_fallback(w3):
    got = _s06e(w3, _masked(w3, check_id="not_matched"))
    assert got["new_fmt"] == 0 and got["team_comment"] == ""
