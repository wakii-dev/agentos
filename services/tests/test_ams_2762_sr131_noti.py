"""SR-13.1 #2762 (2026-12-08, tester chạy thử 5 ca, spec ams-sr-13-1): (1) a ticket that says the customer got no
notification (noti / thông báo đẩy / thông báo app / «nhận push») and names no SMS / ZNS / OTP is concluded PL2.3 + the table's
Assignee like «không có tin», without a PTT call; (2) the two shapes the tester ran («thiếu giờ», «nhận nhiều OTP»)
take the same path as «có tin»: reply to the Requester + epic + «3. Testing»; (3) the «có tin» sentence names only the
channels that were really used. Offline; helpers reused from test_ams_2172_sr131_pack.py.
Ticket báo không nhận được thông báo ⇒ PL2.3 như không có tin; «thiếu giờ» / «nhiều OTP» đi như «có tin»; câu có tin gọn."""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2172_sr131_pack import (
    _P1, _derive_step, _pack, _s00c, _s05, _steps, _wf)

# ------------------------------------------------------------------------------------------ (1) noti detection
#: written the way the ticket text is kept (folded: lower-case, no accents) / chữ ticket đã bỏ dấu
NOTI_ONLY = [
    "khach khong nhan duoc noti tren app",
    "khach bao khong nhan duoc notification sau khi dat don",
    "khong thay thong bao day ve may khach",
    "khach khong nhan duoc push",
    "khong thay push ve may, push app bi tat",
    "app push khong ve",
    "khach khong nhan duoc thong bao tren app",
    "thong bao app khong hien",
    "khong co thong bao ung dung",
    "khach cai lai app van khong nhan noti, notifications bi tat?",
]
#: the safe side: anything else named (OTP, SMS, ZNS, a plain message, a verification code) ⇒ the PTT check as before;
#: a plain «thông báo» is not a push notification / còn lại giữ đường tra PTT
NOT_NOTI = [
    "khach khong nhan duoc otp va noti",
    "khong nhan noti, sms cung khong ve",
    "noti va zns deu khong ve",
    "khong nhan tin nhan thong bao app",
    "ma xac thuc va thong bao app khong ve",
    "thong bao day du thong tin don hang",          # «thông báo đầy đủ», not «thông báo đẩy»
    "khach nhan thong bao loi khi dat hang",        # a generic «thông báo» (error message)
    "khach muon thong bao cho nguoi than",
    "notify khach khi don xong",                    # not the word «noti» / «notification»
    "pushed code len kho",                          # «push» only as a whole word
    "khach bao push don hang chua len he thong",    # «push đơn» is another job, not a notification
    "da push lai don len oms",
    "khach co push don nhung chua len he thong",
    "da thay push don tren oms",
    "nhan push don hang that bai",
    "thong bao day la loi he thong",                # «thông báo đầy là lỗi…», not a push
    "khach khong nhan duoc email xac nhan, co noti",  # another channel named
    "khach khong nhan duoc zalo, thong bao tren app co hien",
    "khach khong nhan duoc tin. notification: da gui",
]


@pytest.mark.parametrize("text", NOTI_ONLY)
def test_a_noti_only_ticket_is_concluded_without_phone_date_or_ptt(text):
    """No phone and no date on the ticket is fine for noti: nothing is looked up in PTT.
    Red when reverted: state need_info (no phone / date) ⇒ the Requester is asked for data that is not needed.
    Ticket noti không cần SĐT / ngày vì không tra PTT."""
    assert _s00c(text)["state"] == "noti"


@pytest.mark.parametrize("text", NOT_NOTI)
def test_anything_that_may_be_a_message_or_not_a_push_keeps_the_ptt_path(text):
    """Red when the exclusion list is dropped: «noti + OTP» would be concluded PL2.3 without looking at the log.
    Có nhắc SMS / ZNS / OTP / tin nhắn / mã xác thực, hoặc không phải noti ⇒ không kết luận noti."""
    assert _s00c(text + f" sdt {_P1} ngay 19/11")["state"] == "ready"


def test_a_typed_channel_of_sms_zns_or_otp_keeps_the_ptt_path_and_the_scope_comes_first():
    text = "khach khong nhan duoc noti tren app"
    assert _s00c(text, channel="otp")["state"] == "need_info"  # no phone / date typed ⇒ asks, never noti
    assert _s00c(text, channel="sms", phone=_P1, date="2026-11-19")["state"] == "ready"
    assert _s00c(text, channel="")["state"] == "noti"
    assert _s00c(text, project="FADS")["state"] == "out_of_scope"  # R-1: another project is never concluded


def test_a_text_above_the_regex_cap_is_never_read_as_noti():
    """The engine answers «no match» above 10 000 characters, so a very long ticket must not turn into a silent noti
    (an OTP mention past the cap would be missed). Quá trần regex ⇒ không đọc là noti."""
    assert _s00c("khong nhan duoc noti " + "xx " * 4_000)["state"] == "need_info"


def test_the_noti_patterns_fit_the_engine_regex_cap():
    derivations = {d["as"]: d["expr"] for d in _steps()["s00c_ticket_fields"]["params"]["derivations"]}
    for name in ("noti_hit", "other_hit"):
        # the pattern is the longest quoted piece of the expression (the other pieces are column names)
        pattern = max(derivations[name].split("'"), key=len)
        assert 50 < len(pattern) <= 200, (name, len(pattern))  # > 200: the engine answers «no match» silently


# ---------------------------------------------------------------------------- (1) conclusion, rows, hand-off
def _rows(conclusion: str) -> dict:
    tab = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    return {r["project"]: r for r in tab["rows"] if (r["use_case"], r["conclusion"]) == ("SR-13.1", conclusion)}


def test_the_noti_rows_are_the_not_sent_rows_in_the_table_not_code():
    """PL, Assignee and epic come from the table (R-8): the noti conclusion is a row, the same as «không có tin»
    for both projects, and no step names the PL or the person.
    Red when a row is dropped: the s04 lookup finds nothing and no PL is handed over. / PL, người, epic là dữ liệu bảng."""
    noti, sent = _rows("noti_not_received"), _rows("not_sent")
    assert set(noti) == {"TADS", "VADS"}
    for project in ("TADS", "VADS"):
        pick = ("pl", "assignee", "epic", "team", "priority", "labels", "requester_reply_result", "requester_reply_cause")
        assert {k: noti[project][k] for k in pick} == {k: sent[project][k] for k in pick}, project
    assert (noti["TADS"]["pl"], noti["TADS"]["assignee"], noti["TADS"]["epic"]) == ("PL2.3", "VietHQ3", "TADS-2424")
    assert noti["VADS"]["epic"] == ""
    body = json.dumps([_steps()[s] for s in ("s05_text", "s06_handoff", "s04_conclusion")], ensure_ascii=False)
    assert "VietHQ3" not in body and "PL2." not in body.replace("PL2.2/", "")


def test_the_sr_13_1_conclusion_rows_are_one_per_key_and_equal_the_generator_output():
    """A hand-spliced finished pack once got the noti rows twice (a lookup on the key would silently take the first):
    one row per (use_case, project, conclusion), and the same rows the generator writes from the overlay.
    Một dòng cho mỗi khoá; đúng bằng bộ sinh."""
    from services.tests._dwf_finish_support import finished_text
    from services.tests.test_ams_2172_sr131_pack import STEM

    def mine(pack: dict) -> list[dict]:
        tab = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
        return [r for r in tab["rows"] if r["use_case"] == "SR-13.1"]

    rows = mine(_pack())
    keys = [(r["project"], r["conclusion"]) for r in rows]
    assert len(keys) == len(set(keys)) == 8, keys
    key = lambda r: (r["project"], r["conclusion"])  # noqa: E731
    assert sorted(rows, key=key) == sorted(mine(json.loads(finished_text(STEM))), key=key)


def test_the_noti_state_is_decided_by_the_rule_table_and_skips_the_ptt_steps_and_the_image():
    steps = _steps()
    rule = next(r for r in steps["s03_detect"]["params"]["rules"] if r["id"] == "noti_not_received")
    assert rule["conditions"] == [{"column": "state", "op": "==", "value": "noti"}]
    assert steps["s02_list_messages"]["guard"] == "s00c_ticket_fields.rows_derived.0.state == 'ready'"
    assert steps["s02b_count"]["guard"] == "s00c_ticket_fields.rows_derived.0.state == 'ready'"
    assert "noti_not_received" not in steps["s05h_evidence"]["guard"]  # no PTT table, so no image
    assert "'noti_not_received'" in steps["s06_handoff"]["guard"]
    assert {"phone", "date_from", "date_to"} == set(steps["s02_list_messages"]["params"])


def test_the_noti_hand_off_is_not_sent_without_a_reply_and_the_note_asks_the_assignee():
    """Same card as «không có tin»: PL2.3 + Assignee + epic, nothing to the Requester, no «3. Testing».
    Red when the s05 branch is dropped: the note is empty ⇒ W1-02 has nothing to write. / Cùng thẻ như không có tin."""
    for project, epic in (("TADS", "TADS-2424"), ("VADS", None)):
        out = _s05("noti_not_received", project, msg_count=0)
        assert (out["handoff_pl"], out["handoff_assignee"], out["handoff_epic"], out["handoff_to_testing"]) == (
            "PL2.3", "VietHQ3", epic, None), project
        assert (out["reply_result"], out["reply_cause"]) == ("", "")
        assert out["ticket_note"] == ("Khách báo không nhận được thông báo trên app. Nhờ [~VietHQ3] hỗ trợ yêu cầu này "
                                      "giúp AMS ạ.")  # AMS template row 6 (09/12)
        for bad in ("PTT", "SMS", "PL2.", "khung", "Bước", "  "):
            assert bad not in out["ticket_note"], bad


def test_the_golden_pins_noti_and_the_mixed_ticket():
    rows = (_golden_path()).read_text("utf-8").splitlines()[1:]
    cases = {c["id"]: c["expect"]["decisions"] for c in map(json.loads, rows)}
    hand = "outputs.s06_handoff.inputs."
    for cid, epic in (("noti_only_tads_goes_to_project_without_ptt", "TADS-2424"),
                      ("noti_only_vads_same_conclusion_no_epic", None)):
        got = cases[cid]
        assert got["calls.ptt-notify.list_messages"] == 0 and got["writes"] == 0
        assert (got[hand + "pl"], got[hand + "assignee"], got[hand + "epic"]) == ("PL2.3", "VietHQ3", epic)
        assert got["outputs.s00c_ticket_fields.rows_derived.0.state"] == "noti"
    mixed = cases["noti_and_otp_mentioned_keeps_the_ptt_check"]
    assert mixed["calls.ptt-notify.list_messages"] == 1  # noti + OTP: the log is still read
    assert mixed["outputs.s03_detect.decisions"][0]["check_id"] == "system_sent"


def _golden_path():
    from services.tests.test_ams_2172_sr131_pack import GOLDEN, WF

    return GOLDEN / f"{WF}.jsonl"


# ------------------------------------------------------- (2) «thiếu giờ» and «nhận nhiều OTP» = the «có tin» path
def _hand_off(ticket_text: str, messages: list[dict]) -> tuple[dict, dict]:
    """The real chain on one ticket: s00c → s00d → s02b → s05 (the TADS system_sent row) → the hand-off inputs →
    the W1-02 run inputs. Chuỗi thật từ chữ ticket tới đầu vào W1-02."""
    from services.tests._ams_need_info_w102 import resolve_handoff
    from services.tests.test_ams_w1_02_conclusion_approval import _run_vars

    ticket = _s00c(ticket_text)
    assert ticket["state"] == "ready", ticket["need_text"]
    win, = _derive_step("s00d_window", [{"date": ticket["date_iso"], "time": ticket["time_text"],
                                         "time_ok": ticket["time_ok"], "date_ok": ticket["date_ok"]}])
    count, = _derive_step("s02b_count", [{"messages": messages, "window_from": win["window_from"],
                                          "window_to": win["window_to"]}])
    assert count["msg_count"] == len(messages), count  # the messages are inside the window
    tab = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    row = next(r for r in tab["rows"] if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", "system_sent"))
    note, = _derive_step("s05_text", [{
        "check_id": "system_sent", "pl_row": row["pl"], "assignee_row": row["assignee"], "epic_row": row["epic"],
        "msg_count": count["msg_count"], "window_label": count["window_label"], "lines": count["lines"],
        "sources": count["sources"], "need_text": "", "reply_result_row": "", "reply_cause_row": "",
        "channels": count["channels_text"], "failed_count": count["failed_count"], "ticket_assignee": "", "reporter_user": "nv.mau13",
        "excluded_count": count["excluded_count"], "unchecked_count": count["unchecked_count"],
        "window_text": count["window_text"], "burst_note": count["burst_note"]}])
    board = {"issue_key": "TADS-9300", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
             "s05_text": {"rows_derived": [note]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
             "s00a_jira_get_issue": {"monitor_name": "106178", "updated": "2026-12-07T08:00:00.000+0700"}}
    inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
    vars_ = _run_vars(ticket_monitor="106178", **{k: v for k, v in inputs.items() if k != "issue_key"})
    return inputs, vars_["s00_run_inputs"]["rows_derived"][0]


def _sms(at: str) -> dict:
    return {"at": at, "channel": "sms", "from_sys": "APPKHLC", "status": "sent"}


#: (ticket text, the PTT answer) — «thiếu giờ» has a date and no hour ⇒ the whole day; «nhiều OTP» is the PTT answer
#: the mock gives for TADS-68390 (#2775), four SMS from APPKHLC in seven minutes.
SHAPES = {
    "missing_hour": (f"khach khong nhan duoc ma, sdt {_P1}, ngay 05/12/2026",
                     [_sms("2026-12-05T09:10:00+07:00"), {**_sms("2026-12-05T14:05:00+07:00"), "channel": "zns"}]),
    "several_otp": (f"khach nhan nhieu ma otp, sdt {_P1}, ngay 07/12/2026 luc 16h48",
                    [_sms(f"2026-12-07T16:{m}:00+07:00") for m in ("48", "49", "53", "55")]),
    "with_hour": (f"sdt {_P1} nhan otp ngay 19/10/2026 luc 9h33", [_sms("2026-10-19T09:30:00+07:00")]),
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_missing_hour_and_several_otp_take_the_same_path_as_a_normal_message(shape):
    """The tester's ruling (2026-12-08): «thiếu giờ» and «nhận nhiều OTP» behave like «có tin»: the Requester is answered,
    the epic TADS-2424 is set, the ticket goes to «3. Testing», PL2.2 with the Assignee = the Monitor. Same hand-off for
    all three shapes (offline TADS-68384 / TADS-68390 gave PL2.2).
    Red when `handoff_to_testing` / `handoff_epic` is gated on the window or the burst remark.
    Thiếu giờ / nhiều OTP: trả Requester + epic + 3. Testing như ca có tin."""
    ticket, messages = SHAPES[shape]
    inputs, w102 = _hand_off(ticket, messages)
    assert (inputs["pl"], inputs["epic"], inputs["reply_to_testing"], inputs["assignee_from_monitor"]) == (
        "PL2.2", "TADS-2424", True, True)
    assert inputs["assignee"] is None and inputs["reply_result"] and inputs["reply_cause"]
    assert inputs["reply_result"].startswith("Hệ thống đã gửi ") and inputs["reply_cause"].startswith("Các tin trên được gửi từ: ")
    assert _P1.replace(" ", "") not in json.dumps(inputs, ensure_ascii=False)
    assert (w102["pl_first"], w102["reply_keep_status"]) == ("PL2.2", False)  # W1-04 replies, then «3. Testing»


def test_the_several_otp_shape_adds_the_remark_to_the_comment_and_the_reply():
    ticket, messages = SHAPES["several_otp"]
    inputs, _ = _hand_off(ticket, messages)
    remark = "Số này nhận 4 tin trong khoảng 7 phút (16:48–16:55), có thể người dùng đã bấm gửi lại nhiều lần."
    assert remark in inputs["ticket_note"] and remark in inputs["reply_cause"]


# ------------------------------------------------------------------- (3) the «có tin» sentence, shorter
def _note(**count) -> str:
    return _s05("system_sent", "TADS", **count)["ticket_note"]


def test_the_system_sent_note_says_how_many_of_which_channel_from_where_and_nothing_else():
    """«hệ thống đã gửi 4 tin SMS tới số của khách, từ APPKHLC» — no fixed «SMS / ZNS / OTP», no «(4 đã gửi)».
    Red when reverted: the note says «có gửi 4 tin SMS / ZNS / OTP … (4 đã gửi)».
    Câu có tin gọn: số tin + kênh thực có + nguồn."""
    count, = _derive_step("s02b_count", [{"messages": [_sms(f"2026-12-07T16:{m}:00+07:00") for m in ("48", "49", "53", "55")],
                                          "window_from": "2026-12-07T14:48:00", "window_to": "2026-12-07T18:48:00"}])
    assert (count["channels_text"], count["failed_count"]) == ("SMS", 0)
    out, = _derive_step("s05_text", [{
        "check_id": "system_sent", "pl_row": "PL2.2", "assignee_row": "", "epic_row": "TADS-2424", "msg_count": 4,
        "window_label": "", "lines": count["lines"], "sources": count["sources"], "need_text": "",
        "reply_result_row": "", "reply_cause_row": "", "channels": count["channels_text"], "failed_count": 0,
        "ticket_assignee": "", "reporter_user": "nv.mau13", "excluded_count": 0, "unchecked_count": 0, "window_text": count["window_text"],
        "burst_note": count["burst_note"]}])
    assert out["ticket_note"].startswith(
        "Em đã kiểm tra log gửi tin từ 14:48 đến 18:48 ngày 07/12/2026: hệ thống đã gửi 4 tin SMS tới số của khách, từ APPKHLC.")
    assert "SMS / ZNS / OTP" not in out["ticket_note"] and "đã gửi)" not in out["ticket_note"]


def test_mixed_channels_are_listed_sorted_and_a_failed_message_is_still_said():
    msgs = [_sms("2026-12-07T09:00:00+07:00"), {**_sms("2026-12-07T09:30:00+07:00"), "channel": "zns", "status": "failed"},
            {**_sms("2026-12-07T10:00:00+07:00"), "channel": "otp"}]
    count, = _derive_step("s02b_count", [{"messages": msgs, "window_from": "2026-12-07T00:00:00",
                                          "window_to": "2026-12-07T23:59:59"}])
    assert (count["channels_text"], count["failed_count"]) == ("OTP / SMS / ZNS", 1)
    note = _note(msg_count=3, channels=count["channels_text"], failed=1)
    assert "hệ thống đã gửi 3 tin OTP / SMS / ZNS tới số của khách, từ PTT (1 tin gửi lỗi)." in note
    assert "(1 tin gửi lỗi)" not in _note(msg_count=3, channels="SMS", failed=0)


def test_a_message_without_a_channel_does_not_leave_a_blank_in_the_sentence():
    note = _note(msg_count=2, channels="")
    assert "hệ thống đã gửi 2 tin tới số của khách, từ PTT." in note and "  " not in note
    count, = _derive_step("s02b_count", [{"messages": [{**_sms("2026-12-07T09:00:00+07:00"), "channel": ""}],
                                          "window_from": "2026-12-07T00:00:00", "window_to": "2026-12-07T23:59:59"}])
    assert count["channels_text"] == ""


def test_the_requester_reply_is_unchanged_by_the_shorter_note():
    out = _s05("system_sent", "TADS", msg_count=4)
    assert out["reply_result"].startswith("Hệ thống đã gửi 4 tin tới số của khách từ 15:10 đến 19:10 ngày 06/11/2026: ")
    assert out["reply_cause"].startswith("Các tin trên được gửi từ: PTT.")


def test_the_workflow_is_one_version_and_the_noti_comment_is_recorded():
    assert _wf()["version"] == "2.5.3"  # 2.5.3: INC-26.01 branch only (#2681)
    assert any("noti" in c and "2026-12-08" in c for c in _pack()["_comment"])


# ------------------------------------------------------------------ OQ-F (owner, 2026-12-08): keep the assignee on the ticket
def test_a_ticket_that_already_has_an_assignee_keeps_that_person_on_system_sent():
    """TADS system_sent: the Monitor becomes the Assignee only when nobody is assigned yet.
    Red when reverted: assignee_from_monitor stays true ⇒ W1-02 overwrites the person on the ticket.
    Ticket đã có người được giao ⇒ giữ người đó; chưa có ⇒ Monitor."""
    tab = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    row = next(r for r in tab["rows"] if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", "system_sent"))

    def run(ticket_assignee):
        out, = _derive_step("s05_text", [{
            "check_id": "system_sent", "pl_row": row["pl"], "assignee_row": row["assignee"], "epic_row": row["epic"],
            "msg_count": 1, "window_label": "", "lines": "x", "sources": "PTT", "need_text": "", "reply_result_row": "",
            "reply_cause_row": "", "channels": "SMS", "failed_count": 0, "ticket_assignee": ticket_assignee,
            "reporter_user": "nv.mau13", "excluded_count": 0, "unchecked_count": 0, "window_text": "ngày 07/12/2026",
            "burst_note": ""}])
        return out

    free, taken = run(""), run("tran.van.a")
    assert free["handoff_assignee_from_monitor"] is True
    assert taken["handoff_assignee_from_monitor"] is None
    for out in (free, taken):  # nothing else changes: PL, epic, Testing, no table Assignee
        assert (out["handoff_pl"], out["handoff_epic"], out["handoff_to_testing"], out["handoff_assignee"]) == (
            "PL2.2", "TADS-2424", True, None)
    # noti rows with a table Assignee never use the Monitor, taken or not (not_sent follows the ticket since 2.5.1:
    # test_ams_2762_sr131_not_sent_note.py)
    ns = next(r for r in tab["rows"] if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", "TADS", "noti_not_received"))
    out, = _derive_step("s05_text", [{
        "check_id": "noti_not_received", "pl_row": ns["pl"], "assignee_row": ns["assignee"], "epic_row": ns["epic"],
        "msg_count": 0, "window_label": "", "lines": "", "sources": "", "need_text": "", "reply_result_row": "",
        "reply_cause_row": "", "channels": "", "failed_count": 0, "ticket_assignee": "tran.van.a",
        "reporter_user": "nv.mau13", "excluded_count": 0, "unchecked_count": 0, "window_text": "ngày 07/12/2026",
        "burst_note": ""}])
    assert (out["handoff_assignee"], out["handoff_assignee_from_monitor"]) == ("VietHQ3", None)


def test_the_s05_input_reads_the_assignee_name_the_jira_skill_returns():
    row = _steps()["s05_text"]["inputs"]["rows"][0]
    assert row["ticket_assignee"] == "${s00a_jira_get_issue.assignee_name?}"
