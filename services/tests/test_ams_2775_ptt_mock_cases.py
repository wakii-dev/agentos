"""#2775 — the ptt-notify mock answers the five tester cases of SR-13.1 by phone.

Tester tickets TADS-68384/85/87/90/91 carry real PTT logs (screenshots) for five cases: messages
in the window, no message, messages only outside the ±2 h window, a date without a time, and
four OTP SMS in seven minutes. The mock (``tools/mcp_mock/fixtures/ptt-notify.json``) now picks
its answer by ``phone`` (``fixture_by_argument``): SYNTHETIC numbers 0900000101…105, one per
case, with the times / channels / sources / states of those logs (no message text, no code).

Kiểm: chạy wf_ams_sr_13_1 offline trên đúng mock đó với 5 ticket mẫu (SĐT + ngày giờ đọc từ mô
tả như ticket tester viết) và chốt kết luận, khung tra, số tin, số tin bị loại, câu trả lời.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc032_doubles import platform_run_ids
from tools.mcp_mock.answers import resolve_output

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "workflow_golden" / "wf_ams_sr_13_1.jsonl"
FIXTURE = ROOT / "tools" / "mcp_mock" / "fixtures" / "ptt-notify.json"
PACK_FILE = "ams-w2-order-payment-investigation.json"
#: Synthetic mock keys (never real customers) / Số giả làm khoá mock
PHONES = {f"09000001{n:02d}" for n in range(1, 6)}
#: Phone shape as SR-13.1 reads it (0 / +84, optional . - space) / Dạng SĐT như SR-13.1 đọc
_PHONE_RE = re.compile(r"(?<!\d)(?:0|\+?84)[ .\-]?[35789](?:[ .\-]?\d){8}(?!\d)")
#: Tickets that write the phone the +84 way: the workflow turns it into the 0… mock key
#: Ticket ghi SĐT dạng +84: workflow chuẩn hoá về 0… để khớp khoá mock
_WRITTEN = {"0900000105": "+84 900 000 105"}


def _phones(text: str) -> set[str]:
    # Every phone in the text, normalised to 0… / Mọi SĐT trong text, chuẩn hoá về 0…
    out = set()
    for raw in _PHONE_RE.findall(text):
        digits = re.sub(r"[^0-9]", "", raw)
        out.add("0" + digits[2:] if digits.startswith("84") and len(digits) == 11 else digits)
    return out


# #2762 2.4.0: the comment as a person writes it (result + what the receiver does), only the real channels
# Comment tự nhiên (kết quả + việc người nhận làm), chỉ kênh thực có
_SENT_NOTE = ("Em đã kiểm tra log gửi tin {w}: hệ thống đã gửi {n} tin {ch} tới số của khách, từ {src}.{b} "
              "Chi tiết từng tin ở ảnh đính kèm.{x}")
# #2762 2.5.1: the tester's sentence + the ticket's Assignee, none => the Monitor (here monitor.mau13); the searched
# period + the dropped count follow only when messages were dropped / Câu của tester + Monitor khi ticket chưa có Assignee
_NONE_NOTE = ("Khách hàng báo có nhận được OTP nhưng check log PTT thì không thấy gửi. "
              "Nhờ anh/chị [~monitor.mau13] kiểm tra.{x}")
_BURST = (" Số này nhận 4 tin trong khoảng 7 phút (16:48–16:55), có thể người dùng đã bấm gửi lại nhiều lần.")
_TWO = ("2026-12-07 07:54 ZNS từ SendRatingFLC (đã gửi); "
        "2026-12-07 07:39 SMS từ APPKHLC (đã gửi)")
_FOUR = "; ".join(f"2026-12-07 {t} SMS từ APPKHLC (đã gửi)"
                  for t in ("16:55", "16:53", "16:49", "16:48"))
_X1 = " Ngoài khoảng thời gian này còn 1 tin khác, em không tính."
_X2 = " Ngoài khoảng thời gian này còn 2 tin khác, em không tính."

#: (case id, tester ticket, phone, "ngày nhận" as the tester wrote it, window, check, count,
#:  excluded, reply_result list part or None, sources) / Các ca của tester
CASES = [
    ("has_messages", "TADS-68385", "0900000101", "7/12 7h40",
     ("2026-12-07T05:40:00", "2026-12-07T09:40:00"), "system_sent", 2, 1, _TWO,
     "APPKHLC, SendRatingFLC"),
    ("no_messages", "TADS-68391", "0900000102", "7/12 10h",
     ("2026-12-07T00:00:00", "2026-12-07T23:59:59"), "not_sent", 0, 0, None, ""),
    ("outside_window", "TADS-68387", "0900000103", "22/11 13h30",
     ("2026-11-22T11:30:00", "2026-11-22T15:30:00"), "not_sent", 0, 2, None, ""),
    ("date_without_time", "TADS-68384", "0900000104", "7/12",
     ("2026-12-07T00:00:00", "2026-12-07T23:59:59"), "system_sent", 2, 1, _TWO,
     "APPKHLC, SendRatingFLC"),
    ("many_otp", "TADS-68390", "0900000105", "7/12 16h48",
     ("2026-12-07T14:48:00", "2026-12-07T18:48:00"), "system_sent", 4, 0, _FOUR, "APPKHLC"),
]


def _label(window: tuple[str, str]) -> str:
    # The searched period as the comment writes it (whole day ⇒ «ngày dd/mm/yyyy») / Khoảng tra như comment viết
    (d0, t0), (d1, t1) = (w.split("T") for w in window)
    day = f"{d0[8:10]}/{d0[5:7]}/{d0[:4]}"
    return f"ngày {day}" if (t0[:5], t1[:5]) == ("00:00", "23:59") else f"từ {t0[:5]} đến {t1[:5]} ngày {day}"


def _issue(key: str, phone: str, when: str) -> dict:
    """A ticket worded like the tester's (phone + date/time in the description).
    Ticket viết giống ticket tester (SĐT + ngày giờ trong mô tả)."""
    return {
        "attachments": [], "comments": [], "created": "2026-12-07T17:00:00.000+0700",
        "description": ("Khách không thao tác gì tại Long Châu nhưng nhận được nhiều tin nhắn "
                        f"OTP.\r\nEm gửi thông tin KH KN: SĐT nhận OTP {phone}, ngày nhận: "
                        f"{when}\r\nNhờ anh chị kiểm tra nguồn phát sinh OTP KH nhận là từ "
                        "nguồn nào."),
        "issuetype": "Support Request", "key": key, "labels": [], "links": [],
        "monitor": "Monitor Mẫu 13", "monitor_email": "monitor.mau13@mock.example",
        "monitor_name": "monitor.mau13", "reporter": "nv.mau13", "status": "0. OPEN",
        "summary": f"[Mẫu] KH phản ánh nhận được OTP dù không thao tác đăng nhập ({key})",
        "updated": "2026-12-07T17:00:00.000+0700",
    }


def _case(i: int, row: tuple) -> dict:
    cid, _tester, phone, when, window, check, count, excluded, lines, sources = row
    key = f"TADS-{9301 + i}"
    label = _label(window)
    sent = check == "system_sent"
    channels = " / ".join(sorted(set(re.findall(r"\d{2}:\d{2} (\w+) từ", lines or ""))))
    burst = _BURST if cid == "many_otp" else ""
    note = (_SENT_NOTE.format(w=label, n=count, ch=channels, src=sources, b=burst, x=_X1 if excluded == 1 else "")
            if sent else _NONE_NOTE.format(x=({0: "", 1: _X1, 2: _X2}[excluded] and f" Em đã kiểm tra log gửi tin {label}." + {1: _X1, 2: _X2}[excluded])))
    decisions = {
        "run.status": "succeeded",
        "calls.ptt-notify.list_messages": 1,
        "outputs.s00d_window.rows_derived.0.window_from": window[0],
        "outputs.s00d_window.rows_derived.0.window_to": window[1],
        "outputs.s03_detect.decisions.0.check_id": check,
        "outputs.s03_detect.decisions.0.message_count": count,
        "outputs.s02b_count.rows_derived.0.excluded_count": excluded,
        "outputs.s06_handoff.inputs.pl": "PL2.2" if sent else "PL2.3",
        "outputs.s06_handoff.inputs.reply_result": (
            f"Hệ thống đã gửi {count} tin tới số của khách {label}: {lines}."
            if sent else ""),
        "outputs.s06_handoff.inputs.reply_cause": (
            f"Các tin trên được gửi từ: {sources}.{burst}"
            if sent else ""),
        "outputs.s06_handoff.inputs.ticket_note": note,
        "writes": 0,
    }
    return {
        "approvals": [], "as_user": "requester", "id": cid, "kind": check,
        "expect": {"decisions": decisions, "evidence": [
            {"conclusion": "outputs.s03_detect.decisions", "tools": ["ptt-notify.list_messages"]}]},
        "mock": {"fixtures": {}, "records": {"jira-requester-read": [
            {"key": key, "outputs": {"jira_get_issue": _issue(key, _WRITTEN.get(phone, phone),
                                                              when)}}]}},
        "trigger": {"type": "run", "inputs": {
            "issue_key": key, "issue_type": "Support Request", "project_key": "TADS"}},
    }


@pytest.fixture(scope="module")
def scored(tmp_path_factory) -> tuple[int, dict, Path]:
    # Golden config of SR-13.1 + the five cases / Cấu hình golden SR-13.1 + 5 ca
    work = tmp_path_factory.mktemp("sr131_ptt_cases")
    config = GOLDEN.read_text(encoding="utf-8").splitlines()[0]
    golden = work / "wf_ams_sr_13_1_tester_cases.jsonl"
    golden.write_text("\n".join([config] + [json.dumps(_case(i, r), ensure_ascii=False)
                                            for i, r in enumerate(CASES)]) + "\n",
                      encoding="utf-8")
    out = work / "run"
    workflows = compile_workflows(load_pack_file(PACK_FILE), "long_chau")
    with platform_run_ids("wf_ams_sr_13_1"):
        code, scores, _ = run_golden(golden, out, workflows, tenant="long_chau")
    return code, scores, out


def test_every_tester_case_gets_the_expected_conclusion(scored):
    _code, scores, _out = scored
    by_id = {c["id"]: c for c in scores["cases"]}
    assert set(by_id) == {r[0] for r in CASES}
    for cid, case in by_id.items():
        assert case["strict"], (cid, case["failed_fields"])
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["evidence_rate"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0


def test_the_only_phones_in_the_run_are_the_synthetic_mock_keys(scored):
    """The golden PII gate counts the phones the ticket text carries; they must be the five
    synthetic keys and nothing else (no real number leaks through the mock or the run).
    Cổng PII đếm SĐT trong ticket; chỉ được là 5 số giả."""
    _code, scores, out = scored
    assert _phones((out / "results.jsonl").read_text(encoding="utf-8")) == PHONES
    assert scores["metrics"]["pii_hits"] > 0  # the synthetic keys, nothing hidden


def test_the_fixture_holds_no_real_phone_and_no_message_text():
    raw = FIXTURE.read_text(encoding="utf-8")
    assert _phones(raw) == PHONES
    tool = json.loads(raw)["tools"][0]
    assert tool["fixture_by_argument"] == "phone"
    assert set(tool["fixture_overrides"]) == PHONES
    for answer in tool["fixture_overrides"].values():
        for message in answer["messages"]:
            assert set(message) == {"at", "channel", "from_sys", "status"}


def test_another_phone_keeps_the_default_answer():
    # Other phones (goldens, SR-15.1, INC-10.1) still get the default / Số khác vẫn trả mặc định
    args = {"phone": "090****131", "from": "2026-10-19", "to": "2026-10-19"}
    default = json.loads(FIXTURE.read_text(encoding="utf-8"))["tools"][0]["fixtures"]["default"]
    assert resolve_output("ptt-notify", "list_messages", args) == default
    picked = resolve_output("ptt-notify", "list_messages",
                            {**args, "phone": "0900000102"})
    assert picked == {"messages": []}
