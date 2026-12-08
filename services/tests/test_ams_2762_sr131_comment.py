"""SR-13.1 #2762 (2.3.1 → 2.4.0, spec ams-sr-13-1): epic TADS-2424 on not_sent, the named recipient («Nhờ [~người nhận]»),
the natural ticket comment and the «several messages in a short time» remark (TADS-68390). Split from
test_ams_2172_sr131_pack.py (size budget); its helpers are reused. Offline.
Comment SR-13.1 #2762: epic, người nhận, câu chữ tự nhiên, nhận xét nhiều OTP liên tiếp."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2172_sr131_pack import _derivation, _derive_step, _s05, _steps


# ------------------------------------------------------------------- #2762 (2.3.1): epic on not_sent, named recipient
def _ask_who(assignee) -> str:
    """The ``ask_who`` derivation of s05_text over a not_sent row with ``assignee`` as the table's Assignee.
    Chạy ``ask_who`` thật với Assignee của dòng bảng."""
    out, = _derive_step("s05_text", [{
        "check_id": "not_sent", "pl_row": "PL2.3", "assignee_row": assignee, "epic_row": "TADS-2424", "msg_count": 0,
        "window_label": "2026-11-06 15:10 – 2026-11-06 19:10 (giờ VN)", "lines": "", "sources": "", "need_text": "",
        "reply_result_row": "", "reply_cause_row": "", "channels": "", "failed_count": 0, "ticket_assignee": "", "reporter_user": "nv.mau13",
        "excluded_count": 0, "unchecked_count": 0, "window_text": "từ 15:10 đến 19:10 ngày 06/11/2026",
        "burst_note": ""}])
    return out["ticket_note"]


@pytest.mark.parametrize("conclusion", ["not_sent", "noti_not_received"])
def test_the_tads_not_sent_hand_off_makes_w1_02_write_pl_epic_and_the_named_assignee(conclusion):
    """Boundary SR-13.1 s06_handoff → WF-W1-02 (offline, W1-02's own expressions) for TADS not_sent (#2762): the card
    carries PL2.3, Assignee VietHQ3 and Epic TADS-2424 — W1-02 writes the epic (``epic_ok``) and the Assignee, and
    nothing asks W1-04 to move the ticket to «3. Testing» (that is system_sent only).
    Ranh giới SR-13.1 → W1-02 cho TADS không có tin: PL2.3 + Assignee + epic, không chuyển 3. Testing."""
    from services.runtime.specs.expr_engine import evaluate
    from services.tests._ams_need_info_w102 import resolve_handoff
    from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars, _steps as w1_steps, _tables

    s05 = _s05(conclusion, "TADS", msg_count=0)
    board = {"issue_key": "TADS-9204", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
             "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
             "s00a_jira_get_issue": {"monitor_name": "106178", "updated": "2026-12-01T08:00:00.000+0700"}}
    inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
    assert (inputs["pl"], inputs["epic"], inputs["assignee"], inputs["reply_to_testing"]) == (
        "PL2.3", "TADS-2424", "VietHQ3", None)
    assert inputs["assignee_from_monitor"] is None  # the table names the person / bảng đã có người
    assert "[~VietHQ3]" in inputs["ticket_note"] and "Nhờ dự án" not in inputs["ticket_note"]
    vars_ = _run_vars(ticket_monitor="106178", **{k: v for k, v in inputs.items() if k != "issue_key"})
    assert vars_["s00_run_inputs"]["rows_derived"][0]["pl_first"] == "PL2.3"
    pl_rows = [r for r in _tables()["ams_assignee_by_pl"] if (r["project"], r["pl"]) == ("TADS", "PL2.3")]
    vars_.update({"s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"], "created": "2026-12-01T08:00:00.000+0700",
                                          "priority": "High", "assignee": None},
                  "s02b_jira_get_edit_fields": {"items": [
                      {"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL2.3"}]},
                      {"id": "customfield_10101", "allowed_values": []}]},
                  "s02c_team_pic": {"rows_mapped": [{"assignee": ""}]},
                  "s01_mapping": {"rows_mapped": pl_rows}})
    step = w1_steps()["s02e_transform"]
    col = _resolve(step["inputs"]["rows"][0], vars_)
    col["due_date"] = "2026-12-03"
    for d in step["params"]["derivations"]:
        if d["as"] not in {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    assert col["epic_ok"] is True and col["fields"].get("customfield_10101") == "TADS-2424"
    assert col["fields"].get("assignee") == {"name": "VietHQ3"}


def test_the_not_sent_note_asks_the_named_assignee_and_never_invents_one():
    """Tester TADS-68345: «Nhờ dự án kiểm tra» ⇒ «Nhờ [assignee] kiểm tra». The name is the table's Assignee (a Jira
    mention, like W1-02's greeting); an empty Assignee, or one that is not a Jira user name, keeps the generic «dự án»
    (no name to give, no «Nhờ  kiểm tra», no free text).
    Red when reverted: the note still says «Nhờ dự án kiểm tra» for VietHQ3.
    Tên người nhận lấy từ bảng; trống ⇒ giữ «dự án», không bịa tên."""
    ask = " kiểm tra giúp em vì sao khách không nhận được tin."
    assert _ask_who("VietHQ3").endswith(" Nhờ [~VietHQ3]" + ask)
    assert _ask_who("").endswith(" Nhờ anh/chị bên dự án" + ask)
    assert _ask_who("Việt HQ").endswith(" Nhờ anh/chị bên dự án" + ask)
    assert _ask_who(" VietHQ3 ").endswith(" Nhờ anh/chị bên dự án" + ask)
    for note in (_ask_who("VietHQ3"), _ask_who("")):
        assert "Nhờ  " not in note and "[~]" not in note


def test_the_ask_who_derivation_sits_between_the_assignee_and_the_note_and_names_no_one():
    names = [d["as"] for d in _steps()["s05_text"]["params"]["derivations"]]
    assert names.index("handoff_assignee") < names.index("ask_who") < names.index("ticket_note")
    assert "Nhờ dự án kiểm tra" not in _derivation("s05_text", "ticket_note")


# ------------------------------------------------------------------- #2762 (2.4.0): natural comment, OTP bursts
def _count(msgs: list[dict], frm: str, to: str) -> dict:
    r, = _derive_step("s02b_count", [{"messages": msgs, "window_from": frm, "window_to": to}])
    return r


def _otp(at: str, channel: str = "sms", template: str = "OTP dang nhap") -> dict:
    return {"at": at, "channel": channel, "from_sys": "APPKHLC", "status": "delivered", "template": template}


def _mock_68390() -> list[dict]:
    """The ptt-notify mock answer for the masked phone of TADS-68390 (#2775): the real contract shape — sms, no template.
    Câu trả lời mock theo SĐT giả của TADS-68390 (đúng hình hợp đồng thật: không có mẫu tin)."""
    import json
    from pathlib import Path

    mock = json.loads((Path(__file__).resolve().parents[2] / "tools/mcp_mock/fixtures/ptt-notify.json").read_text("utf-8"))
    tool = next(t for t in mock["tools"] if t["name"] == "list_messages")
    return tool["fixture_overrides"]["0900000105"]["messages"]


def test_tads_68390_four_sms_in_seven_minutes_get_the_resend_remark():
    """TADS-68390 as PTT really answers (#2775 mock): 4 SMS from APPKHLC at 16:48, 16:49, 16:53, 16:55, no template ⇒
    one plain remark, no conclusion beyond it; without a template the run is not called OTP (owner question F-4).
    Red when reverted: no remark. / 4 SMS trong 7 phút ⇒ một câu nhận xét."""
    r = _count(_mock_68390(), "2026-12-07T14:48:00", "2026-12-07T18:48:00")
    assert r["burst_note"] == (" Số này nhận 4 tin trong khoảng 7 phút (16:48–16:55), có thể người dùng đã bấm gửi"
                               " lại nhiều lần.")


def test_four_otp_in_seven_minutes_get_the_resend_remark_tads_68390():
    """Same run when the messages are known to be OTP: «OTP» / «mã» only when every message of the run is an OTP.
    Rule (spec 2.4.0): ≥ 3 messages from one sender within 15 minutes.
    Red when reverted: no remark. / 4 tin OTP trong 7 phút ⇒ một câu nhận xét."""
    msgs = [_otp(f"2026-12-07T16:{m}:00+07:00") for m in ("48", "49", "53", "55")]
    r = _count(msgs, "2026-12-07T14:48:00", "2026-12-07T18:48:00")
    assert r["burst_note"] == (" Số này nhận 4 tin OTP trong khoảng 7 phút (16:48–16:55), có thể người dùng đã bấm gửi"
                               " lại mã nhiều lần.")
    assert r["window_text"] == "từ 14:48 đến 18:48 ngày 07/12/2026"
    note = _s05("system_sent", "TADS", msg_count=4, burst=r["burst_note"])["ticket_note"]
    assert "Số này nhận 4 tin OTP trong khoảng 7 phút (16:48–16:55)" in note
    assert note.index("từ PTT.") < note.index("Số này nhận") < note.index("Chi tiết từng tin")


def test_two_messages_or_a_spread_out_run_get_no_remark():
    two = _count([_otp("2026-12-07T16:48:00+07:00"), _otp("2026-12-07T16:49:00+07:00")],
                 "2026-12-07T14:48:00", "2026-12-07T18:48:00")
    spread = _count([_otp(f"2026-12-07T{h}:00:00+07:00") for h in ("15", "16", "17")],
                    "2026-12-07T14:48:00", "2026-12-07T18:48:00")
    edge = _count([_otp("2026-12-07T16:00:00+07:00"), _otp("2026-12-07T16:10:00+07:00"),
                   _otp("2026-12-07T16:16:00+07:00")], "2026-12-07T14:48:00", "2026-12-07T18:48:00")
    assert (two["burst_note"], spread["burst_note"], edge["burst_note"]) == ("", "", "")  # 16 minutes > 15


def test_a_mixed_run_says_tin_not_otp_and_one_minute_says_so():
    mixed = [_otp("2026-12-07T16:48:00+07:00"), _otp("2026-12-07T16:48:00+07:00"),
             {"at": "2026-12-07T16:48:30+07:00", "channel": "zns", "from_sys": "APPKHLC", "status": "sent"}]
    r = _count(mixed, "2026-12-07T00:00:00", "2026-12-07T23:59:59")
    assert r["burst_note"] == (" Số này nhận 3 tin trong cùng một phút (lúc 16:48), có thể người dùng đã bấm gửi lại"
                               " nhiều lần.")
    assert r["window_text"] == "ngày 07/12/2026"
    channel_otp = _count([_otp(f"2026-12-07T09:0{m}:00+07:00", channel="otp", template="") for m in (1, 2, 3)],
                         "2026-12-07T08:00:00", "2026-12-07T10:00:00")
    assert "tin OTP" in channel_otp["burst_note"]
    no_zone = _count([_otp("2026-12-07T09:01:00Z"), _otp("2026-12-07T09:02:00Z"), _otp("2026-12-07T09:03:00Z")],
                     "2026-12-07T08:00:00", "2026-12-07T10:00:00")
    assert no_zone["burst_note"] == ""  # no VN time ⇒ no remark (never a wrong clock)
    sources = _count([_otp("2026-12-07T09:01:00+07:00"), {**_otp("2026-12-07T09:02:00+07:00"), "from_sys": "WebVaccine"},
                      _otp("2026-12-07T09:03:00+07:00")], "2026-12-07T08:00:00", "2026-12-07T10:00:00")
    assert sources["burst_note"] == ""  # two senders, not one re-sent code / hai nguồn gửi khác nhau


def test_the_comments_read_like_a_person_wrote_them():
    """Owner 2026-12-07: result + what the receiver should do; no workflow-internal words, codes or blank slots.
    Comment chỉ nêu kết quả + việc cần làm; không chữ nội bộ, mã kỹ thuật, chỗ trống."""
    notes = [_s05(c, p, msg_count=0 if c == "not_sent" else 1)["ticket_note"]
             for c in ("not_sent", "system_sent", "need_info") for p in ("TADS", "VADS")]
    notes += [_s05("system_sent", "TADS")[k] for k in ("reply_result", "reply_cause")]
    for note in notes:
        for bad in ("Tra log PTT", "khung", "(giờ VN)", "PL2.", "Bước", "s0", "đã loại", "{", "[~]", "  ", "Hệ thống PTT",
                    "Hệ thống phát tin", "ams_", "check_id"):
            assert bad not in note, (bad, note)
    assert all(n.startswith("Em ") or n.startswith("Hệ thống ") or n.startswith("Các tin") for n in notes), notes


def test_many_messages_never_break_the_run_and_failed_ones_are_not_counted():
    """Review pass 3 F-1 / F-8: the run must not fail on a long PTT answer (expression size cap): above 60 VN-time
    messages there is no remark; a «gửi lỗi» message never counts as received.
    Red when reverted (n×n run search): OperationError at 50 / 71 messages.
    Nhiều tin không làm hỏng lượt; tin gửi lỗi không tính là đã nhận."""
    def many(n: int, step: int) -> list[dict]:
        return [_otp(f"2026-12-07T{(m // 60):02d}:{(m % 60):02d}:00+07:00", template="") for m in range(0, n * step, step)]

    fifty = _count(many(50, 1), "2026-12-07T00:00:00", "2026-12-07T23:59:59")
    assert fifty["burst_note"].startswith(" Số này nhận 16 tin trong khoảng 15 phút (00:00–00:15)")
    for n in (100, 300):
        r = _count(many(n, 2), "2026-12-07T00:00:00", "2026-12-07T23:59:59")
        assert (r["msg_count"], r["burst_note"]) == (n, ""), n
    failed = [_otp("2026-12-07T09:01:00+07:00"), {**_otp("2026-12-07T09:02:00+07:00"), "status": "failed"},
              _otp("2026-12-07T09:03:00+07:00")]
    assert _count(failed, "2026-12-07T08:00:00", "2026-12-07T10:00:00")["burst_note"] == ""
