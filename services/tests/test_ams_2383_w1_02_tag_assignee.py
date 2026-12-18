"""#2383 phần B — W1-02 tags the assignee it just set inside a ``team_comment``.

INC-03.x (W2) build the comment for the project team and open it with the placeholder ``{assignee}``
(«Dear anh/chị {assignee},»): the person is only chosen by W1-02, after the conclusion. W1-02 1.41.0 (= ci 1.40.0 + this change):

* ``s04e_comment_text`` reads the username W1-02 writes into ``fields.assignee.name``
  (``s02f_assignee_line.rows_derived.0.assignee_written``, the Jira Server username, the same
  value the ``jira_update_issue`` write carries) plus the placeholder as pack data;
* a ``team_comment`` that holds the placeholder gets ``[~username]`` there; with no username the
  placeholder and the spaces in front of it are dropped («Dear anh/chị,»);
* no ``team_comment``, or one without the placeholder, is posted exactly as before (#2360 / #2335).

Offline on the W1 golden engine (helpers of ``test_s1_w1_02_pic_evidence``), no DB. Red when
reverted: every test reads the ``assignee`` / ``assignee_placeholder`` inputs or the ``team_text``
derivation added by #2383.
"""
from __future__ import annotations

import json

import pytest

from services.tests import test_s1_w1_02_pic_evidence as pic
from services.tests.test_ams_2360_w1_02_team_comment import (
    OLD_BODY, OVERLAY, STEP, _comment, _derive, _steps, _wf)
from services.tests.test_s1_w1_pack import PACK_PATH, TENANT, _pack

PLACEHOLDER = "{assignee}"
TAIL = ("dưới đây là tóm tắt yêu cầu của ticket dành cho team dự án:\n\n"
        "*Vấn đề:* Đơn hàng đã map tiền nhưng chưa đẩy sang shop.\n"
        "*Mã đơn hàng:* ICT-MOCK-0801")
TEAM = f"Dear anh/chị {PLACEHOLDER}, {TAIL}"
#: golden case whose PL maps to one person (TrungTM7): the field write carries ``assignee.name``
WITH_ASSIGNEE = "team_comment_replaces_the_whole_comment"
#: golden case whose PL has several people: W1-02 assigns nobody (``assignee_written`` is null)
NO_ASSIGNEE = "pl_with_several_sms_assigns_nobody_and_lists_them"
COMMENT_KEY = f"outputs.{STEP}.rows_derived.0.comment_body"


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


# ── the wiring ───────────────────────────────────────────────────────────────

def test_the_step_waits_for_the_assignee_line_and_reads_it_as_an_optional_reference():
    step = _steps()[STEP]
    assert "s02f_assignee_line" in step["depends_on"]
    row = step["inputs"]["rows"][0]
    assert row["assignee"] == "${s02f_assignee_line.rows_derived.0.assignee_written?}"
    assert row["assignee_placeholder"] == PLACEHOLDER  # the placeholder is pack data
    assert row["old_body"] == OLD_BODY  # the comment of #2335 stays as it was
    assert row["team_comment"] == "${team_comment || ''}"


def test_the_username_is_the_one_the_field_write_carries():
    """``assignee_written`` is ``fields.assignee.name`` of s02e (the Jira Server username that
    ``s06c`` writes), not a display name: both steps read the same ``fields`` value."""
    steps = _steps()
    derived = {d["as"]: d["expr"] for d in steps["s02f_assignee_line"]["params"]["derivations"]}
    assert derived["assignee_written"] == (
        "cell_text(map_value('name', map_value('assignee', col['fields'] or {}, {}), '')) or None")
    assert steps["s02f_assignee_line"]["inputs"]["rows"][0]["fields"] == (
        "${s02e_transform.rows_derived.0.fields?}")
    assert steps["s06c_jira_update_issue"]["params"]["fields"] == (
        "${s02e_transform.rows_derived.0.fields}")


def test_the_version_is_1_41_0_in_the_finished_pack_and_the_overlay():
    assert _wf()["version"] == "2.7.0"  # #3378  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443 Start Date; #2411 on top; #2383 phần B on top of ci's 1.40.0 (#2378)
    overlay = json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]
    assert overlay["version"] == "2.7.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting)
    for path in (PACK_PATH, OVERLAY):
        assert "#2383" in json.dumps(json.loads(path.read_text("utf-8"))["_comment"],
                                     ensure_ascii=False), path.name


def test_the_text_step_holds_no_use_case_code():
    import re

    assert re.search(r"\b(?:INC|SR)-\d", json.dumps(_steps()[STEP], ensure_ascii=False)) is None


# ── the text (the step's own derivations) ────────────────────────────────────

@pytest.mark.parametrize("user", ["TrungTM7", "nv.mau02", "a-b_c", "66096"])
def test_a_username_replaces_the_placeholder_with_a_jira_tag(user):
    got = _derive({"old_body": "cũ", "team_comment": TEAM, "assignee": user,
                   "assignee_placeholder": PLACEHOLDER})
    assert got["comment_body"] == f"Dear anh/chị [~{user}], {TAIL}"
    assert got["comment_body"].startswith(f"Dear anh/chị [~{user}],")


@pytest.mark.parametrize("user", [None, "", "  ", "x", "a b", "u]x", "~[u"])
def test_no_valid_username_drops_the_placeholder_and_the_space_before_it(user):
    got = _derive({"old_body": "cũ", "team_comment": TEAM, "assignee": user,
                   "assignee_placeholder": PLACEHOLDER})
    assert got["comment_body"] == f"Dear anh/chị, {TAIL}"
    assert PLACEHOLDER not in got["comment_body"] and "[~" not in got["comment_body"]


@pytest.mark.parametrize("gap", ["", " ", "  ", "   "])
def test_the_spaces_before_the_placeholder_are_merged_away_when_there_is_no_username(gap):
    got = _derive({"old_body": "cũ", "team_comment": f"Dear anh/chị{gap}{PLACEHOLDER}, xin chào",
                   "assignee": None, "assignee_placeholder": PLACEHOLDER})
    assert got["comment_body"] == "Dear anh/chị, xin chào"


def test_every_placeholder_in_the_text_is_replaced():
    text = f"Gửi {PLACEHOLDER}.\nNhờ {PLACEHOLDER} xử lý."
    tagged = _derive({"old_body": "cũ", "team_comment": text, "assignee": "TrungTM7",
                      "assignee_placeholder": PLACEHOLDER})["comment_body"]
    assert tagged == "Gửi [~TrungTM7].\nNhờ [~TrungTM7] xử lý."
    bare = _derive({"old_body": "cũ", "team_comment": text, "assignee": None,
                    "assignee_placeholder": PLACEHOLDER})["comment_body"]
    assert bare == "Gửi.\nNhờ xử lý."


@pytest.mark.parametrize("user", [None, "TrungTM7"])
@pytest.mark.parametrize("text", [
    "Dear anh/chị Nguyễn Văn Mẫu, " + TAIL,           # a name already in the text
    "  Dear anh/chị  Mẫu,  \n" + TAIL + "\n",         # whitespace is kept byte for byte
    "Dear anh/chị {assignee-x}, " + TAIL,             # a different brace word is not the placeholder
])
def test_a_team_comment_without_the_placeholder_is_posted_as_is(user, text):
    got = _derive({"old_body": "cũ", "team_comment": text, "assignee": user,
                   "assignee_placeholder": PLACEHOLDER})
    assert got["comment_body"] == text


@pytest.mark.parametrize("user", [None, "TrungTM7"])
@pytest.mark.parametrize("given", [None, "", " \n "])
def test_no_team_comment_keeps_the_old_comment(user, given):
    got = _derive({"old_body": "cũ", "team_comment": given, "assignee": user,
                   "assignee_placeholder": PLACEHOLDER})
    assert got["has_team"] is False and got["comment_body"] == "cũ"


def test_without_the_placeholder_data_the_text_is_never_touched():
    """A row with no placeholder (an empty one would match everywhere) changes nothing."""
    for ph in (None, ""):
        got = _derive({"old_body": "cũ", "team_comment": TEAM, "assignee": "TrungTM7",
                       "assignee_placeholder": ph})
        assert got["comment_body"] == TEAM


# ── the run (golden engine) ──────────────────────────────────────────────────

def test_the_comment_tags_the_person_the_run_writes_as_assignee(definitions, tmp_path, monkeypatch):
    text = f"Dear anh/chị {PLACEHOLDER}, {TAIL}"
    want = f"Dear anh/chị [~TrungTM7], {TAIL}"
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, WITH_ASSIGNEE,
                               inputs={"team_comment": text}, expect={COMMENT_KEY: want})
    assert _comment(writes) == want and _comment(writes).startswith("Dear anh/chị [~TrungTM7],")
    # the tag is the very username the field write puts on the ticket
    assert pic._sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "TrungTM7"}
    assert PLACEHOLDER not in str(writes)


def test_a_run_that_assigns_nobody_greets_without_a_tag(definitions, tmp_path, monkeypatch):
    text = f"Dear anh/chị {PLACEHOLDER}, {TAIL}"
    want = f"Dear anh/chị, {TAIL}"
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, NO_ASSIGNEE,
                               inputs={"team_comment": text}, expect={COMMENT_KEY: want})
    assert _comment(writes) == want and "[~" not in _comment(writes)
    assert "assignee" not in pic._sent(writes, "jira_update_issue")["fields"]


def test_a_team_comment_without_the_placeholder_is_unchanged_in_a_run(
        definitions, tmp_path, monkeypatch):
    text = f"Dear anh/chị Nguyễn Văn Mẫu, {TAIL}"
    writes = pic._w1_02_writes(definitions, tmp_path, monkeypatch, WITH_ASSIGNEE,
                               inputs={"team_comment": text}, expect={COMMENT_KEY: text})
    assert _comment(writes) == text and "[~" not in _comment(writes)
