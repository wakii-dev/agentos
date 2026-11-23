"""#2360 — W2 → WF-W1-02: the success comment for the project team (spec document-image-read
R-13). INC-03.1 2.9.0 / INC-03.2 2.8.0; the TEXT is B's #2383 template since INC-03.1 2.11.0 /
INC-03.2 2.10.0 (R-17: «Dear anh/chị {assignee}, nhờ anh/chị kiểm tra…», «- Kênh bán hàng»,
«- Mã đơn hàng», [«- Voucher»], «- Hiện tượng», «- Em đã đính kèm…», «Em cảm ơn.») — the
#2360 expectations below were updated with it; the rules of this file are unchanged.

WF-W1-02 (part B) posts its optional input ``team_comment`` verbatim when it is not empty. W2
writes it in ``s06f_ticket_text.team_comment`` ONLY for the ticket decisions in ``team_ids``
(data): INC-03.1 ``paid``; INC-03.2 ``paid_voucher_used`` / ``paid_voucher_unused`` (it has no
plain ``paid``). Every other decision ⇒ '' (W1-02 keeps its old comment). INC-03.2 adds one
«- Voucher:» line from the voucher reads (``s05b_voucher_facts.serial_rows``). ``s06i_handoff``
hands it over.

The pack's OWN expressions, overlay AND finished pack, both workflows, through
``specs.expr_engine``; each rule reverted must fail.
"""
from __future__ import annotations

import copy

import pytest

from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

C1, C2 = "99001000000000006875008", "99001000000000006875009"   # synthetic
PAID = {"wf_ams_inc_03_1": ["paid"],
        "wf_ams_inc_03_2": ["paid_voucher_used", "paid_voucher_unused"]}
NOT_TEAM = {"wf_ams_inc_03_1": ["not_paid", "mixed", "needs_requester", "read_unconfirmed"],
            "wf_ams_inc_03_2": ["not_paid", "mixed", "no_voucher", "needs_requester",
                                "read_unconfirmed"]}
PACKS = [(path, wf) for path in (W2, W2_OVERLAY) for wf in WORKFLOWS]


def _expected(codes: str, who: str = "{assignee}", voucher: str = "") -> str:
    """#2383 (R-17) replaced the #2360 text with B's template; the greeting carries the
    placeholder «{assignee}» that WF-W1-02 1.38.0 turns into the tag of the assignee it set
    (the #2360 «Dear anh/chị <reporter>» greeting is gone)."""
    return (f"Dear anh/chị {who}, nhờ anh/chị kiểm tra giúp em trường hợp này\n"
            "- Kênh bán hàng: Web NT Long Châu\n"
            f"- Mã đơn hàng: {codes}\n"
            + (f"{voucher}\n" if voucher else "")
            + "- Hiện tượng: đơn thanh toán online (TTOL) đã thành công, RSA đã map tiền vào "
            "đơn nhưng đơn chưa đẩy sang shop.\n"
            "- Em đã đính kèm ảnh kiểm tra thanh toán trong ticket.\n"
            "Em cảm ơn.")


@pytest.fixture(params=PACKS, ids=[f"{p.parent.name}-{wf}" for p, wf in PACKS])
def pack(request) -> tuple[str, dict]:
    path, wf = request.param
    return wf, _wf_steps(path, wf)


def _text(steps: dict, decision: str, codes: list[str], *, step: dict | None = None,
          reporter_name: str = "Nhân viên Mẫu", vouchers=None) -> dict:
    row = {"note_lines": [], "image_lines": [], "fields": [], "decision": decision,
           "decision_reason": "r", "reporter_name": reporter_name, "reporter": "",
           "unusable_text": "", "fetch_failed_text": "", "unconfirmed_text": "",
           "sys_note": "", "requester_lines": [], "asks": [], "has_monitor": 1,
           "codes_phrase": "đơn " + ", ".join(codes), "bad_codes_text": "",
           "codes_text": ", ".join(codes)}
    if vouchers is not None:
        row["vouchers"] = vouchers
    return _derive(step or steps["s06f_ticket_text"], row)


def _with(step: dict, name: str, new: str) -> dict:
    step = copy.deepcopy(step)
    next(d for d in step["params"]["derivations"] if d["as"] == name)["expr"] = new
    return step


# ── the wiring ───────────────────────────────────────────────────────────────

def test_the_team_comment_is_handed_to_w1_02_and_the_codes_come_from_s00b(pack):
    wf, steps = pack
    hand = steps["s06i_handoff"]["params"]["handoff_inputs"]
    assert hand["team_comment"] == "${s06f_ticket_text.rows_derived.0.team_comment}"
    row = steps["s06f_ticket_text"]["inputs"]["rows"][0]
    assert row["codes_text"] == "${s00b_ticket_facts.rows_derived.0.codes_text?}"
    data = {d["as"]: d["expr"] for d in steps["s06f_ticket_text"]["params"]["derivations"]}
    assert data["team_ids"] == repr(PAID[wf])
    if wf == "wf_ams_inc_03_2":
        assert row["vouchers"] == "${s05b_voucher_facts.rows_derived.0.serial_rows?}"
    else:
        assert "vouchers" not in row


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_say_the_same(wf):
    names = {"team_ids", "voucher_states", "voucher_line", "team_text", "team_comment"}
    exprs = [{d["as"]: d["expr"] for d in _wf_steps(p, wf)["s06f_ticket_text"]["params"][
        "derivations"] if d["as"] in names} for p in (W2, W2_OVERLAY)]
    assert set(exprs[0]) == names and exprs[0] == exprs[1]
    hands = [_wf_steps(p, wf)["s06i_handoff"]["params"]["handoff_inputs"] for p in (W2, W2_OVERLAY)]
    assert hands[0] == hands[1]


# ── the text ─────────────────────────────────────────────────────────────────

def test_inc031_paid_one_order_is_the_template_text():
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, "wf_ams_inc_03_1")
        assert _text(steps, "paid", [C1])["team_comment"] == _expected(C1)


def test_inc031_paid_two_orders_names_both_codes():
    steps = _wf_steps(W2, "wf_ams_inc_03_1")
    assert _text(steps, "paid", [C1, C2])["team_comment"] == _expected(f"{C1}, {C2}")


def test_the_greeting_no_longer_reads_the_reporter(pack):
    # #2383 (R-17): the greeting names the ASSIGNEE (placeholder filled by WF-W1-02), so a
    # missing reporter name changes nothing (was «Dear anh/chị, dưới đây…» under #2360)
    wf, steps = pack
    got = _text(steps, PAID[wf][0], [C1], reporter_name="", vouchers=[])
    assert got["team_comment"].startswith("Dear anh/chị {assignee}, nhờ anh/chị")


def test_every_other_decision_keeps_the_old_comment(pack):
    wf, steps = pack
    for decision in NOT_TEAM[wf]:
        assert _text(steps, decision, [C1], vouchers=[])["team_comment"] == "", decision


@pytest.mark.parametrize(("decision", "state", "said"), [
    ("paid_voucher_used", "used", "đã sử dụng"),
    ("paid_voucher_unused", "unused", "chưa sử dụng")])
def test_inc032_adds_the_voucher_line_after_the_codes(decision, state, said):
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, "wf_ams_inc_03_2")
        got = _text(steps, decision, [C1], vouchers=[
            {"orderCode": C1, "serial": "VCMOCK2360", "state": state, "status_text": "x"}])
        assert got["team_comment"] == _expected(C1, voucher=f"- Voucher: VCMOCK2360: {said}")


def test_inc032_two_serials_are_one_voucher_line():
    steps = _wf_steps(W2, "wf_ams_inc_03_2")
    got = _text(steps, "paid_voucher_used", [C1, C2], vouchers=[
        {"orderCode": C1, "serial": "VC1", "state": "used"},
        {"orderCode": C2, "serial": "VC2", "state": "used"}])
    assert "\n- Voucher: VC1: đã sử dụng; VC2: đã sử dụng\n" in got["team_comment"]


# ── red when reverted ────────────────────────────────────────────────────────

def test_red_when_no_decision_writes_the_team_comment(pack):
    wf, steps = pack
    off = _with(steps["s06f_ticket_text"], "team_ids", "[]")
    assert _text(steps, PAID[wf][0], [C1], step=off, vouchers=[])["team_comment"] == ""


def test_red_when_the_voucher_line_is_dropped():
    steps = _wf_steps(W2, "wf_ams_inc_03_2")
    off = _with(steps["s06f_ticket_text"], "voucher_line", "''")
    got = _text(steps, "paid_voucher_used", [C1], step=off,
                vouchers=[{"serial": "VC1", "state": "used"}])
    assert "- Voucher:" not in got["team_comment"]
