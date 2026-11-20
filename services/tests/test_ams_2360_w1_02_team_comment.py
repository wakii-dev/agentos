"""#2360 phần B — W1-02 ``team_comment``: the comment a hand-off passes is posted verbatim.

INC-03.1 / INC-03.2 (W2) build the whole comment for the project team (greeting, *Vấn đề*, *Mã đơn
hàng*, *Dữ liệu đã kiểm tra và bằng chứng*, *Việc cần team dự án làm*, one *Voucher* line when there is
one) and hand it to W1-02 as the optional input ``team_comment``. W1-02 1.30.0:

* ``s04e_comment_text`` (column_derive, after the narrative, before both cards) = ``team_comment``
  when it has a non-blank character, else the old template (model summary + «Đề xuất của nhân viên
  số AgentOS» + ticket_note block, kept as ``inputs.rows.0.old_body`` so the engine joins it as before);
* ``s06b`` / ``s06kb`` post that one column; PL, assignee, due date, Monitor, labels and the
  transition (``s06c`` / ``s07*``) are untouched, so the card still shows the fields it will write.

Offline on the W1 golden engine (``test_s1_w1_02_pic_evidence``'s helpers), no DB. Red when reverted:
every test reads ``s04e_comment_text`` or the ``team_comment`` input, both added by #2360.
"""
from __future__ import annotations

import json

import pytest

from services.tests import test_s1_w1_02_pic_evidence as pic
from services.tests.test_s1_w1_pack import PACK_PATH, TENANT, _pack

STEP = "s04e_comment_text"
CASE = "team_comment_replaces_the_whole_comment"
OVERLAY = PACK_PATH.parent / "authoring" / PACK_PATH.name
TEAM_COMMENT = (
    "Dear anh/chị Nguyễn Văn Mẫu, dưới đây là tóm tắt yêu cầu của ticket dành cho team dự án:\n\n"
    "*Vấn đề:* Đơn hàng thanh toán trực tuyến (TTOL) thành công, hệ thống RSA đã ghi nhận map tiền "
    "vào đơn nhưng chưa đẩy đơn sang shop.\n"
    "*Mã đơn hàng:* ICT-MOCK-0801, ICT-MOCK-0802\n"
    "*Dữ liệu đã kiểm tra và bằng chứng:* Đã ghi nhận thanh toán và được đính kèm bằng chứng trên "
    "ticket\n"
    "*Việc cần team dự án làm:* Kiểm tra nguyên nhân và xử lý tình trạng đơn hàng đã map tiền nhưng "
    "không đẩy được sang shop.")
VOUCHER_LINE = "\n*Voucher:* VC-MOCK-0001: đã sử dụng"
#: the lines the old comment carried (W1-02 1.29.1); none may reach a team comment
OLD_BLOCKS = ("Đề xuất của nhân viên số AgentOS", "Tóm tắt kết quả kiểm tra", "Người phụ trách:",
              "Trường chưa ghi lên Jira")
#: the deterministic line of the old comment, literal from ``test_s1_w1_02_pic_evidence``
OLD_PROPOSAL = (
    "Đề xuất của nhân viên số AgentOS — PL: ICT2.1 · Chuỗi: fptshop · Hạn xử lý: 2026-11-05 · "
    "Người phụ trách: DoanNT19 (Dev phụ trách WebFPTShop, CMS, OmniSupport – FADS) · "
    "Epic: AMS gắn. · Trường chưa ghi lên Jira: chưa có ánh xạ Project+PL → Chuỗi cho "
    "FADS/ICT2.1 (chờ AMS) — không ghi Chuỗi · không có username Monitor hợp lệ — không ghi "
    "Monitor.")
COMMENT_STEPS = ("s06b_jira_add_comment", "s06kb_jira_add_comment")
CARDS = ("s05_approval", "s05c_conclusion_approval")
GOLDEN_FIELDS = {"duedate": "2026-10-29", "labels": ["Data_Bravo"],
                 "assignee": {"name": "TrungTM7"}, "customfield_10530": [{"id": "31002"}]}


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in _steps()[STEP]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _comment(writes: list[tuple[str, dict]]) -> str:
    return pic._sent(writes, "jira_add_comment")["comment_body"]


# ── the input ────────────────────────────────────────────────────────────────

def test_team_comment_is_a_declared_optional_advanced_handoff_only_text_input():
    from services.runtime.triggers.targets import check_declared_inputs

    wf = _wf()
    for inputs in (wf["definition"]["inputs"],
                   json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]["inputs"]):
        item = next(i for i in inputs if i["name"] == "team_comment")
        assert (item["type"], item["required"], item["advanced"], item["handoff_only"]) == (
            "string", False, True, True)
    assert wf["version"] == "1.30.0"
    check_declared_inputs(wf["definition"], {"issue_key": "TADS-1", "project_key": "TADS",
                                             "issue_type": "Incident", "pl": "PL1.2",
                                             "team_comment": TEAM_COMMENT})


# ── the one place the comment text is chosen ────────────────────────────────

def test_both_comment_steps_post_the_one_derived_text_and_both_cards_wait_for_it():
    steps = _steps()
    for sid in COMMENT_STEPS:
        assert steps[sid]["params"]["comment_body"] == f"${{{STEP}.rows_derived.0.comment_body}}"
    for sid in CARDS:  # the card previews the comment, so the text exists before it
        assert STEP in steps[sid]["depends_on"], sid
    step = steps[STEP]
    assert step["depends_on"] == ["s04_narrative"]
    assert step["guard"] == steps["s04_narrative"]["guard"]  # same lane as the model summary
    old = step["inputs"]["rows"][0]["old_body"]
    assert old.startswith("${s04_narrative.text}\n\nĐề xuất của nhân viên số AgentOS — PL: ")
    assert old.endswith("${s02e_transform.rows_derived.0.ticket_note_block || ''}")
    assert step["inputs"]["rows"][0]["team_comment"] == "${team_comment || ''}"


def test_the_text_step_holds_no_use_case_code():
    import re

    assert re.search(r"\b(?:INC|SR)-\d", json.dumps(_steps()[STEP], ensure_ascii=False)) is None


@pytest.mark.parametrize(("given", "team"), [
    (None, False), ("", False), (" \n ", False), ("\t", False),
    ("x", True), (TEAM_COMMENT, True), ("  " + TEAM_COMMENT + "\n", True)])
def test_a_blank_team_comment_is_no_team_comment_anything_else_is_posted_as_is(given, team):
    got = _derive({"old_body": "cũ", "team_comment": given})
    assert got["has_team"] is team
    assert got["comment_body"] == (given if team else "cũ")


def test_a_long_team_comment_is_not_dropped_by_the_regex_bound():
    """``regex_extract`` returns '' past 10 000 characters; the blank check reads only the head, so a
    long (valid) text must not fall back to the old comment silently."""
    long_text = TEAM_COMMENT + "\n" + ("Dòng bổ sung. " * 1500)
    assert len(long_text) > 10_000
    got = _derive({"old_body": "cũ", "team_comment": long_text})
    assert got["has_team"] is True and got["comment_body"] == long_text


# ── the run (golden engine) ──────────────────────────────────────────────────

def test_a_team_comment_is_the_whole_comment_and_every_field_is_still_written(
        definitions, tmp_path, monkeypatch):
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, CASE)
    body = _comment(writes)
    assert body == TEAM_COMMENT
    assert not [b for b in OLD_BLOCKS if b in body]
    assert [t for t, _ in writes] == list(pic.W1_02_WRITES[1:])  # comment, fields, transition
    assert pic._sent(writes, "jira_update_issue")["fields"] == GOLDEN_FIELDS  # PL + SM + due date


def test_a_voucher_line_of_the_hand_off_stays_in_the_comment(definitions, tmp_path, monkeypatch):
    text = TEAM_COMMENT + VOUCHER_LINE
    writes = pic._w1_02_writes(
        definitions, tmp_path, monkeypatch, CASE, inputs={"team_comment": text},
        expect={f"outputs.{STEP}.rows_derived.0.comment_body": text})
    assert _comment(writes) == text and _comment(writes).endswith("VC-MOCK-0001: đã sử dụng")


def test_a_ticket_note_does_not_enter_a_team_comment(definitions, tmp_path, monkeypatch):
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, CASE,
                               inputs={"ticket_note": "Ghi chú kiểm tra (mẫu)"})
    assert _comment(writes) == TEAM_COMMENT and "Ghi chú kiểm tra" not in str(writes)


@pytest.mark.parametrize("given", [None, "", " \n "])
def test_no_team_comment_writes_the_old_comment_unchanged(definitions, tmp_path, monkeypatch, given):
    """A hand-off that passes none (every other use case, a run by hand): the comment is the model
    summary then the deterministic line, exactly as W1-02 1.29.1 wrote it."""
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch,
                               "no_team_no_evidence_stays_as_before",
                               inputs={"team_comment": given},
                               expect={"run.status": "succeeded"})
    assert pic._proposal(writes) == OLD_PROPOSAL
    assert not _comment(writes).startswith("Dear anh/chị")
    assert [t for t, _ in writes] == list(pic.W1_02_WRITES[1:])


def test_the_old_ticket_note_block_is_still_appended_without_a_team_comment(
        definitions, tmp_path, monkeypatch):
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, "ticket_note_appended_to_comment")
    body = _comment(writes)
    assert "Đề xuất của nhân viên số AgentOS" in body
    assert "\n\nTóm tắt kết quả kiểm tra (do quy trình kiểm tra chuyển sang):\n" in body


# ── the card (what the Monitor decides on) ───────────────────────────────────

def test_the_approval_card_shows_the_team_comment_and_the_fields_it_will_write(definitions):
    """``egress_candidates`` of the review card: the comment as it will be posted and the field
    write with PL and the person — the PL / SM line the old comment carried is on the field write."""
    from services.runtime.executor import _resolve_value
    from services.runtime.tools.mcp_egress_bindings import egress_candidates

    steps = next(c for n, c in definitions.items() if "wf_ams_w1_02" in n).definition["steps"]
    fields = {"duedate": "2026-11-05", "customfield_10530": [{"id": "31017"}],
              "assignee": {"name": "VanLTB8"}}
    vars_ = {"issue_key": "FADS-1", "s02e_transform": {"rows_derived": [{"fields": fields}]},
             "s04e_comment_text": {"rows_derived": [{"comment_body": TEAM_COMMENT}]},
             "s04c_actor": {"rows_derived": [{"key": "FADS-1", "monitor_email": "m@example.com"}]},
             "s04d_evidence_items": {"skipped": True}}
    got = {c["step_id"]: c for c in egress_candidates(steps, "s05_approval", vars_, _resolve_value)}
    assert got["s06b_jira_add_comment[0]"]["arguments"]["comment_body"] == TEAM_COMMENT
    assert got["s06c_jira_update_issue[0]"]["arguments"]["fields"] == fields
