"""#3198 — wf_ams_inc_12_1 2.8.2: the AMS-template hand-off (``new_fmt == 1``, INC-12.1 ict5 with a
transaction matched in the requester's image) in QC's shape.

* the 5-column table in QC's order: Mã đơn hàng | Trạng thái đơn hàng | Mã giao dịch FRT |
  Trạng thái FRT | Trạng thái đối tác;
* the greeting is the placeholder ``{assignee}`` in ``team_comment`` (the ONE way W1-02 tags the person it
  just assigned, #2383): ``[~VanLTB8]`` when W1-02 assigned somebody, «Dear anh/ chị,» when nobody;
* ``reply_greeting`` / ``reply_result`` / ``reply_cause`` are empty on that branch ⇒ W1-02 ``reply_run``
  is false ⇒ W1-04 posts no second comment to the requester;
* every other branch (INC-12.3 with a matched image, need_*, not_matched …; an ICT5 with NO matched image
  moved to the template in #3355, see test_ams_3355_inc121_masked_partner_code.py) is unchanged: it keeps ``reply_*``
  and sends no ``team_comment``.

Real ``s06e`` derivations of the shipped pack, then the real W1-02 ``s04e`` / ``s00_run_inputs``
derivations (the boundary), no DB. Synthetic data only.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2302_inc121_comment_table import (
    NEW_HEAD, ORDER, WF, W1, W3, _code, _derive, _img13, _row, _status, _step, _txn, load_pack)
from services.tests.test_ams_2360_w1_02_team_comment import _derive as w1_s04e

PH = "{assignee}"
GREETING = f"Dear anh/ chị {PH},"
REPLY = ("reply_greeting", "reply_result", "reply_cause")


@pytest.fixture(scope="module")
def w3() -> dict:
    return load_pack(W3)


def _s06e(w3: dict, row: dict) -> dict:
    return _derive(_step(w3, WF, "s06e_ticket_text"), row)


def _new_fmt_row(w3: dict, **kw) -> dict:
    return _img13(_status(w3), [(3, "no"), (7, "yes"), (11, "yes")], **kw)


def _w1_02_comment(team_comment: str, assignee: str) -> str:
    """W1-02 ``s04e_comment_text`` on a hand-off carrying ``team_comment``."""
    row = {"assignee": assignee, "assignee_placeholder": PH, "old_body": "", "team_comment": team_comment,
           "uc_note": "", "nc_text": "", "no_conclusion": "", "existing_comments": []}
    return w1_s04e(row)["comment_body"]


def _w1_02_reply_run(**handoff) -> bool:
    from services.runtime.specs.expr_engine import evaluate

    w1 = load_pack(W1)
    step = _step(w1, "wf_ams_w1_02", "s00_run_inputs")
    derivs = step["params"]["derivations"]
    col = {k: "" for k in step["inputs"]["rows"][0]}  # every declared input, blank, like an absent ${x?}
    col["handoff_parent"] = "run-parent-mock"
    col.update(handoff)
    for d in derivs:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
        if d["as"] == "reply_run":
            return bool(col["reply_run"])
    raise AssertionError("reply_run not found")


# ── 1 · the table ─────────────────────────────────────────────────────────────

def test_table_is_the_qc_five_columns_in_qc_order(w3):
    got = _s06e(w3, _new_fmt_row(w3))
    assert got["new_fmt"] == 1
    lines = got["ticket_note"].split("\n\n")
    assert lines[0] == "Đã kiểm: trạng thái đơn, giao dịch PIS, ảnh requester gửi"
    table = lines[1].split("\n")
    assert table[0] == NEW_HEAD == (
        "||Mã đơn hàng||Trạng thái đơn hàng||Mã giao dịch FRT||Trạng thái FRT||Trạng thái đối tác||")
    assert [r.split("|")[3:6] for r in table[1:]] == [
        [_code(3), "Đang xử lý", "Không ghi nhận"], [_code(7), "Đang xử lý", "Có ghi nhận"],
        [_code(11), "Đang xử lý", "Có ghi nhận"]]
    assert "Đã tạo" not in got["ticket_note"]


# ── 2 · the greeting: one text, tagged by W1-02 ───────────────────────────────

def test_the_greeting_is_the_placeholder_and_team_comment_is_the_whole_note(w3):
    got = _s06e(w3, _new_fmt_row(w3))
    lines = got["ticket_note"].split("\n\n")
    assert lines[-2:] == [GREETING, "Nhờ anh chị kiểm tra các trạng thái giao dịch trên"]
    assert got["team_comment"] == got["ticket_note"]  # one text: the lint on ticket_note covers it


def test_w1_02_tags_the_person_it_assigned(w3):
    team = _s06e(w3, _new_fmt_row(w3))["team_comment"]
    body = _w1_02_comment(team, "VanLTB8")
    assert "Dear anh/ chị [~VanLTB8]," in body and PH not in body
    assert body.split("\n\n")[1:-2] == team.split("\n\n")[1:-2]  # the table is posted as built


def test_w1_02_with_nobody_assigned_leaves_a_clean_greeting(w3):
    """No assignee (PL with several people / not in the table): no dangling placeholder or space."""
    team = _s06e(w3, _new_fmt_row(w3))["team_comment"]
    body = _w1_02_comment(team, "")
    assert "Dear anh/ chị," in body.split("\n\n") and PH not in body and "[~" not in body


# ── 3 · no second comment to the requester ────────────────────────────────────

def test_reply_fields_are_empty_on_the_template_branch(w3):
    got = _s06e(w3, _new_fmt_row(w3))
    assert {k: got[k] for k in REPLY} == {k: "" for k in REPLY}
    # …so W1-02 does not open the requester-reply hand-off (W1-04 never runs)
    assert _w1_02_reply_run(reply_result=got["reply_result"], reply_cause=got["reply_cause"]) is False


def test_w1_02_would_reply_if_the_fields_were_there():
    """Control for the test above: a non-empty result opens the reply hand-off."""
    assert _w1_02_reply_run(reply_result="Đơn X có giao dịch chờ") is True


def test_s06g_hands_team_comment_to_w1_02(w3):
    sent = _step(w3, WF, "s06g_handoff")["params"]["handoff_inputs"]
    assert sent["team_comment"] == "${s06e_ticket_text.rows_derived.0.team_comment}"
    assert sent["ticket_note"] == "${s06e_ticket_text.rows_derived.0.ticket_note}"
    w1_in = _step(load_pack(W1), "wf_ams_w1_02", "s04e_comment_text")["inputs"]["rows"][0]
    assert w1_in["team_comment"] == "${team_comment || ''}"  # the receiving side reads this name


# ── 4 · nothing else moves ────────────────────────────────────────────────────

def _other_rows(w3: dict) -> dict[str, dict]:
    st = _status(w3)
    t = lambda i, s: _txn(st, i, s)  # noqa: E731
    return {
        "inc123_ict5": _img13(st, [(3, "no")], branch="INC-12.3"),
        "need_info": _row(check_id="need_info", txns=[t(1, 2)], images_ok=0, asks=["thiếu ảnh (mẫu)"]),
        "need_code": _row(check_id="need_code", code="", missing_text="mã đơn hàng",
                          missing=["mã đơn hàng"], txns=None),
        "not_matched": _row(check_id="not_matched", txns=[t(1, 3)], order_status="Hoàn tất (3)"),
        "pis_not_found": _row(check_id="pis_not_found", txns=[], pis_found=0, pis_not_found=1),
    }


@pytest.mark.parametrize("case", ["inc123_ict5", "need_info", "need_code",
                                  "not_matched", "pis_not_found"])
def test_other_branches_keep_reply_fields_and_send_no_team_comment(w3, case):
    got = _s06e(w3, _other_rows(w3)[case])
    assert got["new_fmt"] == 0
    assert got["reply_greeting"].startswith("Dear anh/chị") and got["reply_result"] and got["reply_cause"]
    assert got["team_comment"] == ""
    assert PH not in got["ticket_note"] and "Dear anh chị Assignee" not in got["ticket_note"]


def test_inc122_workflow_is_untouched(w3):
    """wf_ams_inc_12_2 keeps its own s06e/s06g: no team_comment, reply fields still handed over."""
    sent = _step(w3, "wf_ams_inc_12_2", "s06g_handoff")["params"]["handoff_inputs"]
    assert "team_comment" not in sent and {"reply_result", "reply_cause"} <= set(sent)
    names = [d["as"] for d in _step(w3, "wf_ams_inc_12_2", "s06e_ticket_text")["params"]["derivations"]]
    assert "team_comment" not in names


# ── 5 · overlay and shipped pack say the same ─────────────────────────────────

def test_overlay_and_shipped_pack_agree_on_what_this_change_touched():
    from services.tests.test_ams_2360_w1_02_team_comment import OVERLAY  # noqa: F401
    from services.tests.test_s1_w1_pack import PACK_PATH

    shipped = json.loads((PACK_PATH.parent / f"{W3}.json").read_text("utf-8"))
    overlay = json.loads((PACK_PATH.parent / "authoring" / f"{W3}.json").read_text("utf-8"))
    ov = overlay["workflows"][WF]
    assert ov["version"] == next(w for w in shipped["workflows"] if w["id"] == WF)["version"] == "2.9.2"
    got = {d["as"]: d["expr"] for d in
           _step(shipped, WF, "s06e_ticket_text")["params"]["derivations"]}
    want = {d["as"]: d["expr"] for d in ov["steps"]["s06e_ticket_text"]["params"]["derivations"]}
    assert got == want
    assert (_step(shipped, WF, "s06g_handoff")["params"]["handoff_inputs"]
            == ov["steps"]["s06g_handoff"]["params"]["handoff_inputs"])
