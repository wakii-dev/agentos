"""#3179 — who may confirm a data export / an access request (spec ams-sr-data-export R-39, AD-59;
owner option A «SOT»: W7 SR-06.1/07.1/08.1 and W6 SR-09.1 keep ONE rule).

TADS-68938 (run_31b312dcf1a74a89): «Anh cf nha» by an AMS account (in W1 ``ams_monitors``) that is NOT
the ticket's Monitor was dropped ⇒ confirm-missing. Now ``ib_facts.ams_accounts`` = the ticket Monitor
only; a system comment is dropped by CONTENT (kind ``system-line`` of ``ams_data_export_words``: every
``ams_data_export_asks`` sentence and the W1-01 ask shapes), never by author.

Offline: W7 through the scripted run of test_ams_2613_w7_flow, W6 through the repo's compiled engine
(test_ams_2757_sr091_pack._derive). Synthetic accounts. Red when reverted: each test.
"""
from __future__ import annotations

import copy
import re

import pytest

from services.tests import test_ams_2613_w7_flow as w7
from services.tests import test_ams_2757_sr091_pack as w6
from services.tests.test_ams_2613_w7_flow import MONITOR, comment, outcome, run

TPM = "NV-MOCK-2601"    # Trưởng phòng in the ICT mock ⇒ title «yes»
STAFF = "NV-MOCK-2603"  # Nhân viên ⇒ title «no»
REPORTER = "NV-MOCK-2603"
W1_ASKS = [  # the shapes W1-01 s03b_ask_reasons.ask_body renders (posted as the Monitor or AMS)
    "Dear anh/chị [~nv.tao], nhờ anh/chị cung cấp thêm confirm của TBP cho yêu cầu này trước khi "
    "thực hiện trên hệ thống ạ.",
    "Dear anh/chị, chưa đủ cơ sở để kiểm tra, nhờ anh/chị bổ sung thêm thông tin như sau: confirm.",
    "Dear anh/chị, AMS đã tiếp nhận ticket TADS-9001. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: "
    "xác nhận của quản lý.",
    "Dear anh/chị Thông tin mã đơn hàng chưa khớp ở Tiêu đề (1) và Description (2), nhờ anh/ chị "
    "kiểm tra lại, ok",
]


def _asks() -> list[str]:
    """Every ams_data_export_asks sentence as W7 renders it ({mention} → a tag, {ask} → a phrase)."""
    return [r["sentence"].replace("{mention}", "[~nv.tao]").replace("{ask}", "cung cấp confirm")
            for r in w7._table("ams_data_export_asks")]


@pytest.fixture
def ams_people(monkeypatch):
    """W1 ``ams_monitors`` holding two synthetic AMS accounts that are NOT the ticket Monitor."""
    real = w7._w1()
    fake = copy.deepcopy(real)
    for t in fake["tables"]:
        if t["name"] == "ams_monitors":
            t["rows"] = [{**t["rows"][0], "username": TPM}, {**t["rows"][0], "username": "ams.mau"}]
    monkeypatch.setattr(w7, "_w1", lambda: fake)
    return fake


def _facts(v: dict) -> dict:
    return {**v["ib_facts"]["rows_derived"][0], **v["ib_opinion"]["rows_derived"][0],
            **v["ib_people"]["rows_derived"][0]}


# ── W7 SR-06.1 / 07.1 / 08.1 ──────────────────────────────────────────────────────────────────────
def test_w7_ams_non_monitor_confirm_is_heard_and_looked_up(ams_people):
    v = run(reporter=REPORTER, comments=[comment(TPM, "Anh cf nha")])
    f = _facts(v)
    assert set(f["ams_accounts"]) == {MONITOR}
    assert [c["account"] for c in f["confirmers"]] == [TPM]
    assert TPM in [p["code"] for p in f["lookup"] if not p.get("monitor")]
    assert outcome(v) == "card"  # TPM's title is «yes»


def test_w7_ams_non_monitor_without_the_title_is_confirm_missing(ams_people):
    v = run(reporter=REPORTER, comments=[comment("ams.mau", "Anh cf nha")])
    assert [c["account"] for c in _facts(v)["confirmers"]] == ["ams.mau"]
    assert outcome(v) == "confirm-missing"


@pytest.mark.parametrize("who", ["monitor", "reporter"])
def test_w7_the_monitor_and_the_reporter_are_never_heard(ams_people, who):
    account = MONITOR if who == "monitor" else REPORTER
    v = run(reporter=REPORTER, comments=[comment(account, "Đồng ý, cf")])
    assert _facts(v)["opinions"] == [] and outcome(v) == "confirm-missing"


@pytest.mark.parametrize("text", _asks() + W1_ASKS)
def test_w7_a_system_sentence_is_no_opinion_even_by_ams(ams_people, text):
    v = run(reporter=REPORTER, comments=[comment(TPM, text)])
    assert _facts(v)["said"] == [] and _facts(v)["opinions"] == []
    assert outcome(v) == "confirm-missing"


def test_system_lines_cover_every_asks_sentence_and_fit_regex_match():
    lines = [r["pattern"] for r in w7._table("ams_data_export_words") if r["kind"] == "system-line"]
    assert lines and all(len(p) <= 200 for p in lines)
    for p in lines:
        re.compile(p)
    assert len(lines) >= len(w7._table("ams_data_export_asks")) + 4


def test_a_person_quoting_no_system_shape_is_still_heard(ams_people):
    v = run(reporter=REPORTER, comments=[comment(TPM, "Nhờ anh xử lý giúp, em đồng ý cho xuất")])
    assert [c["account"] for c in _facts(v)["confirmers"]] == [TPM]


# ── W6 SR-09.1 (block ams_confirm_evidence) ───────────────────────────────────────────────────────
def _w6_facts(comments: list, ams: list[str]) -> dict:
    words = w7._table("ams_data_export_words")
    return w6._derive("ib_facts", {
        "issue_key": "TADS-9001", "has_monitor": 1, "summary": "Cấp quyền (mẫu)", "ticket_error": "",
        "reporter_name": "nv.tao", "monitor_email": "giamsatmau@example.com", "comments": comments,
        "attachments": [], "image_max_bytes_cfg": "300000", "image_max_px_cfg": "1600",
        "monitor": MONITOR, "monitor_name": MONITOR, "ams": [{"username": a} for a in ams],
        "words": words})


def _w6_confirmers(facts: dict) -> list[str]:
    words = w7._table("ams_data_export_words")
    op = w6._derive("ib_opinion", {"comments": facts["said"], "words": words,
                                   "max_chars": facts["max_comment_chars"]})
    return [c["account"] for c in op["confirmers"]]


def test_w6_ams_non_monitor_confirm_reaches_the_title_lookup():
    facts = _w6_facts([comment(TPM, "Anh cf nha")], ams=[TPM])
    assert set(facts["ams_accounts"]) == {MONITOR}
    who = _w6_confirmers(facts)
    assert who == [TPM]
    people = w6._derive("ib_people", {"ready": 1, "reporter_name": "nv.tao",
                                      "monitor_email": "giamsatmau@example.com",
                                      "confirmers": [{"account": TPM, "name": TPM}]})
    assert TPM in [p["code"] for p in people["lookup"]]


@pytest.mark.parametrize(("verdict", "state"), [("yes", "title"), ("no", "confirm-missing")])
def test_w6_the_title_decides_for_an_ams_confirmer(verdict, state):
    rec = w6._derive("s02a_confirm", w6._confirm_row(
        confirmers=[w6._who(TPM)], people=[w6._person("nv.tao", "no"), w6._person(TPM, verdict)]))
    assert rec["state"] == state


@pytest.mark.parametrize("account", [MONITOR, "nv.tao"])
def test_w6_the_monitor_and_the_reporter_are_never_heard(account):
    assert _w6_facts([comment(account, "Đồng ý, cf")], ams=[TPM])["said"] == []


@pytest.mark.parametrize("text", _asks() + W1_ASKS)
def test_w6_a_system_sentence_is_no_opinion_even_by_ams(text):
    assert _w6_facts([comment(TPM, text)], ams=[TPM])["said"] == []


def test_both_blocks_keep_one_rule():
    a = {d["as"]: d["expr"] for d in w6._steps()["ib_facts"]["params"]["derivations"]}
    b = {d["as"]: d["expr"] for d in w7._steps("wf_ams_sr_06_1")["ib_facts"]["params"]["derivations"]}
    for name in ("ams_accounts", "system_lines", "said"):
        assert a[name] == b[name], name
