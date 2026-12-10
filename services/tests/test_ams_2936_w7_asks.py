"""#2939 (b) + #2936 owner decision (FADS-53349): W7 terminal sentence and requester asks.

(b) The employee-title lookups ran as the run's user; the cross-tenant gate refused that user
(error text «… chưa được làm việc ở đơn vị …») and the run ended «Chưa tra được chức danh trên
Inside (lỗi hệ thống: <reporter code>) — chạy lại sau.» — the wrong cause, and the code is just
the reporter. Now ``ib_titles.gate_refused`` → ``ib_decide.gate_blocked`` picks its own sentence;
every other failure keeps the old one, listing only the codes that are not the reporter.

#4 The asks W7 hands to WF-W1-04 (``ib_decide.reply_text``) are ONE short sentence «Nhờ anh/chị
[~reporter] …» read from the pack table ``ams_data_export_asks`` (portal «Bảng tra cứu»), no
longer hard-coded in expressions.

Pure, over the scripted run of test_ams_2613_w7_flow.py. Each case is red when its change is
reverted (old sentence, hard-coded text, or the old single reason).
"""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.specs.run_terminal import _case_reasons
from services.tests.test_ams_2613_w7_flow import (BLOCK, PACKS, PII_SHEET, WFS, _derive, _pack,
                                                  _steps, _table, comment, outcome, run)

STAFF = "NV-MOCK-2603"  # Nhân viên: below Phó phòng ⇒ needs a confirm
GATE = ("Tài khoản chạy quy trình chưa được phép làm việc ở đơn vị này — nhờ lead cấp quyền ở "
        "Nhân sự của phòng rồi chạy lại.")
REFUSAL = ("Anh/chị NV-MOCK-2603 thuộc đơn vị fptshop nên chưa được làm việc ở đơn vị long_chau; "
           "quy trình không dùng mã truy cập hay phiên của người khác.")
SENTENCES = {
    "confirm_tbp": "Nhờ anh/chị {mention} cung cấp thêm confirm của Trưởng bộ phận/owner chức năng "
                   "cho yêu cầu này trước khi thực hiện trên hệ thống.",
    "confirm_bod": "Nhờ anh/chị {mention} cung cấp thêm confirm của BOD cho yêu cầu này trước khi "
                   "thực hiện trên hệ thống.",
    "title_missing": "Nhờ anh/chị {mention} liên hệ đội Inside cập nhật chức danh trước khi thực "
                     "hiện yêu cầu trên hệ thống.",
    "other": "Nhờ anh/chị {mention} {ask} cho yêu cầu này.",
    "period_start_missing": "Nhờ anh/chị {mention} làm rõ thời gian bắt đầu cần xuất dữ liệu "
                            "cho yêu cầu này.",
    "ask_template_missing": "đính kèm template (file Excel/CSV hoặc ảnh danh sách cột cần xuất)",
}


def _decide(v: dict) -> dict:
    return v["ib_decide"]["rows_derived"][0]


def _redo(wf_id: str, v: dict, *, report: list | None = None, people: list | None = None) -> dict:
    """Re-derive ib_titles + ib_decide on the blackboard after replacing the ICT lookup report
    (the scripted run writes none with an error text) or the ranked people."""
    steps, v = _steps(wf_id), copy.deepcopy(v)
    if report is not None:
        v["ib_title_ict"]["report"] = report
    titles = steps["ib_titles"]
    v["ib_titles"] = {"rows_derived": [_derive(titles, _resolve_value(
        titles["inputs"]["rows"][0], v, fail_loud=True))]}
    decide = steps["ib_decide"]
    row = _resolve_value(decide["inputs"]["rows"][0], v, fail_loud=True)
    if people is not None:
        row["people"] = people
    v["ib_decide"] = {"rows_derived": [_derive(decide, row)]}
    return v


def _failed(v: dict, error: str | None) -> list[dict]:
    n = len(v["ib_people"]["rows_derived"][0]["lookup"])
    return [{"index": i, "status": "failed", **({"error": error} if error else {})}
            for i in range(n)]


def _reasons(wf_id: str, v: dict) -> list[str]:
    declared = _steps(wf_id)["s09_needs_review"]["degrade_when_skipped"]
    return [text for text, _, _ in _case_reasons(declared, v)]


# ── (b) the unit gate has its own sentence ──────────────────────────────────
@pytest.mark.parametrize("wf_id", WFS)
def test_a_gate_refusal_says_the_account_may_not_work_in_this_unit(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2699", ict_fail=True)
    assert outcome(v) == "title-read-failed"
    got = _redo(wf_id, v, report=_failed(v, REFUSAL))
    assert v["ib_titles"]["rows_derived"][0]["gate_refused"] == 0
    assert got["ib_titles"]["rows_derived"][0]["gate_refused"] == 1
    assert (outcome(got), _decide(got)["gate_blocked"]) == ("title-read-failed", 1)
    assert _reasons(wf_id, got) == [GATE]  # the old sentence is NOT also given


@pytest.mark.parametrize("wf_id", WFS)
def test_another_failure_keeps_the_old_sentence_without_the_reporter_code(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2699", ict_fail=True)
    got = _redo(wf_id, v, report=_failed(v, "McpCallError: timeout"))
    assert _decide(got)["gate_blocked"] == 0
    assert _reasons(wf_id, got) == ["Chưa tra được chức danh trên Inside — chạy lại sau."]
    assert _reasons(wf_id, v) == ["Chưa tra được chức danh trên Inside — chạy lại sau."]


def test_the_code_of_somebody_else_is_still_listed():
    v = run(reporter="NV-MOCK-2699", ict_fail=True)
    people = [{"code": c, "name": "", "title": "", "source": "", "verdict": "read-failed"}
              for c in ("NV-MOCK-2699", "NV-MOCK-2601")]
    got = _redo("wf_ams_sr_06_1", v, people=people)
    assert _reasons("wf_ams_sr_06_1", got) == [
        "Chưa tra được chức danh trên Inside (lỗi hệ thống: NV-MOCK-2601) — chạy lại sau."]


def test_both_reasons_keep_the_review_code_of_the_old_case():
    for wf_id in WFS:
        cases = _steps(wf_id)["s09_needs_review"]["degrade_when_skipped"]["cases"]
        picked = [c for c in cases if "title-read-failed" in c["when"]]
        assert [c["review"] for c in picked] == ["title_read_failed", "title_read_failed"]


# ── #4 one short sentence, from the table ───────────────────────────────────
def test_the_sentences_live_in_a_table_of_the_pack_not_in_the_expressions():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_asks")
    assert table["version"] == "1.1.0"
    assert [c["name"] for c in table["columns"]] == ["key", "sentence"]
    assert {r["key"]: r["sentence"] for r in table["rows"]} == SENTENCES
    overlay = json.loads((PACKS / "authoring" / "ams-w7-data-export.json").read_text("utf-8"))
    mine = next(t for t in overlay["pack"]["tables"] if t["name"] == "ams_data_export_asks")
    assert mine["rows"] == table["rows"] and mine["description"] == table["description"]
    for wf_id in WFS:
        derivations = _steps(wf_id)["ib_decide"]["params"]["derivations"]
        text = json.dumps([d for d in derivations if d["as"] in (
            "reply_text", "reply_key", "ask_list", "ask_phrase", "reply_sentences")],
            ensure_ascii=False)
        assert "Nhờ anh/chị" not in text and "Dear" not in text, wf_id


@pytest.mark.parametrize("wf_id", WFS)
def test_confirm_from_the_head_of_department_or_owner(wf_id):
    v = run(wf_id, reporter=STAFF)
    assert outcome(v) == "confirm-missing"
    assert _decide(v)["reply_text"] == SENTENCES["confirm_tbp"].replace("{mention}", "[~NV-MOCK-2603]")


@pytest.mark.parametrize("wf_id", WFS)
def test_confirm_from_bod_when_the_template_has_personal_data(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2601", sheets=PII_SHEET,
            comments=[comment("NV-MOCK-2602", "Mình đồng ý")])
    assert outcome(v) == "confirm-missing"
    assert _decide(v)["reply_text"] == SENTENCES["confirm_bod"].replace("{mention}", "[~NV-MOCK-2601]")


@pytest.mark.parametrize("wf_id", WFS)
def test_title_not_found_on_inside(wf_id):
    v = run(wf_id, reporter="NV-MOCK-2699")
    assert outcome(v) == "title-missing"
    assert _decide(v)["reply_text"] == SENTENCES["title_missing"].replace("{mention}", "[~NV-MOCK-2699]")


@pytest.mark.parametrize("wf_id", WFS)
def test_any_other_ask_uses_the_generic_sentence(wf_id):
    v = run(wf_id, reporter=STAFF, sheets={}, images={"no.png": "Anh không đồng ý xuất dữ liệu"})
    assert outcome(v) == "template-missing"
    assert _decide(v)["reply_text"] == (
        "Nhờ anh/chị [~NV-MOCK-2603] đính kèm template (file Excel/CSV hoặc ảnh danh sách cột "
        "cần xuất) cho yêu cầu này.")


def test_several_asks_are_joined_by_commas_and_the_last_by_va():
    step = {"params": {"column_formats": {}, "derivations": [
        d for d in _steps("wf_ams_sr_06_1")["ib_decide"]["params"]["derivations"]
        if d["as"] == "ask_phrase"]}}
    assert _derive(step, {"ask_list": ["a", "b", "c"]})["ask_phrase"] == "a, b và c"
    assert _derive(step, {"ask_list": ["a", "b"]})["ask_phrase"] == "a và b"
    assert _derive(step, {"ask_list": ["a"]})["ask_phrase"] == "a"


def test_a_reporter_without_an_account_drops_the_tag_not_the_sentence():
    v = run(reporter=STAFF)
    row = _resolve_value(_steps("wf_ams_sr_06_1")["ib_decide"]["inputs"]["rows"][0], v,
                         fail_loud=True)
    row["who"] = ""
    got = _derive(_steps("wf_ams_sr_06_1")["ib_decide"], row)["reply_text"]
    assert got == SENTENCES["confirm_tbp"].replace(" {mention}", "")


def test_editing_a_table_row_changes_the_sentence():
    v = run(reporter=STAFF)
    v["table"]["ams_data_export_asks"] = [
        dict(r, sentence="X {mention} Y") if r["key"] == "confirm_tbp" else r
        for r in _table("ams_data_export_asks")]
    assert _decide(_redo("wf_ams_sr_06_1", v))["reply_text"] == "X [~NV-MOCK-2603] Y"


def test_the_block_source_carries_the_same_change():
    text = BLOCK.read_text("utf-8")
    for needle in ("gate_refused", "gate_blocked", "failed_note", "reply_sentences",
                   "ams_data_export_asks"):
        assert needle in text, needle
