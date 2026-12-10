"""#2172 (spec ams-sr-13-1 R-1…R-9) — wf_ams_sr_13_1 2.1.0 «Kiểm tra SMS/ZNS/OTP» in the W2 pack.

The workflow is a hand-written fragment that REPLACES the draft workflow of the same id (the overlay holds the draft back
with ``deploy: false``): project scope from DATA, the ticket read with the requester's Jira account, phone / date / time
typed at run time or read from the ticket (the phone by W1's ``ams_required_fields`` row), window ±2h / whole day,
``list_messages`` 1.1.0, the decision by message count, PL + assignee from ``ams_w2_conclusions``, an evidence image and
ONE WF-W1-02 card for both conclusions (INC-08.1 standard). The UC itself never writes Jira: missing data stops it
``need_info`` (degraded). The behaviour is scored by the golden ``wf_ams_sr_13_1.jsonl`` (``test_s3_w2_golden.py``);
this file pins what a golden cannot see — the shape of the pack.

Offline: the checked-in pack + the generator, no DB.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_sr_13_1"
STEM = "ams-w2-order-payment-investigation"


def _pack() -> dict:
    return json.loads((PACKS / f"{STEM}.json").read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


# ------------------------------------------------------------------------------- the workflow (R-1…R-9)
def test_the_fragment_replaces_the_draft_workflow_and_equals_the_generator():
    from services.tests._dwf_finish_support import finished_text

    overlay = json.loads((PACKS / f"authoring/{STEM}.json").read_text("utf-8"))
    assert overlay["workflows"][WF] == {"deploy": False}  # the draft is held back ...
    assert "wf_ams_sr_13_1" in overlay["include_workflows"]  # ... and the fragment carries the body
    gen = next(w for w in json.loads(finished_text(STEM))["workflows"] if w["id"] == WF)
    assert json.dumps(_wf(), ensure_ascii=False, sort_keys=True) == json.dumps(gen, ensure_ascii=False, sort_keys=True)
    assert [w["id"] for w in _pack()["workflows"]].count(WF) == 1
    assert f"workflow:{WF}" in _pack()["intent_labels"]
    # 2.2.2 (#2562): result card for s00r_required's agent_comment_note; 2.2.1: links / Jira images
    # leave the date scan, need_info back to the reporter (live 26/11);
    # #2474 2.2.0: system_sent note counts the messages; 2.1.0: INC-08.1 standard (ticket read, one W1-02 card)
    # 2.5.0 (#2681 rebase on #2762): INC-26.01 rules merged with #2762 (noti_not_received, new SR-13.1 wording)
    # 2.5.0 (#2681 gộp #2762): luật INC-26.01 gộp với luật mới của #2762
    assert _wf()["version"] == "2.5.3"  # 2.5.3 (#2681: INC-26.01 branch only); 2.5.2 (#2762, 09/12: not_sent follows the masterdata Assignee); 2.5.1 (#2762): the tester's not_sent sentence + Assignee / Monitor


def test_the_window_comes_from_the_list_messages_1_1_0_contract_and_the_old_skill_stays():
    steps = _steps()
    assert steps["s02_list_messages"]["skill_ref"] == {"skill_id": "mcp_ptt_notify_list_messages", "version": "1.1.0"}
    assert set(steps["s02_list_messages"]["params"]) == {"phone", "date_from", "date_to"}
    library = json.loads((PACKS / "library-ptt-notify.json").read_text("utf-8"))
    versions = {(s["skill_id"], s["version"]) for s in library.get("skills") or library.get("definitions", [])}
    assert {("mcp_ptt_notify_list_messages", "1.0.0"), ("mcp_ptt_notify_list_messages", "1.1.0")} <= versions
    for other in ("wf_ams_inc_10_1",):  # the other W2 user of the tool is untouched
        body = json.dumps(next(w for w in _pack()["workflows"] if w["id"] == other)["definition"])
        assert '"mcp_ptt_notify_list_messages"' in body and '"version": "1.0.0"' in body


def test_list_messages_1_1_0_keeps_the_1_0_0_contract_so_the_seed_accepts_it():
    """R-20: the seed refuses a new version whose I/O contract differs (major) — the EKS run
    of 2026-11-18 refused library-ptt-notify 1.1.0 when it renamed date_from/date_to.
    R-20: seed từ chối bản mới đổi hợp đồng I/O; 1.1.0 phải giữ hợp đồng của 1.0.0."""
    from services.runtime.skills.versioning import infer_bump

    library = json.loads((PACKS / "library-ptt-notify.json").read_text("utf-8"))
    by_version = {s["version"]: s["spec"] for s in library["skills"]
                  if s["skill_id"] == "mcp_ptt_notify_list_messages"}
    assert infer_bump(by_version["1.0.0"], by_version["1.1.0"]) != "major"


def test_the_inputs_phone_date_and_time_optional_time_hhmm_and_no_pl():
    """Phone and date are optional at run time: W1-01 hands over what it extracted (possibly nothing) and the UC
    reads the ticket itself; a required input the hub cannot fill would kill the W1-01 run silently (Pha 1,
    run_f5b436f41db0451a). Không bắt buộc nhập SĐT/ngày: UC tự đọc ticket."""
    inputs = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert inputs["customer_phone"]["required"] is False
    assert inputs["message_date"]["required"] is False and inputs["message_date"]["type"] == "date"
    time = inputs["message_time"]
    assert time["required"] is False and re.match(time["pattern"], "09:33") and not re.match(time["pattern"], "9h33")
    assert "pl" not in inputs  # the PL now comes from the conclusions table (R-8)


def test_scope_pl_and_assignee_are_data_not_code_in_the_steps():
    """R-1 / R-8: no project, PL or person in an expression — the table rows decide."""
    logic = []  # what DECIDES: expressions, guards, rule conditions (titles / reasons are wording)
    for step in _steps().values():
        logic += [d["expr"] for d in (step.get("params") or {}).get("derivations", [])]
        logic += [step.get("guard") or ""]
        logic += [json.dumps(r["conditions"]) for r in (step.get("params") or {}).get("rules", [])]
    body = " ".join(logic)
    assert "SR-13.1" in body  # the one literal: the use case's own id (the table key)
    for literal in ("TADS", "VADS", "FADS", "PL2.3", "VietHQ3"):
        assert literal not in body, literal
    rows = [r for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions" for r in t["rows"]
            if r["use_case"] == "SR-13.1"]
    assert {(r["project"], r["conclusion"], r["pl"], r["assignee"]) for r in rows} == {
        ("TADS", "not_sent", "PL2.3", "VietHQ3"), ("VADS", "not_sent", "PL2.3", "VietHQ3"),
        ("TADS", "system_sent", "PL2.2", ""), ("VADS", "system_sent", "", ""),
        ("TADS", "need_info", "", ""), ("VADS", "need_info", "", ""),
        # #2762 (2026-12-08): the ticket says the customer got no notification (noti) ⇒ like not_sent
        ("TADS", "noti_not_received", "PL2.3", "VietHQ3"), ("VADS", "noti_not_received", "PL2.3", "VietHQ3")}
    # #2627 (owner 2026-12-01) + #2762 (tester TADS-68345): both TADS conclusions that carry a PL carry the epic
    # TADS-2424; VADS keeps no epic (the epic is a TADS ticket), need_info has no PL
    # Hai kết luận có PL của TADS mang epic TADS-2424; VADS và need_info không epic
    assert {(r["project"], r["conclusion"]): r["epic"] for r in rows if r["epic"]} == {
        ("TADS", "system_sent"): "TADS-2424", ("TADS", "not_sent"): "TADS-2424",
        ("TADS", "noti_not_received"): "TADS-2424"}
    # need_info has no PL: W1-02 keeps the ticket's status (#2393 uc_unassigned); the reply asks the requester
    for r in rows:
        assert bool(r["requester_reply_result"]) == (r["conclusion"] == "need_info"), r
    assert _steps()["s04_conclusion"]["inputs"]["reference"] == "${table.ams_w2_conclusions}"


def test_the_ticket_is_read_with_the_requesters_account_and_the_phone_rule_is_w1s_row():
    steps = _steps()
    assert steps["s00a_jira_get_issue"]["skill_ref"]["skill_id"] == "mcp_jira_requester_read_jira_get_issue"
    req = steps["s00r_required"]
    assert req["skill_ref"]["skill_id"] == "ams_ticket_required_check"
    assert req["inputs"]["rows"][0]["required"] == "${table.ams_required_fields}"
    assert req["inputs"]["rows"][0]["use_case"] == "SR-13.1"
    fragment = json.loads((PACKS / f"authoring/fragments/{WF}.json").read_text("utf-8"))
    assert "ams_required_fields" in fragment["external_tables"]  # a W1 table, declared like SR-23.x


_PHONE_STEPS = {"s00r_required", "s00c_ticket_fields", "s02_list_messages"}


def test_the_phone_stays_in_the_read_steps_and_the_ptt_call_never_a_text_image_or_hand_off():
    """The ticket read (s00a / s00r) already holds the ticket text, as in W1-01; what must never carry the phone is
    what is shown or handed over: the texts (s05), the image (s05h), the hand-off (s06).
    SĐT chỉ ở bước đọc/trích và lời gọi PTT; không vào chữ, ảnh, phiếu."""
    for sid, step in _steps().items():
        body = json.dumps({k: v for k, v in step.items() if k != "title"}, ensure_ascii=False)
        touches = "customer_phone" in body or "rows_derived.0.phone" in body or "col['phone" in body
        assert touches == (sid in _PHONE_STEPS), sid


def test_one_w1_02_card_for_every_conclusion_with_the_reply_the_image_and_the_monitor():
    """INC-08.1 standard: one card (single_card), keyed per ticket and versioned by the ticket's ``updated``.
    need_info reaches a person too (review R-2): the card asks the requester; the image only after PTT was read."""
    step = _steps()["s06_handoff"]
    assert step["skill_ref"] == {"skill_id": "workflow_handoff", "version": "1.3.0"}
    read = ("s04_conclusion.rows_mapped.0.check_id == 'system_sent' or "
            "s04_conclusion.rows_mapped.0.check_id == 'not_sent'")
    # #2681: the two INC-26.01 conclusions hand the same card; #2762: noti / Hai kết luận INC-26.01 dùng cùng phiếu
    notify = (" or s04_conclusion.rows_mapped.0.check_id == 'notify_sent'"
              " or s04_conclusion.rows_mapped.0.check_id == 'notify_not_sent'")
    assert step["guard"] == (read + " or s04_conclusion.rows_mapped.0.check_id == 'need_info'"
                             " or s04_conclusion.rows_mapped.0.check_id == 'noti_not_received'" + notify)
    assert _steps()["s05h_evidence"]["guard"] == read + notify
    p = step["params"]
    assert p["target_workflow"] == "wf_ams_w1_02" and p["allowed_targets"] == ["wf_ams_w1_02"]
    assert p["single_card"] is True and p["item_key"] == "${issue_key}:conclusion"
    assert p["item_version"] == "${s00a_jira_get_issue.updated?}"
    # #2762: epic + assignee_from_monitor too, so a card pending from 2.3.0 is cut again / thẻ chờ từ 2.3.0 được cắt lại
    assert set(p["business_keys"]) == {"assignee", "pl", "monitor", "reply_cause", "reply_result", "confirmed", "epic",
                                       "assignee_from_monitor"}
    hi = p["handoff_inputs"]
    assert hi["confirmed"] == "${s05_text.rows_derived.0.handoff_confirmed?}"  # 2.2.1: need_info ⇒ false
    assert hi["evidence_ref"] == "${s05h_evidence.report.ref?}"
    assert hi["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    assert hi["reply_result"] == "${s05_text.rows_derived.0.reply_result}"
    assert hi["reply_cause"] == "${s05_text.rows_derived.0.reply_cause}"
    assert hi["pl"] == "${s05_text.rows_derived.0.handoff_pl?}"
    assert hi["assignee"] == "${s05_text.rows_derived.0.handoff_assignee?}"
    assert hi["assignee_from_monitor"] == "${s05_text.rows_derived.0.handoff_assignee_from_monitor?}"  # #2762
    # #2627 2.3.0: epic + «3. Testing» flag from the conclusion row / epic + cờ chuyển Testing theo dòng kết luận
    assert hi["epic"] == "${s05_text.rows_derived.0.handoff_epic?}"
    assert hi["reply_to_testing"] == "${s05_text.rows_derived.0.handoff_to_testing?}"
    assert _steps()["s05h_evidence"]["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.0.0"}


def test_the_uc_never_writes_jira_and_has_no_ask_branch():
    """Missing data: W1 asks the requester; the UC's own ``need_info`` goes to ONE W1-02 card — no comment of its own.
    UC không ghi Jira; thiếu dữ liệu ⇒ need_info, một thẻ W1-02 nhờ Requester bổ sung."""
    body = json.dumps(_wf()["definition"], ensure_ascii=False)
    for gone in ("s01_jira_add_comment", "s06a_handoff_requester", "s06b_handoff_project", "missing_info",
                 "wf_ams_w1_04", "jira_add_comment", "jira-write"):
        assert gone not in body, gone
    for step in _steps().values():
        skill = (step.get("skill_ref") or {}).get("skill_id", "")
        assert "jira" not in skill or skill == "mcp_jira_requester_read_jira_get_issue", skill


def _w1_workflow(wf_id: str) -> dict:
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def test_every_hand_off_key_is_a_declared_input_of_w1_02():
    """Boundary (both sides): the keys the hand-off passes vs the inputs WF-W1-02 declares (an undeclared key is
    refused by the hub). Biên hai phía: khoá bàn giao ↔ đầu vào khai báo của W1-02."""
    declared = {i["name"] for i in _w1_workflow("wf_ams_w1_02")["definition"]["inputs"]}
    passed = set(_steps()["s06_handoff"]["params"]["handoff_inputs"])
    assert passed <= declared, passed - declared


def _derivation(step_id: str, name: str) -> str:
    step = _steps()[step_id]
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == name)


def _pattern(name: str) -> re.Pattern:
    return re.compile(ast.literal_eval(_derivation("s00c_ticket_fields", name)))


#: (ticket text, (day, month, year) the date pattern reads — None: no date)
DATE_FIXTURES = [
    ("khách nhận tin ngày 22/11", ("22", "11", "")),
    ("khoảng 19/10/2026 lúc 9h15", ("19", "10", "2026")),
    ("hôm 1.2.26 có tin lạ", ("1", "2", "26")),
    ("ngày 05 - 09 khách báo", ("05", "09", "")),
    ("mã đơn 123/10 không phải ngày", None),
    ("ngày 32/10 sai", None),
    ("tháng 13: 12/13", None),
    # review pass 2: '-' / '.' without a year, not after «ngày» / «hôm» is a range or a decimal, not a date
    ("khách nhận 2-3 tin", None),
    ("bị 1-2 lần mỗi ngày", None),
    ("số tiền 3.5 triệu", None),
    ("Ngày 19-10 khách báo", ("19", "10", "")),
    ("2-3 tin hôm 19/10", ("19", "10", "")),
    # REVIEW f298f435: the ticket key is folded (s00r) — «ngay» / «hom» read like «ngày» / «hôm»
    ("khach nhan tin ngay 5.10", ("5", "10", "")),
    ("hom 15-10 co tin la", ("15", "10", "")),
]


def test_the_date_pattern_fits_the_engine_regex_cap():
    """regex_extract returns "" for a pattern over 200 chars (expr_text._MAX_REGEX_PATTERN) — silent, so pin it."""
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN
    assert len(_pattern("date_pattern").pattern) <= _MAX_REGEX_PATTERN


@pytest.mark.parametrize(("text", "want"), DATE_FIXTURES)
def test_the_date_pattern_reads_dd_mm_optional_year_and_rejects_non_dates(text, want):
    m = _pattern("date_pattern").search(text)
    assert (m.groups(default="") if m else None) == want


#: (ticket text, (hour, minute) the time pattern reads first — None: no time)
TIME_FIXTURES = [
    ("lúc 9h15 khách nhận tin", ("9", "15")),
    ("khoảng 09:33", ("09", "33")),
    ("tầm 14g05 chiều", ("14", "05")),
    ("đơn 12:345 không phải giờ", None),
    ("24:10 không phải giờ", None),
]


@pytest.mark.parametrize(("text", "want"), TIME_FIXTURES)
def test_the_time_pattern_reads_h_or_colon_and_never_starts_inside_a_clock(text, want):
    m = _pattern("time_pattern").search(text)
    assert (m.groups() if m else None) == want


#: REVIEW f298f435: a bare hour (no minutes) ⇒ the time is not precise ⇒ s00c leaves the time empty (whole day)
BARE_HOUR_FIXTURES = [
    ("luc 9h va 15h20", "9h"),
    ("khoang 9 gio sang", "9 gio"),
    ("tầm 10 giờ", "10 giờ"),
    ("lúc 15h20", None),
    ("15 gio 20", None),
    ("2 goi tin", None),
]


@pytest.mark.parametrize(("text", "want"), BARE_HOUR_FIXTURES)
def test_a_bare_hour_is_found_and_a_full_time_is_not(text, want):
    m = _pattern("bare_hour_pattern").search(text)
    assert (m.group(0) if m else None) == want


def _s00c(key: str, **typed: str) -> dict:
    """``s00c_ticket_fields`` on one synthetic, already folded ticket key — the pack's derivations, real op."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    rules = [r for t in w1["tables"] if t["name"] == "ams_required_fields" for r in t["rows"]
             if r["use_case"] == "SR-13.1"]
    row = {"conclusions": [{"use_case": "SR-13.1", "project": "TADS"}], "project": typed.get("project", "TADS"), "key": key,
           "req_rules": rules, "phone_typed": typed.get("phone", ""), "date_typed": typed.get("date", ""),
           "time_typed": typed.get("time", ""), "created": "2026-11-20T08:30:00.000+0700",
           "ticket_raw": typed.get("raw", ""), "channel_typed": typed.get("channel", "")}
    out = asyncio.run(derive_column.execute(_steps()["s00c_ticket_fields"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


#: synthetic, masked-range numbers written the ways a ticket writes them (never a real customer)
_P1, _P2 = "0900 000 131", "0900 000 132"
_P1_DIGITS = _P1.replace(" ", "")


@pytest.mark.parametrize("written", [_P1, "+84 900 000 131", "84.900.000.131", "+84900000131"])
def test_a_phone_read_from_the_ticket_is_one_local_number_whatever_its_form(written):
    r = _s00c(f"khach sdt {written} nhan tin ngay 19/11")
    assert (r["phone"], r["phone_conflict"], r["state"]) == (_P1_DIGITS, 0, "ready")


def test_two_different_phones_in_the_ticket_ask_the_requester_never_take_the_first():
    r = _s00c(f"sdt {_P1}, co luc ghi {_P2}, nhan tin ngay 19/11")
    assert (r["phone"], r["phone_conflict"], r["state"]) == ("", 1, "need_info")
    assert "nhiều SĐT khác nhau" in r["need_text"] and _P1_DIGITS not in r["need_text"]
    same = _s00c(f"sdt {_P1} (+84 900 000 131) nhan tin ngay 19/11")
    assert (same["phone"], same["state"]) == (_P1_DIGITS, "ready")
    typed = _s00c(f"sdt {_P1}, co luc ghi {_P2}, ngay 19/11", phone=_P2)
    assert (typed["phone_conflict"], typed["state"]) == (0, "ready")


@pytest.mark.parametrize("text", ["ngay 5/11 roi ngay 15/11", "ngay 5.11 roi ngay 15.11", "15/11 va 5/11"])
def test_a_day_inside_another_day_is_still_a_second_date(text):
    r = _s00c(f"sdt {_P1} {text} nhan tin otp")
    assert (r["date_ambiguous"], r["state"]) == (1, "need_info"), r["dm_other"]


def test_two_times_or_a_bare_hour_search_the_whole_day():
    assert _s00c(f"sdt {_P1} ngay 19/11 luc 9h15")["time_text"] == "9:15"
    assert _s00c(f"sdt {_P1} ngay 19/11 luc 9h15, 09:15 lai nhan")["time_text"] == "9:15"
    for text in ("luc 9h va 15h20", "luc 9h15 va 15h20", "khoang 9 gio"):
        r = _s00c(f"sdt {_P1} ngay 19/11 {text}")
        assert (r["time_text"], r["time_ok"], r["state"]) == ("", 0, "ready"), text


def test_an_impossible_date_says_so():
    r = _s00c(f"sdt {_P1} nhan tin ngay 31/11")
    assert (r["date_ok"], r["date_invalid"], r["state"]) == (0, 1, "need_info")
    assert r["need_text"] == "Ngày nhận tin không hợp lệ (31/11)"
    assert _s00c(f"sdt {_P1} nhan tin otp")["need_text"] == "Ticket chưa có ngày nhận tin"

#: live 26/11 (TADS-67627): a chatbot upload image in the description — the path holds «2026-11-07/6aee…»
_UPLOAD = "!https://s3.mock.example/ls2-user-upload/9f1c/2026-11-07/6aee81b6c0de/anh.jpg!"


@pytest.mark.parametrize("image", [_UPLOAD, _UPLOAD.strip("!"), "!image-20261107-6aee.png|thumbnail!",
                                   f"(xem {_UPLOAD.strip('!')})"])
def test_an_image_or_link_in_the_ticket_is_not_read_as_a_date(image):
    """2.2.1: URLs and Jira image markup leave the scanned text before the date / time / phone scan."""
    r = _s00c(f"sdt {_P1} khach nhan otp luc 17h10 ngay 06/11 {image}")
    assert (r["dm_other"], r["date_ambiguous"], r["state"]) == ("", 0, "ready"), r["dm_other"]
    assert (r["date_iso"], r["time_text"]) == ("2026-11-06", "17:10")


@pytest.mark.parametrize(("text", "want"), [("ngay 7/6aee", None), ("ngay 6/11a", None), ("ngay 6/11.", ("6", "11", ""))])
def test_a_day_month_followed_by_a_letter_is_not_a_date(text, want):
    m = _pattern("date_pattern").search(text)
    assert (m.groups(default="") if m else None) == want
    r = _s00c(f"sdt {_P1} ngay 06/11 roi 07/6aee nhan otp")
    assert (r["dm_other"], r["state"]) == ("", "ready")


def test_a_phone_inside_a_link_is_not_the_customers():
    r = _s00c(f"sdt {_P1} nhan tin ngay 19/11 !https://mock.example/u/0900000132/a.jpg!")
    assert (r["phone"], r["phone_conflict"], r["state"]) == (_P1_DIGITS, 0, "ready")
    only_link = _s00c("nhan tin ngay 19/11 https://mock.example/u/0900000132/a.jpg")
    assert (only_link["phone"], only_link["state"]) == ("", "need_info")


def test_the_time_pattern_does_not_start_after_a_colon():
    """``(?<![\\d:])``: the minutes:seconds of «10:20:30» are not read as a second time."""
    assert [m.groups() for m in _pattern("time_pattern").finditer("lúc 10:20:30")] == [("10", "20")]


def test_the_tool_messages_are_required_so_a_missing_list_fails_loud_not_zero_messages():
    """G0 inv. 4: ``s02b`` must not read ``messages`` optionally (``?`` would turn a malformed answer into 0 messages
    = ``not_sent``). s02b only runs after s02 (guard), so the optional marker is never needed.
    G0 bất biến 4: không đọc `messages` tuỳ chọn, tránh đếm thành 0 tin ⇒ not_sent."""
    rows = _steps()["s02b_count"]["inputs"]["rows"][0]
    assert rows["messages"] == "${s02_list_messages.messages}"


def test_a_step_that_could_not_run_says_why_and_a_ptt_error_is_never_not_sent():
    """R-6: no ``degrade`` / soft path around the tool call — a PTT error fails the step (golden ptt_error_fails_loud);
    a stop before the call names what is missing (need_info) or the scope."""
    ptt = _steps()["s02_list_messages"]
    assert "continue_on_error" not in ptt and "on_error" not in ptt
    assert ptt["guard"] == "s00c_ticket_fields.rows_derived.0.state == 'ready'"
    skipped = ptt["degrade_when_skipped"]
    assert skipped["reason"]
    assert [c["when"] for c in skipped["cases"]] == ["s00c_ticket_fields.rows_derived.0.state == 'need_info'",
                                                     "s00c_ticket_fields.rows_derived.0.state == 'noti'"]  # #2762
    assert "need_text" in skipped["cases"][0]["reason"]


# ------------------------------------------------------------------------------- the golden (R-1…R-6)
def test_the_golden_covers_the_window_shapes_the_decisions_the_ticket_read_and_the_two_projects():
    rows = (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]
    # #2681: the INC-26.01 cases of the shared workflow are pinned in test_ams_2681_inc261_pack.py
    # #2681: ca INC-26.01 (cùng workflow) được ghim ở test_ams_2681_inc261_pack.py
    cases = {c["id"]: c for c in map(json.loads, rows)
             if not c["id"].startswith("inc26_") and c["id"] not in ("vads_incident_stays_sr131", "incident_misrouted_still_runs_inc26")}
    assert set(cases) == {
        "with_time_window_several_messages", "date_only_whole_day_messages", "no_message_tads_route_project",
        "no_message_vads_window_crosses_midnight", "date_and_time_read_from_ticket",
        "missing_date_need_info_no_jira_write", "missing_phone_and_date_need_info", "out_of_scope_project_stops",
        "ptt_error_fails_loud", "two_dates_in_ticket_need_info", "date_after_created_is_last_year",
        "day_inside_other_day_need_info", "bare_hour_and_time_whole_day", "impossible_date_need_info",
        "chatbot_upload_image_date_in_link", "own_comment_excluded_note_reaches_card",
        "vads_system_sent_keeps_status", "message_outside_window_excluded",
        # #2762 (2026-12-08): noti only ⇒ no PTT, PL2.3 like not_sent; noti + OTP ⇒ the PTT check as before
        "noti_only_tads_goes_to_project_without_ptt", "noti_only_vads_same_conclusion_no_epic",
        "noti_and_otp_mentioned_keeps_the_ptt_check",
        "system_sent_ticket_already_assigned_keeps_assignee"}
    got = {cid: c["expect"]["decisions"] for cid, c in cases.items()}
    win = "outputs.s00d_window.rows_derived.0."
    s00c = "outputs.s00c_ticket_fields.rows_derived.0."
    assert got["day_inside_other_day_need_info"][s00c + "state"] == "need_info"
    assert (got["bare_hour_and_time_whole_day"][win + "window_from"],
            got["bare_hour_and_time_whole_day"][win + "window_to"]) == ("2026-10-19T00:00:00", "2026-10-19T23:59:59")
    # 2.2.1 (live TADS-67627): the date inside an upload link («…/2026-11-07/6aee…») is not a second date
    up = got["chatbot_upload_image_date_in_link"]
    assert (up[s00c + "dm_other"], up[s00c + "state"], up["calls.ptt-notify.list_messages"]) == ("", "ready", 1)
    assert (up[win + "window_from"], up[win + "window_to"]) == ("2026-11-06T15:10:00", "2026-11-06T19:10:00")
    assert got["impossible_date_need_info"][s00c + "need_text"] == "Ngày nhận tin không hợp lệ (31/9)"
    assert (got["with_time_window_several_messages"][win + "window_from"],
            got["with_time_window_several_messages"][win + "window_to"]) == ("2026-10-19T07:33:00", "2026-10-19T11:33:00")
    assert (got["date_only_whole_day_messages"][win + "window_from"],
            got["date_only_whole_day_messages"][win + "window_to"]) == ("2026-10-19T00:00:00", "2026-10-19T23:59:59")
    assert got["no_message_vads_window_crosses_midnight"][win + "window_to"] == "2026-10-20T01:10:00"
    assert (got["date_and_time_read_from_ticket"][win + "window_from"],
            got["date_and_time_read_from_ticket"][win + "window_to"]) == ("2026-10-19T07:15:00", "2026-10-19T11:15:00")
    hand = "outputs.s06_handoff."
    for cid in ("no_message_tads_route_project", "no_message_vads_window_crosses_midnight"):
        # 2.5.2: not_sent goes to the masterdata person (VietHQ3), never to the ticket's Assignee / the Monitor
        assert (got[cid][hand + "inputs.pl"], got[cid][hand + "inputs.assignee"],
                got[cid][hand + "inputs.assignee_from_monitor"]) == ("PL2.3", "VietHQ3", None)
    for cid in ("with_time_window_several_messages", "date_only_whole_day_messages", "no_message_tads_route_project",
                "no_message_vads_window_crosses_midnight", "date_and_time_read_from_ticket"):
        assert got[cid][hand + "target_workflow"] == "wf_ams_w1_02" and got[cid]["writes"] == 0
    # need_info (review R-2): no PTT call, no image, but ONE W1-02 card asking the requester (no PL ⇒ status kept)
    for cid in ("missing_date_need_info_no_jira_write", "missing_phone_and_date_need_info", "two_dates_in_ticket_need_info"):
        assert got[cid]["writes"] == 0 and got[cid]["calls.ptt-notify.list_messages"] == 0
        assert got[cid]["steps.s05h_evidence.status"] == "skipped" and got[cid][hand + "inputs.pl"] is None
        assert got[cid][hand + "target_workflow"] == "wf_ams_w1_02" and got[cid][hand + "inputs.reply_result"]
        # 2.2.1 (live TADS-67664): back to the Requester, never «1. Confirm»
        assert (got[cid][hand + "inputs.assignee"], got[cid][hand + "inputs.confirmed"]) == ("nv.mau13", False)
    # review P2: two different dates in the text, none typed ⇒ ask which one, never take the first
    assert "Chưa rõ ngày khách nhận tin (ticket nêu nhiều ngày: 15/10, 19/10)" in got["two_dates_in_ticket_need_info"][hand + "inputs.ticket_note"]
    # review P3: a day/month after the ticket's creation without a year ⇒ the year before
    assert got["date_after_created_is_last_year"]["outputs.s00c_ticket_fields.rows_derived.0.date_iso"] == "2025-12-25"
    assert got["ptt_error_fails_loud"]["run.status"] == "failed"
    assert got["out_of_scope_project_stops"]["calls.ptt-notify.list_messages"] == 0
    # #2627 2.3.0: TADS system_sent ⇒ PL2.2 + epic + «3. Testing»; VADS keeps the status
    for cid in ("with_time_window_several_messages", "date_only_whole_day_messages", "date_and_time_read_from_ticket"):
        assert (got[cid][hand + "inputs.pl"], got[cid][hand + "inputs.epic"],
                got[cid][hand + "inputs.reply_to_testing"]) == ("PL2.2", "TADS-2424", True)
    vads = got["vads_system_sent_keeps_status"]
    assert (vads[hand + "inputs.pl"], vads[hand + "inputs.epic"], vads[hand + "inputs.reply_to_testing"]) == (
        None, None, None)

@pytest.mark.parametrize("name", [WF, f"{WF}_broken"])
def test_no_phone_number_in_the_golden_texts(name):
    """R-7: the comment texts the run builds carry no phone number (the trigger input is the only place)."""
    rows = (GOLDEN / f"{name}.jsonl").read_text("utf-8").splitlines()[1:]
    for row in rows:
        case = json.loads(row)
        assert "090****131" not in json.dumps(case["expect"], ensure_ascii=False)


def _s05_need_info(reporter: str) -> dict:
    """``s05_text`` of a need_info run (the pack's derivations, real op) + the s06 hand-off it resolves."""
    import asyncio

    import pandas as pd

    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    from services.tests._ams_need_info_w102 import resolve_handoff

    steps = _steps()
    board = {"s00a_jira_get_issue": {"reporter_name": reporter, "monitor_name": "", "updated": "x"},
             "s04_conclusion": {"rows_mapped": [{"check_id": "need_info", "pl": "", "assignee": "",
                                                 "requester_reply_result": "r", "requester_reply_cause": "c"}]},
             "s02b_count": {"rows_derived": [{}]},
             "s00c_ticket_fields": {"rows_derived": [{"need_text": "Ticket chưa có ngày nhận tin"}]}}
    row = _resolve_value(steps["s05_text"]["inputs"]["rows"][0], board)
    out = asyncio.run(derive_column.execute(steps["s05_text"]["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    board.update({"s05_text": {"rows_derived": [out.iloc[0].to_dict()]}, "issue_key": "TADS-9208",
                  "project_key": "TADS", "issue_type": "Support Request", "run_id": "run_x"})
    return resolve_handoff(steps["s06_handoff"]["params"]["handoff_inputs"], board)


def test_need_info_goes_back_to_the_requester_without_status_change_or_pl():
    """Live 26/11 TADS-67664: a need_info card approved with a PL + Monitor picked on it moved the ticket
    to «1. Confirm» (no ``confirmed`` handed ⇒ true). 2.2.1 hands Assignee = reporter + confirmed=false.
    Red when reverted: assignee None / confirmed None ⇒ W1-02 confirms after the card edit."""
    from services.tests._ams_need_info_w102 import assert_back_to_the_requester

    assert "confirmed" in _steps()["s06_handoff"]["params"]["business_keys"]
    assert_back_to_the_requester(_s05_need_info("nv.mau13"), "nv.mau13")
    # no readable reporter ⇒ nobody named, still not confirmed (W1-02 uc_unassigned keeps the status)
    blank = _s05_need_info("")
    assert (blank["assignee"], blank["confirmed"], blank["pl"]) == (None, False, None)


def _gate13(desc: str) -> dict:
    """The real shared ``s00r_required`` (W1 rows of SR-13.1) on one ticket: its folded key + raw text."""
    from services.tests._ams_required_check import required_check

    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    rows = [r for t in w1["tables"] if t["name"] == "ams_required_fields" for r in t["rows"]]
    gate, = required_check([{"use_case": "SR-13.1", "required": rows, "summary": "", "description": desc,
                             "comments": [], "attachments": [], "provided": {}, "agent_comment_times": []}])
    return gate


def test_a_jira_image_with_attributes_is_not_read_as_a_date():
    """Review P2-3: s00r turns «|» into a space, so «!anh_07.11.2026.jpg|thumbnail!» reached the key as two tokens and
    its date «7/11» made a second date (need_info). The image tokens now come from the raw text. Red when reverted."""
    gate = _gate13(f"sdt {_P1} khach nhan otp luc 17h10 ngay 06/11 !anh_07.11.2026.jpg|thumbnail!")
    r = _s00c(gate["key"], raw=gate["ticket_raw"])
    assert (r["dm_other"], r["date_ambiguous"], r["state"]) == ("", 0, "ready"), r["dm_other"]
    assert r["date_iso"] == "2026-11-06"


def test_a_phone_is_never_joined_across_two_lines():
    """Review P2-2: the scan joined every line with a space, so «0900» at a line end + «000 131» on the next became a
    phone nobody wrote. Lines stay lines. Red when reverted: phone 0900000131, state ready."""
    gate = _gate13("ma don 0900\n000 131 khach nhan otp ngay 06/11")
    r = _s00c(gate["key"], raw=gate["ticket_raw"])
    assert (r["phone"], r["state"]) == ("", "need_info")


def _note_cards(wf: dict) -> list[dict]:
    return [c for c in wf["definition"].get("result_steps") or []
            if c["step"] == "s00r_required" and "agent_comment_note" in c["columns"]]


def test_the_agent_comment_note_reaches_a_result_card_and_the_golden_asserts_it():
    """#2562 (2.2.2): the note of ``s00r_required`` (comments AgentOS wrote and the gate dropped, ledger rows with no
    readable time) is shown on a result card, labelled, and the golden case where an AgentOS comment was excluded pins
    the exact note the card shows. Red when the card is removed: the first assert fails (and so does
    test_ams_2403_agent_comments::test_warnings_are_declared_on_result_cards[wf_ams_sr_13_1])."""
    card, = _note_cards(_wf())
    assert card["labels"]["agent_comment_note"] == "Ghi chú lịch sử bình luận"
    case = next(c for c in map(json.loads, (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:])
                if c["id"] == "own_comment_excluded_note_reaches_card")
    dec = case["expect"]["decisions"]
    assert dec["outputs.s00r_required.rows_derived.0._excluded_comments"] == 1
    assert dec["outputs.s00r_required.rows_derived.0.agent_comment_note"].startswith("Đã bỏ 1 bình luận")
    assert case["mock"]["records"]["agentos-tool-invocations"], "the ledger row that makes the exclusion"
    gone = json.loads(json.dumps(_wf()))
    gone["definition"]["result_steps"] = [c for c in gone["definition"]["result_steps"] if c["step"] != "s00r_required"]
    assert _note_cards(gone) == []


# ------------------------------------------------------------------- #2627 (2.3.0): window filter + Testing hand-off
def _derive_step(sid: str, rows: list[dict]) -> list[dict]:
    """``column_derive`` of step ``sid`` over ``rows`` — the pack's derivations, real op.
    Chạy column_derive thật của bước ``sid``."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps()[sid]["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


def _msg(at: str, from_sys: str = "PTT") -> dict:
    return {"at": at, "channel": "sms", "from_sys": from_sys, "status": "delivered"}


def test_s02b_counts_only_messages_inside_the_window_and_says_how_many_were_dropped():
    """TADS-67953 (run_19f6cc29be634d06): PTT (the CI mock) answered a 19/10 message for a 06/11 15:10–19:10 window and
    the workflow told the requester it was «trong khung». Edges are inclusive; ``at`` without a zone is VN time; a
    message whose time is not VN-readable is never dropped (it would turn into a false not_sent) but is counted.
    Red when reverted (count = len(messages)): msg_count 6 ≠ 3."""
    msgs = [_msg("2026-10-19T08:00:00+07:00", "WebVaccine"),   # another day ⇒ dropped
            _msg("2026-11-06T15:10:00+07:00"),                  # left edge ⇒ kept
            _msg("2026-11-06T19:10"),                           # right edge, no seconds, no zone ⇒ kept
            _msg("2026-11-06T19:11:00+07:00"),                  # one minute late ⇒ dropped
            _msg("2026-11-06T09:00:00Z"),                       # other zone ⇒ not compared, kept, counted
            _msg("2026-11-06T15:09:59.500+07:00")]              # just before ⇒ dropped
    r, = _derive_step("s02b_count", [{"messages": msgs, "window_from": "2026-11-06T15:10:00",
                                      "window_to": "2026-11-06T19:10:00"}])
    assert (r["all_count"], r["msg_count"], r["excluded_count"], r["unchecked_count"]) == (6, 3, 3, 1)
    assert "WebVaccine" not in r["sources"] and "2026-10-19" not in r["lines"]
    assert len(r["evidence_rows"]) == 3


def test_s02b_with_every_message_outside_the_window_is_zero_and_keeps_the_empty_image_row():
    r, = _derive_step("s02b_count", [{"messages": [_msg("2026-10-19T08:00:00+07:00", "WebVaccine")],
                                      "window_from": "2026-11-06T15:10:00", "window_to": "2026-11-06T19:10:00"}])
    assert (r["msg_count"], r["excluded_count"], r["sources"], r["lines"]) == (0, 1, "", "")
    assert r["evidence_rows"][0]["Trạng thái"] == "Không có tin trong khung"


def _s05(check_id: str, project: str, **count) -> dict:
    row = next(r for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions" for r in t["rows"]
               if (r["use_case"], r["project"], r["conclusion"]) == ("SR-13.1", project, check_id))
    out, = _derive_step("s05_text", [{
        "check_id": check_id, "pl_row": row["pl"], "assignee_row": row["assignee"], "epic_row": row["epic"],
        "msg_count": count.get("msg_count", 1), "window_label": "2026-11-06 15:10 – 2026-11-06 19:10 (giờ VN)",
        "lines": "2026-11-06 17:00 SMS từ PTT (đã tới máy khách)", "sources": "PTT", "need_text": "",
        "reply_result_row": row["requester_reply_result"], "reply_cause_row": row["requester_reply_cause"],
        "channels": count.get("channels", "SMS"), "failed_count": count.get("failed", 0), "reporter_user": "nv.mau13",
        "ticket_assignee": count.get("ticket_assignee", ""), "monitor_name": count.get("monitor", ""),
        "excluded_count": count.get("excluded", 0), "unchecked_count": count.get("unchecked", 0),
        "window_text": "từ 15:10 đến 19:10 ngày 06/11/2026", "burst_note": count.get("burst", "")}])
    return out


def test_tads_system_sent_hands_pl_2_2_the_epic_and_testing_vads_keeps_the_status():
    """Owner 2026-12-01 (Q1/Q2): TADS with a message ⇒ PL2.2 + epic TADS-2424, W1-04 replies then «3. Testing»;
    Assignee is left to W1-02 (Monitor). VADS system_sent and the other conclusions do not move the ticket."""
    tads = _s05("system_sent", "TADS")
    assert (tads["handoff_pl"], tads["handoff_epic"], tads["handoff_to_testing"], tads["handoff_assignee"]) == (
        "PL2.2", "TADS-2424", True, None)
    vads = _s05("system_sent", "VADS")
    assert (vads["handoff_pl"], vads["handoff_epic"], vads["handoff_to_testing"]) == (None, None, None)
    ns = _s05("not_sent", "TADS", msg_count=0)
    assert (ns["handoff_pl"], ns["handoff_epic"], ns["handoff_to_testing"]) == ("PL2.3", "TADS-2424", None)  # #2762
    vns = _s05("not_sent", "VADS", msg_count=0)
    assert (vns["handoff_pl"], vns["handoff_epic"]) == ("PL2.3", None)


def test_the_ticket_note_names_the_dropped_and_the_unchecked_messages():
    ns = _s05("not_sent", "TADS", msg_count=0, excluded=1)
    assert ns["ticket_note"] == ("Em đã kiểm tra log gửi tin từ 15:10 đến 19:10 ngày 06/11/2026: không thấy tin nào gửi tới số của"
                                 " khách. Ngoài khoảng thời gian này còn 1 tin khác, em không tính. Nhờ [~VietHQ3] hỗ trợ yêu cầu"
                                 " này giúp AMS ạ.")  # #2762 2.5.2: AMS template row 6, the masterdata person
    ss = _s05("system_sent", "TADS", excluded=2, unchecked=1)
    assert ss["ticket_note"].endswith("Chi tiết từng tin ở ảnh đính kèm. Ngoài khoảng thời gian này còn 2 tin khác, em"
                                      " không tính. Có 1 tin không rõ giờ gửi, em vẫn tính vào.")
    assert _s05("system_sent", "TADS")["ticket_note"].endswith("Chi tiết từng tin ở ảnh đính kèm.")


def test_the_dropped_count_reaches_a_result_card_and_the_golden_pins_the_ticket_case():
    card = next(c for c in _wf()["definition"]["result_steps"] if c["step"] == "s02b_count")
    assert {"excluded_count", "unchecked_count", "msg_count"} <= set(card["columns"])
    case = next(c for c in map(json.loads, (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:])
                if c["id"] == "message_outside_window_excluded")
    dec = case["expect"]["decisions"]
    assert dec["outputs.s02b_count.rows_derived.0.excluded_count"] == 1
    assert dec["outputs.s03_detect.decisions"][0]["check_id"] == "not_sent"
    assert case["mock"]["fixtures"] == {}  # the default mock message (19/10), the one TADS-67953 got on CI


def test_the_tads_system_sent_hand_off_makes_w1_02_write_pl_epic_and_go_to_testing():
    """Boundary SR-13.1 s06_handoff → WF-W1-02 (offline, the W1-02 pack's own expressions): the resolved hand-off
    of a TADS system_sent run makes W1-02 write PL2.2 + Epic TADS-2424, leave the Assignee to the W1-02 Monitor rule (the
    TADS · PL2.2 rows of ams_assignee_by_pl name no single person, the UC sends none) and hand W1-04 keep_status = false (⇒ 3. Testing).
    Ranh giới SR-13.1 → W1-02: PL2.2 + epic, Assignee = Monitor, phản hồi xong chuyển 3. Testing."""
    from services.runtime.specs.expr_engine import evaluate
    from services.tests._ams_need_info_w102 import resolve_handoff
    from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars, _steps as w1_steps, _tables

    s05 = _s05("system_sent", "TADS")
    board = {"issue_key": "TADS-9203", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
             "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
             "s00a_jira_get_issue": {"monitor_name": "106178", "updated": "2026-12-01T08:00:00.000+0700"}}
    inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
    assert (inputs["pl"], inputs["epic"], inputs["reply_to_testing"], inputs["assignee"]) == (
        "PL2.2", "TADS-2424", True, None)
    assert inputs["assignee_from_monitor"] is True  # #2762: no table Assignee ⇒ the Monitor (TADS-67998)
    vars_ = _run_vars(ticket_monitor="106178", **{k: v for k, v in inputs.items() if k != "issue_key"})
    s00 = vars_["s00_run_inputs"]["rows_derived"][0]
    assert s00["reply_keep_status"] is False and s00["pl_first"] == "PL2.2"
    pl_rows = [r for r in _tables()["ams_assignee_by_pl"] if (r["project"], r["pl"]) == ("TADS", "PL2.2")]
    assert len(pl_rows) > 1  # no single PL person ⇒ the Monitor
    vars_.update({"s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"], "created": "2026-12-01T08:00:00.000+0700",
                                          "priority": "High", "assignee": None},
                  "s02b_jira_get_edit_fields": {"items": [
                      {"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL2.2"}]},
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
    # #2762 (TADS-67998): no single PL person and no table Assignee ⇒ assignee_from_monitor ⇒ W1-02 writes the
    # Monitor on the card. Red when reverted: assignee_final == '' and no assignee field (the empty-recipient case).
    # Không người theo PL, bảng trống Assignee ⇒ W1-02 gắn Assignee = Monitor trên phiếu
    assert col["pl_assignee"] == "" and col["assignee"] == "106178"
    assert col["assignee_final"] == "106178" and col["fields"].get("assignee") == {"name": "106178"}
