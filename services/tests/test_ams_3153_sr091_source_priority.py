"""#3153 - SR-09.1 3.5.0: the facts of a ticket come from the newest requester comment that has them, then the description,
then the title (spec ams-sr-09-1 R-2; same order as SR-18.1 ``s00b``).

3.4.0 joined title + description + every requester comment into one text, so a requester who answered «mã đúng là 12345»
under a description that said 80001 made a ticket with two codes (``inside_code`` empty, nothing looked up), and a comment
that changed the system or the role was counted next to the old one. Each kind of fact now reads its own first source:

* Inside code - the first source with a code; ``inside_code`` only when that source names exactly one (two codes in the
  same text still stop with ``no_code``, as in 3.4.0: a wrong guess would grant IAM access to another person);
* title - the first source with a title code (the 5.1 comment);
* owner row / system - the first source the owner table matches (``owner_match_by_src`` keeps one match per source);
* IAM application (``s01b_app_pick`` = ``s01d_app_final``) - the first source with a full application name, else the
  owner rule of that same source;
* role (``s01f_iam_state``) - the first source that names a role of ``listIamRoles``.

Red when reverted: the source order, the per-kind choice, or the bot / other-author filter of the comments.
"""
from __future__ import annotations

import pytest

from services.runtime.specs.expr_text import _fold_text
from services.tests.test_ams_2757_sr091_pack import _derive, _s01f_row, _steps
from services.tests.test_ams_3076_sr091_app_pick import AR_MATCH, _names, _row

REPORTER, OTHER = "nv.mau09", "monitor.mau09"
AR = {"chain": "LC", "project": "TADS", "system": "AR", "match": AR_MATCH, "owner": "o", "pic": "pic.ar", "doc_link": "", "active": True}
RSA = {"chain": "LC", "project": "TADS", "system": "mRSA", "match": "(?:^|[^a-z0-9])m?rsa(?:[^a-z0-9]|$)", "owner": "o",
       "pic": "pic.rsa", "doc_link": "", "active": True}


def _comment(body: str, minute: int, who: str = REPORTER) -> dict:
    return {"author_name": who, "author": who.upper(), "body": body, "created": f"2026-12-14T09:{minute:02d}:00.000+0700"}


def _facts(summary: str = "Phân quyền", description: str = "", comments: list | None = None, excluded: str = "") -> dict:
    row = dict(_steps()["s00b_ticket_facts"]["inputs"]["rows"][0])
    row.update({"attachments": [], "comments": comments or [], "description": description, "key": "TADS-1", "labels": [],
                "excluded_indexes": excluded,
                "monitor_email": "monitor.mau09@mock.example", "monitor_name": OTHER, "owners": [AR, RSA], "reporter": "NV",
                "reporter_name": REPORTER, "status": "0. OPEN", "summary": summary, "ticket_error": "", "iam_in": "",
                "monitor_in": OTHER})
    return _derive("s00b_ticket_facts", row)


# ── s00b: Inside code ────────────────────────────────────────────────────────────────────────────────


def test_the_newest_requester_comment_with_a_code_wins_over_the_description():
    rec = _facts(description="Phân quyền cho user mã Inside 80001", comments=[_comment("mã đúng là: mã Inside 12345", 5)])
    assert (rec["inside_codes"], rec["inside_code"]) == (["12345"], "12345")  # TADS-68905
    assert rec["can_read"] == 1 and rec["lookup"] == [{"monitor_email": "monitor.mau09@mock.example"}]
    newer = _facts(description="mã Inside 80001", comments=[_comment("mã Inside 11111", 1), _comment("mã Inside 22222", 9)])
    assert newer["inside_code"] == "22222"


def test_a_comment_without_a_code_falls_back_to_the_description_then_to_the_title():
    cm = [_comment("em cảm ơn", 5)]
    assert _facts(description="mã Inside 80001", comments=cm)["inside_code"] == "80001"
    assert _facts(summary="Phân quyền mã Inside 55555", description="cần role Editor", comments=cm)["inside_code"] == "55555"
    assert _facts(summary="Phân quyền mã Inside 55555", description="mã Inside 80001")["inside_code"] == "80001"
    none = _facts(description="cần role Editor", comments=cm)
    assert (none["inside_codes"], none["inside_code"], none["can_read"]) == ([], "", 0)


def test_two_codes_in_the_winning_source_take_the_first_and_an_agentos_comment_never_counts():
    two = _facts(description="mã Inside 80001", comments=[_comment("mã Inside 12345 và user mã Inside 67890", 5)])
    assert (two["inside_codes"], two["inside_code"]) == (["12345", "67890"], "12345")  # #3167: the first code, as SR-18.1
    bot = _facts(description="mã Inside 80001",
                 comments=[_comment("Em đã hỗ trợ phân quyền cho user mã Inside 77777", 5)], excluded="0")
    assert bot["inside_code"] == "80001"  # an AgentOS comment = a row of the ledger (#2403), listed in excluded_indexes


# ── s00b: title, owner ───────────────────────────────────────────────────────────────────────────────


def test_the_title_of_the_5_1_comment_follows_the_same_order():
    assert _facts(description="chức danh 11111", comments=[_comment("chức danh 22222", 5)])["title_text"] == "chức danh 22222"
    assert _facts(description="chức danh 11111", comments=[_comment("ok", 5)])["title_text"] == "chức danh 11111"
    assert _facts(description="cần role")["title_text"] == "chức danh theo ticket"


def test_the_owner_row_and_the_system_come_from_the_first_source_the_table_matches():
    both = _facts(description="Phân quyền hệ thống AR", comments=[_comment("em nhầm, hệ thống là mRSA", 5)])
    assert (both["system_name"], both["pic_line"], both["owner_match"]) == ("mRSA", "pic.rsa", RSA["match"])
    assert both["owner_match_by_src"] == [RSA["match"], AR_MATCH, ""]  # per source: comment, description, title
    kept = _facts(description="Phân quyền hệ thống AR", comments=[_comment("cảm ơn", 5)])
    assert (kept["system_name"], kept["in_table"]) == ("AR", 1)
    two = _facts(description="Phân quyền AR và mRSA")  # two systems in ONE source is still «AMS chọn»
    assert (two["in_table"], two["system_name"], two["owner_match_by_src"][0]) == (0, "", "")


# ── s01b / s01d: IAM application ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("step", ["s01b_app_pick", "s01d_app_final"])
def test_the_application_named_in_the_newest_requester_comment_wins(step):
    texts = ["Em xin đổi sang hệ thống [VAC] Portal", "Phân quyền hệ thống AR, mã Inside 90001", "Phân quyền"]
    rec = _derive(step, _row(texts, "FLC", ["", AR_MATCH, ""], step=step))
    assert _names(rec) == [("[VAC] Portal", "FLC")]
    old = _derive(step, _row(["cảm ơn", texts[1], texts[2]], "FLC", ["", AR_MATCH, ""], step=step))
    assert _names(old) == [("AR", "FLC")]  # the comment names nothing: the description decides


def test_the_owner_rule_is_read_inside_its_own_source_and_a_full_name_of_a_later_source_does_not_beat_it():
    # comment: mRSA (owner rule, no full name); description: «AR» (a full name). The comment is the first source with a match.
    rsa = "(?:^|[^a-z0-9])m?rsa(?:[^a-z0-9]|$)"
    rec = _derive("s01b_app_pick", _row(["hệ thống mrsa", "hệ thống AR"], "FLC", [rsa, AR_MATCH]))
    assert _names(rec) == [("[DHV] RSA ", "FLC"), ("RSA ECOM CTV", "FLC")] and rec["need_pick"] == 1


# ── s01f: role ───────────────────────────────────────────────────────────────────────────────────────


def _roles_row(srcs: list[str], held: list[str]) -> dict:
    row = _s01f_row(held, "")
    row.pop("req_text", None)
    row["srcs"] = [_fold_text(s) for s in srcs]
    return row


def test_the_role_comes_from_the_first_source_that_names_one():
    both = _derive("s01f_iam_state", _roles_row(["xin role mock editor", "cần role mock viewer"], ["Mock Viewer"]))
    assert both["req_roles"] == ["Mock Editor"] and both["iam_state"] == "no_role"  # the comment changed the role; Viewer is old
    kept = _derive("s01f_iam_state", _roles_row(["cảm ơn", "cần role mock viewer"], ["Mock Viewer"]))
    assert kept["req_roles"] == ["Mock Viewer"] and kept["iam_state"] == "has_role"
    none = _derive("s01f_iam_state", _roles_row(["cảm ơn", "phân quyền"], ["Mock Viewer"]))
    assert none["req_roles"] == [] and none["iam_state"] == "no_role"
