"""#2360 phần B — W1-02 ``team_comment``: the comment a hand-off passes is posted verbatim.

INC-03.1 / INC-03.2 (W2) build the whole comment for the project team (greeting, *Vấn đề*, *Mã đơn
hàng*, *Dữ liệu đã kiểm tra và bằng chứng*, *Việc cần team dự án làm*, one *Voucher* line when there is
one) and hand it to W1-02 as the optional input ``team_comment``. W1-02 1.32.0:

* ``s04e_comment_text`` (column_derive, after both drafts, before both cards) = ``team_comment``
  when it has a non-blank character, else the comment of #2335 (the drafted summary, from
  ``s04k_conclusion_narrative`` or ``s04_narrative``, + the ticket_note block; no «Đề xuất của nhân
  viên số AgentOS» line any more), kept as ``inputs.rows.0.old_body``;
* ``s06b`` / ``s06kb`` post that one column; PL, assignee, due date, Monitor, labels and the
  transition (``s06c`` / ``s07*``) are untouched, so the card still shows the fields it will write.

Offline on the W1 golden engine (``test_s1_w1_02_pic_evidence``'s helpers), no DB. Red when reverted:
every test reads ``s04e_comment_text`` or the ``team_comment`` input, both added by #2360.
"""
from __future__ import annotations

import json

import pytest

from services.tests import test_s1_w1_02_pic_evidence as pic
from services.tests.test_s1_w1_pack import NOTE_HEAD, PACK_PATH, TENANT, _pack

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
#: the lines the old comment carried (W1-02 ≤ 1.30.0); none may reach a team comment
OLD_BLOCKS = ("Đề xuất của nhân viên số AgentOS", "Tóm tắt kết quả kiểm tra", "Người phụ trách:",
              "Trường chưa ghi lên Jira")
#: the comment of #2335 (W1-02 1.31.0), literal: the drafted summary of the run's lane, then the
#: ticket_note block. This is ``s04e_comment_text.inputs.rows.0.old_body``.
OLD_BODY = ("${s04k_conclusion_narrative.text || s04_narrative.text || ''}"
            "${s02e_transform.rows_derived.0.ticket_note_block || ''}")
DRAFTS = ("s04_narrative", "s04k_conclusion_narrative")
COMMENT_STEPS = ("s06b_jira_add_comment", "s06kb_jira_add_comment")
CARDS = ("s05_approval", "s05c_conclusion_approval")
GOLDEN_FIELDS = {"duedate": "2026-10-29", "labels": ["Data_Bravo", "Oshin"],
                 "assignee": {"name": "TrungTM7"}, "customfield_10530": [{"id": "31002"}]}


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


#: #2934: the AMS sheet row 5/6 sentence that now opens every comment to the project team.
#: These #2360 / #2383 / #2587 tests are about the text AFTER it (posted verbatim), so the
#: helpers strip it (``pic.strip_ams_lead``); the new tests below pin the sentence itself.
strip_ams_lead = pic.strip_ams_lead


def _derive(row: dict) -> dict:
    """The step's derivations in order on one row, like ``column_derive`` does.
    ``comment_body`` / ``base_body`` come back WITHOUT the #2934 opening sentence (see
    ``strip_ams_lead``); the raw values are kept in ``*_with_lead``."""
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in _steps()[STEP]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    for key in ("comment_body", "base_body"):
        col[key + "_with_lead"] = col[key]
        col[key] = strip_ams_lead(str(col[key]))
    return col


def _comment(writes: list[tuple[str, dict]]) -> str:
    return pic._comment(writes)


def _writes_and_summary(definitions, tmp_path, monkeypatch, case: str, **kw):
    """``(writes, summary)``: the Jira writes of one W1-02 golden case and the text the drafting
    double returned for it (exactly one of the two drafts runs on a run that writes the comment)."""
    seen: list[str] = []
    real = pic.base._model

    def model(vars_, step, spec):
        out = real(vars_, step, spec)
        if step["id"] in DRAFTS:
            seen.append(out["text"])
        return out

    monkeypatch.setattr(pic.base, "_model", model)
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, case, **kw)
    assert len(seen) == 1 and seen[0].strip(), seen
    return writes, seen[0]


# ── the input ────────────────────────────────────────────────────────────────

def test_team_comment_is_a_declared_optional_advanced_handoff_only_text_input():
    from services.runtime.triggers.targets import check_declared_inputs

    wf = _wf()
    for inputs in (wf["definition"]["inputs"],
                   json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]["inputs"]):
        item = next(i for i in inputs if i["name"] == "team_comment")
        assert (item["type"], item["required"], item["advanced"], item["handoff_only"]) == (
            "string", False, True, True)
    assert wf["version"] == "1.65.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2366: W1-02 1.35.0 (lane by ticket Monitor); #2310: W1-02 1.39.0
    check_declared_inputs(wf["definition"], {"issue_key": "TADS-1", "project_key": "TADS",
                                             "issue_type": "Incident", "pl": "PL1.2",
                                             "team_comment": TEAM_COMMENT})


# ── the one place the comment text is chosen ────────────────────────────────

def test_both_comment_steps_post_the_one_derived_text_and_both_cards_wait_for_it():
    steps = _steps()
    for sid in COMMENT_STEPS:
        want = (f"${{s05cz_actor.rows_derived.0.override_comment || {STEP}.rows_derived.0.comment_body}}"
                if sid == "s06kb_jira_add_comment"
                else f"${{{STEP}.rows_derived.0.comment_body}}")
        assert steps[sid]["params"]["comment_body"] == want
    for sid in CARDS:  # the card previews the comment, so the text exists before it
        assert STEP in steps[sid]["depends_on"], sid
    step = steps[STEP]
    assert step["depends_on"] == ["s02f_assignee_line", "s04_narrative",
                                  "s04k_conclusion_narrative", "s02a_jira_get_issue"]  # #2383: + the assignee line; #2589: + the comments already on the ticket
    assert step["inputs"]["rows"][0]["old_body"] == OLD_BODY  # the comment of #2335, unchanged
    assert "Đề xuất của nhân viên số AgentOS" not in json.dumps(step, ensure_ascii=False)
    assert step["inputs"]["rows"][0]["team_comment"] == "${team_comment || ''}"


@pytest.mark.parametrize(("ready", "fields_only"), [(True, False), (False, False),
                                                    (True, True), (False, True)])
def test_the_text_step_runs_in_the_lanes_where_a_draft_runs(ready, fields_only):
    """Same lane as the model summary: it runs when (and only when) one of the two drafts does, so
    the card and the comment never wait for a text that is never built."""
    from services.tests.test_ams_w1_02_conclusion_approval import _guard

    steps = _steps()
    vars_ = {"s00_run_inputs": {"rows_derived": [{"reply_ready": ready,
                                                  "fields_only_run": fields_only}]}}
    ran = {sid: bool(_guard(steps[sid]["guard"], vars_)) for sid in (*DRAFTS, STEP)}
    assert ran[STEP] is (ran["s04_narrative"] or ran["s04k_conclusion_narrative"])
    assert ran[STEP] is (not fields_only)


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
        expect={f"outputs.{STEP}.rows_derived.0.comment_body": None})  # #2934: lead first, text after
    assert _comment(writes) == text and _comment(writes).endswith("VC-MOCK-0001: đã sử dụng")


def test_a_ticket_note_does_not_enter_a_team_comment(definitions, tmp_path, monkeypatch):
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, CASE,
                               inputs={"ticket_note": "Ghi chú kiểm tra (mẫu)"})
    assert _comment(writes) == TEAM_COMMENT and "Ghi chú kiểm tra" not in str(writes)


@pytest.mark.parametrize("given", [None, "", " \n "])
def test_no_team_comment_writes_the_old_comment_unchanged(definitions, tmp_path, monkeypatch, given):
    """A hand-off that passes none (every other use case, a run by hand): the comment is the
    drafted summary alone, exactly as W1-02 1.31.0 (#2335) wrote it: no proposal line."""
    writes, summary = _writes_and_summary(
        definitions, tmp_path, monkeypatch, "no_team_no_evidence_stays_as_before",
        inputs={"team_comment": given}, expect={"run.status": "succeeded"})
    assert _comment(writes) == summary
    assert not [b for b in OLD_BLOCKS if b in _comment(writes)]
    assert [t for t, _ in writes] == list(pic.W1_02_WRITES[1:])


def test_the_ticket_note_block_is_still_appended_without_a_team_comment(
        definitions, tmp_path, monkeypatch):
    """#2335: the note follows the drafted summary after a blank line, no heading."""
    note = "Đã thu: 1.250.000 · Còn thiếu: 0\nKết luận: đã thu đủ (mẫu)."
    writes, summary = _writes_and_summary(
        definitions, tmp_path, monkeypatch, "ticket_note_appended_to_comment",
        inputs={"ticket_note": f"\n {note} \n"},
        expect={"outputs.s02e_transform.rows_derived.0.ticket_note_block": NOTE_HEAD + note})
    assert _comment(writes) == summary + NOTE_HEAD + note
    assert not [b for b in OLD_BLOCKS if b in _comment(writes)]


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


def test_the_comment_opens_with_the_ams_sheet_sentence():
    """#2934: AMS sheet row 5 (Incident) / row 6 (Support Request) opens the comment to the
    project team; the team text / summary follows after one blank line, unchanged."""
    row = {"assignee": "an.nv", "assignee_placeholder": "{assignee}", "old_body": "Tóm tắt.",
           "team_comment": "", "uc_note": "", "nc_text": "", "no_conclusion": "",
           "existing_comments": [], "issue_type": "Incident"}
    inc = _derive(row)
    assert inc["comment_body_with_lead"] == (
        "Nhờ team dự án của [~an.nv] kiểm tra và xử lý giúp AMS case này ạ.\n\nTóm tắt.")
    sr = _derive({**row, "issue_type": "Support Request"})
    assert sr["comment_body_with_lead"] == (
        "Nhờ [~an.nv] hỗ trợ yêu cầu này giúp AMS ạ.\n\nTóm tắt.")
    none = _derive({**row, "assignee": ""})            # nobody to tag ⇒ «team dự án»
    assert none["comment_body_with_lead"].startswith(
        "Nhờ team dự án kiểm tra và xử lý giúp AMS case này ạ.\n\n")
    team = _derive({**row, "team_comment": "Dear {assignee}, nội dung."})
    assert team["comment_body_with_lead"].endswith("\n\nDear [~an.nv], nội dung.")
    empty = _derive({**row, "old_body": ""})           # nothing to say ⇒ no comment (#2774)
    assert empty["base_body_with_lead"] == ""


def test_the_run_posts_the_ams_sheet_sentence_first(definitions, tmp_path, monkeypatch):
    """#2934 on the golden engine: the posted comment = row 5/6 sentence, one blank line, then
    the hand-off's team text verbatim."""
    writes = pic._w1_02_writes(
        definitions, tmp_path, monkeypatch, CASE,
        expect={f"outputs.{STEP}.rows_derived.0.comment_body": None})
    raw = pic._comment_raw(writes)
    assert pic.AMS_LEAD.match(raw), raw[:120]
    assert raw.endswith("\n\n" + TEAM_COMMENT)


_ROW = {"assignee": "an.nv", "assignee_placeholder": "{assignee}", "old_body": "", "team_comment": "",
        "uc_note": "", "nc_text": "", "no_conclusion": "", "existing_comments": [],
        "issue_type": "Incident"}


@pytest.mark.parametrize(("field", "text"), [
    # INC-11.1 (#2927): the use case writes the row 5 sentence itself, «anh/chị» instead of a tag
    ("team_comment", "Dear anh/chị {assignee},\nNhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ.\nVấn đề: x"),
    # tagged, other spacing / no diacritics / no final dot (compared after folding)
    ("team_comment", "Nhờ  team dự án của [~dev.moi]   kiểm tra va xu ly giup AMS case nay a\nVấn đề: x"),
    # row 6 (Support Request wording) inside the drafted summary
    ("old_body", "Nhờ [~an.nv] hỗ trợ yêu cầu này giúp AMS ạ.\n\nTóm tắt."),
    ("nc_text", "Nhờ team dự án kiểm tra và xử lý giúp AMS case này ạ.\n\nChưa có kết luận."),
])
def test_a_body_that_already_holds_the_sheet_sentence_gets_no_second_one(field, text):
    """#2934 review P1: a use case that already writes the row 5 / 6 sentence (INC-11.1 #2927, SR-13.1 /
    INC-26.1 #1323) must not get the opening sentence twice."""
    got = _derive({**_ROW, field: text})
    posted = got["comment_body_with_lead"]
    expected = text.replace("{assignee}", "[~an.nv]")
    assert posted == expected, posted
    assert posted.count("Nhờ") == 1
    # and without that sentence in the body the opening one IS added (control)
    assert _derive({**_ROW, field: "Vấn đề: x"})["comment_body_with_lead"].startswith("Nhờ ")


def test_the_assignee_is_not_tagged_twice_when_the_team_text_already_tags_it():
    """#2934 review P3: ``{assignee}`` in the team text is replaced by the tag; the opening sentence
    then names «team dự án» only."""
    got = _derive({**_ROW, "team_comment": "Dear anh/chị {assignee}, nội dung."})
    assert got["comment_body_with_lead"] == (
        "Nhờ team dự án kiểm tra và xử lý giúp AMS case này ạ.\n\nDear anh/chị [~an.nv], nội dung.")
    assert got["comment_body_with_lead"].count("[~an.nv]") == 1
    sr = _derive({**_ROW, "issue_type": "Support Request", "team_comment": "Dear {assignee}, nội dung."})
    assert sr["comment_body_with_lead"] == (
        "Nhờ team dự án hỗ trợ yêu cầu này giúp AMS ạ.\n\nDear [~an.nv], nội dung.")
    # a text without the placeholder still gets the tagged opening sentence
    plain = _derive({**_ROW, "team_comment": "Dear anh/chị, nội dung."})
    assert plain["comment_body_with_lead"].startswith("Nhờ team dự án của [~an.nv] kiểm tra")


def test_a_no_conclusion_run_tags_the_assignee_when_only_the_team_text_did():
    """#2934 review 2 P1: ``lead_tag`` follows the body that is really posted. On a no-conclusion run
    the posted body is ``nc_text`` (no tag), so a ``{assignee}`` in the team text must not drop the
    tag from the opening sentence there."""
    row = {**_ROW, "team_comment": "Dear anh/chị {assignee}, nội dung.", "no_conclusion": True,
           "nc_text": "Chưa kiểm được, AMS xử lý tay."}
    got = _derive(row)
    assert got["comment_body_with_lead"] == (
        "Nhờ team dự án của [~an.nv] kiểm tra và xử lý giúp AMS case này ạ.\n\nChưa kiểm được, AMS xử lý tay.")
    assert got["comment_body_with_lead"].count("[~an.nv]") == 1
    # the team text itself (conclusion lane, override_comment) keeps the untagged opening sentence
    assert got["base_body_with_lead"] == (
        "Nhờ team dự án kiểm tra và xử lý giúp AMS case này ạ.\n\nDear anh/chị [~an.nv], nội dung.")


@pytest.mark.parametrize("summary", [
    "Team đã kiểm tra và xử lý giúp AMS case này rồi.",          # same words, not a request («Nhờ …»)
    "Đã kiểm tra và xử lý giúp AMS case này, chờ phản hồi.",
])
def test_a_summary_that_only_resembles_the_sentence_does_not_swallow_it(summary):
    got = _derive({**_ROW, "old_body": summary})["comment_body_with_lead"]
    assert got == "Nhờ team dự án của [~an.nv] kiểm tra và xử lý giúp AMS case này ạ.\n\n" + summary


def test_any_whitespace_between_the_words_is_normalised_when_looking_for_the_sentence():
    text = "Nhờ\tteam dự án của anh/chị\t kiểm tra\r\nvà  xử lý giúp AMS\tcase này ạ.\nVấn đề: x"
    got = _derive({**_ROW, "team_comment": text})["comment_body_with_lead"]
    assert got == text
