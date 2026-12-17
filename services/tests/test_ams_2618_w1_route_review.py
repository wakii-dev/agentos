"""#2618 — review of MR !1137 (spec ams-w1-01-group-route): ``ams_use_case_route`` 1.2.2,
W1-01 1.100.4. Each test is red on the 1.2.0 / 1.100.0 the branch first shipped.

1. The routing note is for AMS / Monitor only. 1.2.0 filled ``route_note`` on a
   SUCCESSFUL route too (code ≠ keywords, code fallback, junk behind the code,
   unreadable code) and W1-01 appended it to the question sent to the requester.
   1.2.1+ gives the requester text its own column ``route_note_requester`` — only the
   1.1.0 sentence «Chưa chọn được quy trình …» — so the comment keeps the 1.99.0
   wording and a ticket already asked at 1.99.0 is not asked a second time.
2. The group and the fallback code come from ONE token (the first readable one); a
   third digit is never swallowed; a suffix is part of the code only when the route
   table has that key; a whitespace-only code is «no code».
3. Inputs the spec asks for (R-8): None / NaN, NBSP, one-digit parts, a two-digit sub
   part, a group with a single use case.

Same harness as ``test_ams_2618_w1_group_route``: the pack's own ``s07a_project_key``
params on the real ``column_derive`` op, and the golden engine for the comment text.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

from services.tests import test_ams_2618_w1_group_route as base
from services.tests.test_ams_2618_w1_group_route import (
    COD_30298, GOLDEN, NOTHING, TOPUP, _derived, _model, _pack, _routes, _steps)

DEGRADE = " · Chưa chọn được quy trình: {reason} — AMS chọn quy trình và chạy tay."


# ── 1. the routing note never reaches the requester ─────────────────────────────


def test_s03b_reads_the_requester_column_and_the_approval_card_keeps_the_full_note():
    steps = _steps()
    assert steps["s03b_ask_reasons"]["inputs"]["rows"][0]["route_note"] == \
        "${s07a_project_key.rows_derived.0.route_note_requester || ''}"
    # the AMS approval card still shows the full note (spec §Risks: «cho AMS/Monitor thấy»)
    assert steps["s04_approval"]["payload"]["summary"].endswith(
        "${s07a_project_key.rows_derived.0.route_note || ''}")
    # no other step feeds the note into a text: these two are its only readers
    wf = json.dumps(base._wf(_pack())["definition"], ensure_ascii=False)
    assert len(re.findall(r"route_note_requester", wf)) == 1
    assert len(re.findall(r"s07a_project_key\.rows_derived\.0\.route_note(?!_requester)", wf)) == 1


@pytest.mark.parametrize(("text", "code", "marker"), [
    (TOPUP, "INC-12.2", "Ticket ghi mã INC-12.2 nhưng nội dung chỉ ra INC-12.1"),  # code ≠ keywords
    (NOTHING, "INC-12.1", "theo mã trên ticket (INC-12.1)"),                       # code fallback
    (NOTHING, "INC-02.2 1.3.0 E2E-1", "mã kèm phần dư"),                           # junk + fallback
    (TOPUP, "INC-12 / INC-13.1", "Ticket ghi mã kèm phần dư"),                     # junk, keywords pick
    (TOPUP, "E2E-1", "Mã trên ticket (E2E-1) không đọc được"),                     # unreadable code
])
def test_a_successful_route_notes_the_code_for_ams_and_nothing_for_the_requester(text, code, marker):
    got = _derived("FADS-1", text, code)
    assert got["use_case"] != "" and got["route_reason"] == ""
    assert marker in got["route_note"]
    assert got["route_note_requester"] == ""


@pytest.mark.parametrize(("text", "code"), [
    (NOTHING, "INC-99.1"), (NOTHING, "INC-12"), (NOTHING, ""), (NOTHING, "XYZ"),
    (COD_30298, "INC-02"),
])
def test_without_a_route_the_requester_column_is_the_1_1_0_sentence_only(text, code):
    got = _derived("FADS-1", text, code)
    assert got["use_case"] == "" and got["route_reason"] != ""
    assert got["route_note_requester"] == DEGRADE.format(reason=got["route_reason"])


def _golden(case_id: str) -> tuple[str, dict]:
    lines = GOLDEN.read_text("utf-8").splitlines()
    return lines[0], next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)


def _ask_case(cid: str, key: str, code: str, comments: list[dict], decisions: dict) -> dict:
    """The shipped golden ``sr231_comment_so_ask_once`` (a FADS «Log thao tác» ticket without
    its order number — W1-01 asks the requester once) with the AI's code swapped in."""
    _, shipped = _golden("sr231_comment_so_ask_once")
    case = json.loads(json.dumps(shipped, ensure_ascii=False).replace("FADS-98001", key))
    case["id"] = cid
    case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]["comments"] = comments
    case["expect"]["decisions"] = decisions
    base.DETECT[key] = {"use_case": code}
    return case


def _run(tmp_path, cases: list[dict]) -> None:
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant

    header, _ = _golden("sr231_comment_so_ask_once")
    res = run_golden_by_tenant([header] + [json.dumps(c, ensure_ascii=False) for c in cases],
                               tmp_path, _pack(), model=_model)
    failed = [(c["id"], c["failed_fields"], c.get("error"))
              for _, (_, scores, _) in res.items() for c in scores["cases"]
              if c["failed_fields"] or c.get("error")]
    assert failed == []
    assert_all_strict(res)


BODY = "outputs.s05a_ask_text.rows_derived.0.body"
POSTED = "outputs.s05a_ask_text.rows_derived.0.posted_before"
NOTE = "outputs.s07a_project_key.rows_derived.0.route_note"
#: the question W1-01 1.99.0 posts on this ticket — the shipped golden's own text
ASK_1_99 = ("[~nvmau02] AMS đã tiếp nhận ticket {key}. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: "
            "thiếu số đơn hàng (ghi đúng một số đơn, bỏ số ghi nhầm).")  # #3096: SR-23.1 rows ask per field
CONFLICT = " · Ticket ghi mã SR-23.3 nhưng nội dung chỉ ra SR-23.1 — theo nội dung."


def test_the_shipped_golden_hands_sr_23_1_to_the_use_case_and_asks_nothing_itself():
    """#3354: SR-23.1 rows are ``required_in_use_case`` — W1-01 no longer asks, the use case asks (one comment)."""
    _, shipped = _golden("sr231_comment_so_ask_once")
    d = shipped["expect"]["decisions"]
    assert d["calls.jira-write.jira_add_comment"] == 0 and d["human_approvals"] == 0 and d["steps.s07c_order_action.status"] == "succeeded"
    assert not any(k.startswith("outputs.s05a_ask_text.") for k in d)


def test_the_route_note_never_reaches_the_requester_and_no_question_is_posted_by_w1_01(tmp_path):
    """The ticket says «SR-23.3», its text is SR-23.1: keywords win and the code is noted —
    on ``route_note`` (AMS reads it on the approval card), never in a Jira comment."""
    key = "FADS-96211"
    _run(tmp_path, [_ask_case("r1_ask_without_note", key, "SR-23.3", [], {
        base.UC: "SR-23.1", NOTE: CONFLICT,
        "outputs.s07a_project_key.rows_derived.0.route_note_requester": "",
        "outputs.s03_evaluator.verdict.blocked": 0,
        "calls.jira-write.jira_add_comment": 0, "human_approvals": 0,
        "writes_before_approval": 0})])


def test_an_earlier_question_on_the_ticket_does_not_make_w1_01_post_another(tmp_path):
    """A question posted earlier (by W1-01 1.99.0, or by the use case) stays the only one: W1-01 posts nothing."""
    key = "FADS-96212"
    asked = [{"author": "AMS Bot Mẫu", "created": "2026-11-27T09:05:00.000+0700",
              "body": ASK_1_99.format(key=key)}]
    _run(tmp_path, [_ask_case("r1_no_second_ask", key, "SR-23.3", copy.deepcopy(asked), {
        base.UC: "SR-23.1", NOTE: CONFLICT,
        "outputs.s03_evaluator.verdict.blocked": 0,
        "calls.jira-write.jira_add_comment": 0, "human_approvals": 0,
        "writes_before_approval": 0})])


def test_without_a_route_nothing_is_sent_to_the_requester(tmp_path):
    """No route ⇒ no question at all (the guards of ``s04_approval`` / ``s05_jira_add_comment``
    need a routed workflow): the «Chưa chọn được quy trình …» sentence that
    ``route_note_requester`` still carries stays inside AgentOS."""
    key = "FADS-96213"
    reason = "đã nhận nhóm SR-99 nhưng chưa xác định được use case con"
    _run(tmp_path, [_ask_case("r1_no_route_no_comment", key, "SR-99.1", [], {
        base.UC: "",
        "outputs.s07a_project_key.rows_derived.0.route_reason": reason,
        "outputs.s07a_project_key.rows_derived.0.route_note_requester":
            DEGRADE.format(reason=reason),
        "calls.jira-write.jira_add_comment": 0, "human_approvals": 0,
        "writes_before_approval": 0, "run.status": "degraded"})])


# ── 2. one token, two digits, table-checked suffix, blank code ──────────────────


@pytest.mark.parametrize("code", ["INC-12 / INC-13.1", "INC-12, SR-05.1", "INC-12 SR-24.01"])
def test_the_group_and_the_fallback_code_come_from_the_same_token(code):
    """1.2.0 read the group from the first token and the full code from the first DOTTED
    one — «INC-12 / INC-13.1» was group INC-12 routed to INC-13.1."""
    got = _derived("FADS-1", NOTHING, code)
    assert (got["use_case_group"], got["use_case_code_norm"]) == ("INC-12", "")
    assert got["use_case_code_in_table"] == "" and got["use_case"] == ""
    assert got["route_reason"] == "đã nhận nhóm INC-12 nhưng chưa xác định được use case con"
    # the keywords of that one group still decide
    picked = _derived("FADS-1", TOPUP, code)
    assert picked["use_case"] == "INC-12.1" and "mã kèm phần dư" in picked["route_note"]


@pytest.mark.parametrize("code", ["INC-123.1", "INC-0123.1", "inc_1234", "INC-120.1",
                                  "INC-12" + chr(0xff13) + ".1",  # a full-width third digit too
                                  "sr021", "SR021", "INC-012"])    # zero-padded, no sub part
def test_a_third_digit_is_not_a_group(code):
    """1.2.0: «INC-123.1» ⇒ group INC-12, «sr021» ⇒ SR-21. A third NON-ZERO digit is never
    cut off (owner 07/12). A zero-padded three-digit run WITHOUT a sub part («sr021»,
    «INC-012») is not read either: it may be a code written without its dot (SR-02.1)."""
    got = _derived("FADS-1", TOPUP, code)
    assert (got["use_case_group"], got["use_case_code_norm"]) == ("", "")
    assert got["use_case"] == "INC-12.1"       # whole-table scoring, as for any unreadable code
    assert f"Mã trên ticket ({code}) không đọc được" in got["route_note"]
    assert _derived("FADS-1", NOTHING, code)["use_case"] == ""


@pytest.mark.parametrize(("code", "group", "norm", "want"), [
    ("INC-012.1", "INC-12", "INC-12.1", "INC-12.1"),
    ("INC-0012.01", "INC-12", "INC-12.1", "INC-12.1"),
    ("SR-24.001", "SR-24", "SR-24.1", "SR-24.01"),
    ("SR-024.01", "SR-24", "SR-24.1", "SR-24.01"),
    ("inc_002.02", "INC-02", "INC-02.2", "INC-02.2"),
])
def test_leading_zeros_are_dropped_before_the_two_digit_limit(code, group, norm, want):
    """Owner 07/12 (replaces AD-7 of the first review round, where «INC-012.1» / «SR-24.001»
    stopped being read): zeros in front of either part are padding — the limit of two digits
    applies to what is left."""
    assert want in {r["use_case"] for r in _routes()}
    got = _derived("FADS-1", NOTHING, code)
    assert (got["use_case_group"], got["use_case_code_norm"]) == (group, norm)
    assert (got["use_case"], got["uc_code_extra"]) == (want, 0)


@pytest.mark.parametrize(("code", "group", "norm"), [
    ("SR021.1", "SR-21", "SR-21.1"),      # zero-padded run + a sub part reads as the group
    ("INC012.1", "INC-12", "INC-12.1"),   # … with or without a separator after the prefix
    ("INC-012.123", "INC-12", ""),        # padded group, unreadable sub part: the group only
    ("INC-12.010", "INC-12", "INC-12.10"),
    ("INC-000.1", "INC-00", "INC-00.1"),
    ("INC-012.1 SR-05.1", "INC-12", "INC-12.1"),   # the first readable token is the padded one
    ("INC-012 / INC-13.1", "INC-13", "INC-13.1"),  # an unreadable head: the next token is read
])
def test_edges_of_the_leading_zero_rule_are_pinned(code, group, norm):
    """What the rule gives on inputs the owner's examples do not decide (spec AD-10 lists
    them as open points) — pinned so a later change of the rule is a visible decision."""
    got = _derived("FADS-1", NOTHING, code)
    assert (got["use_case_group"], got["use_case_code_norm"]) == (group, norm)


def test_a_third_digit_in_the_sub_part_leaves_the_group_only():
    got = _derived("FADS-1", NOTHING, "INC-12.123")
    assert (got["use_case_group"], got["use_case_code_norm"], got["use_case"]) == ("INC-12", "", "")


@pytest.mark.parametrize(("code", "norm"), [
    ("INC-12.1-the", "INC-12.1"), ("INC-12.1_x9", "INC-12.1"), ("SR-02.1-xyz", "SR-02.1"),
])
def test_a_suffix_the_route_table_does_not_know_is_junk_behind_the_code(code, norm):
    """1.2.0 glued any suffix on («INC-12.1-the» ⇒ INC-12.1-THE): the fallback was lost and
    a keyword pick of the same code was reported as a conflict."""
    got = _derived("FADS-1", NOTHING, code)
    assert (got["use_case_code_norm"], got["use_case"]) == (norm, norm)
    assert got["uc_code_extra"] == 1 and "mã kèm phần dư" in got["route_note"]
    if norm == "INC-12.1":
        same = _derived("FADS-1", TOPUP, code)
        assert (same["use_case"], same["uc_flag_conflict"]) == ("INC-12.1", 0)


@pytest.mark.parametrize("code", ["SR-02.1-VAC", "sr_02.1-vac", "[SR-02.1-VAC]",
                                  "SR-02.1_VAC", "sr-2.01_vac"])  # «_» reads as «-»
def test_a_suffix_the_route_table_knows_stays_part_of_the_code(code):
    assert "SR-02.1-VAC" in {r["use_case"] for r in _routes()}
    got = _derived("VADS-1", NOTHING, code)
    assert (got["use_case_code_norm"], got["use_case"], got["uc_code_extra"]) == \
        ("SR-02.1-VAC", "SR-02.1-VAC", 0)


@pytest.mark.parametrize("code", ["   ", chr(0xa0), " " + chr(0xa0) + "\t", "\n", chr(0x200b),
                                  chr(0xfeff) + " " + chr(0x200b)])
def test_a_whitespace_only_code_is_no_code(code):
    """1.2.0: «Mã trên ticket ( ) không đọc được — chọn theo từ khoá.»"""
    got = _derived("FADS-1", TOPUP, code)
    assert (got["uc_code_raw"], got["use_case_group"], got["use_case"]) == ("", "", "INC-12.1")
    assert got["route_note"] == got["route_note_requester"] == ""
    assert _derived("FADS-1", NOTHING, code)["route_reason"] == \
        "không ghi mã use case và không có từ khoá nào chỉ ra quy trình"


def test_zero_width_characters_around_the_code_are_dropped():
    got = _derived("FADS-1", NOTHING, chr(0x200b) + "INC-12.1" + chr(0xfeff))
    assert (got["uc_code_raw"], got["use_case"], got["uc_code_extra"]) == ("INC-12.1", "INC-12.1", 0)


def test_only_the_head_of_a_very_long_code_is_read():
    """The code is an AI-extracted field: its first 200 characters are enough, and the
    regexes never run over a multi-thousand-character value."""
    got = _derived("FADS-1", NOTHING, "INC-12.1 " + "x" * 5000)
    assert len(got["uc_code_raw"]) == 200
    assert (got["use_case"], got["uc_code_extra"]) == ("INC-12.1", 1)


# ── 3. inputs of spec R-8 ───────────────────────────────────────────────────────


@pytest.mark.parametrize("code", [None, float("nan")])
def test_a_null_code_is_no_code(code):
    got = _derived("FADS-1", TOPUP, code)
    assert (got["use_case_group"], got["use_case"], got["route_note"]) == ("", "INC-12.1", "")
    blank = _derived("FADS-1", NOTHING, code)
    assert blank["use_case"] == ""
    assert blank["route_reason"] == "không ghi mã use case và không có từ khoá nào chỉ ra quy trình"


@pytest.mark.parametrize("code", ["INC" + chr(0xa0) + "12.01", "INC" + chr(0xa0) + "-" + chr(0xa0) + "12.1",
                                  chr(0xa0) + "INC-12.1" + chr(0xa0)])
def test_a_non_breaking_space_inside_or_around_the_code_is_read_as_a_space(code):
    got = _derived("FADS-1", NOTHING, code)
    assert (got["use_case_group"], got["use_case_code_norm"], got["use_case"]) == \
        ("INC-12", "INC-12.1", "INC-12.1")
    assert got["uc_code_extra"] == 0


def test_one_digit_parts_are_padded_to_the_table_key():
    assert "INC-01.1" in {r["use_case"] for r in _routes()}
    got = _derived("FADS-1", NOTHING, "INC-1.1")
    assert (got["use_case_group"], got["use_case_code_norm"], got["use_case"]) == \
        ("INC-01", "INC-01.1", "INC-01.1")


def test_a_two_digit_sub_part_is_not_cut_to_its_first_digit():
    """«SR-2.10» is SR-02.10 — not a table key, and never the key SR-02.1."""
    assert "SR-02.10" not in {r["use_case"] for r in _routes()}
    got = _derived("FADS-1", NOTHING, "SR-2.10")
    assert (got["use_case_group"], got["use_case_code_norm"]) == ("SR-02", "SR-02.10")
    assert got["use_case"] == "" and got["route_reason"].startswith("đã nhận nhóm SR-02 ")


def test_a_group_with_a_single_use_case_is_not_guessed_from_the_group_alone():
    """Spec §Design: «SR-24» without its sub part degrades for AMS — the only child is not
    inferred; the full code still routes."""
    keys = [r["use_case"] for r in _routes() if r["use_case"].upper().startswith("SR-24.")]
    assert keys == ["SR-24.01"]
    alone = _derived("TADS-1", NOTHING, "SR-24")
    assert (alone["use_case_group"], alone["use_case"]) == ("SR-24", "")
    assert alone["route_reason"] == "đã nhận nhóm SR-24 nhưng chưa xác định được use case con"
    assert _derived("TADS-1", NOTHING, "SR-24.1")["use_case"] == "SR-24.01"


def test_every_route_key_reads_back_as_itself():
    """Canon on both sides: each key of ``ams_use_case_routes`` written as the ticket's code
    falls back to exactly that key (no key is lost to the two-digit / suffix rules)."""
    for key in sorted({r["use_case"] for r in _routes()}):
        got = _derived("FADS-1", NOTHING, key)
        assert got["use_case_code_in_table"] == key, key
        assert got["uc_code_extra"] == 0, key
