"""#3167 D, E - SR-09.1 3.7.0: the permission document link of 5.1 and the person AMS / Monitor tags for an off-table system.

D (sheet AMS v02 r234 + Masterdata Owner r24, chốt phương án a 14/12): a system with its own ``doc_link`` keeps it; any other
system gets the common link of the sheet. The common link lives in ONE place (``doc_link_default`` of ``s00b_ticket_facts``),
never copied into the rows of ``ams_system_owners``.

E (Masterdata Owner r23 «Ngoài list hệ thống này thì để monitor tự cmt», chốt 14/12): for a system outside the owner table,
the person AMS / Monitor tags in a comment (``[~X]``) is a valid confirmer of that ticket - only through X's comments AFTER the
first tag, read by the same ``ams_reply_opinion`` scorer (step ``s02t_tag_opinion``). A comment of AMS / Monitor never confirms;
a system in the table keeps the PIC rule.

Red when reverted: the default link, the tag list, the «after the tag» filter or the ``tagged`` state fails the vectors below.
"""
from __future__ import annotations

from services.tests.test_ams_2757_sr091_pack import _derive, _pack, _steps
from services.tests.test_ams_3153_sr091_source_priority import AR, RSA, _comment, _facts

COMMON = "https://confluence.frt.vn/spaces/EAD/pages/108351829/03.+Role+Permission"
MON = "monitor.mau09"


# ── D: the link of 5.1 ───────────────────────────────────────────────────────────────────────────────


def test_a_system_without_its_own_link_gets_the_common_link_and_its_own_link_wins():
    assert _facts(description="Phân quyền hệ thống AR")["doc_link"] == COMMON
    own = dict(RSA, doc_link="https://confluence.frt.vn/spaces/EAD/pages/1/RSA")
    rec = _facts_owners(description="Phân quyền hệ thống mRSA", owners=[AR, own])
    assert rec["doc_link"] == own["doc_link"]
    assert _facts(description="Phân quyền hệ thống lạ")["doc_link"] == COMMON  # not in the table: the common link too


def test_the_common_link_is_one_input_and_never_a_row_of_the_owner_table():
    assert _steps()["s00b_ticket_facts"]["inputs"]["rows"][0]["doc_link_default"] == COMMON
    owners = next(t for t in _pack()["tables"] if t["name"] == "ams_system_owners")
    assert COMMON not in {r.get("doc_link") for r in owners["rows"]}


def _facts_owners(description: str, owners: list) -> dict:
    row = dict(_steps()["s00b_ticket_facts"]["inputs"]["rows"][0])
    row.update({"attachments": [], "comments": [], "description": description, "key": "TADS-1", "labels": [],
                "excluded_indexes": "", "monitor_email": "monitor.mau09@mock.example", "monitor_name": MON, "owners": owners,
                "reporter": "NV", "reporter_name": "nv.mau09", "status": "0. OPEN", "summary": "Phân quyền", "ticket_error": "",
                "iam_in": "", "monitor_in": MON, "ams": []})
    return _derive("s00b_ticket_facts", row)


# ── E: who AMS / Monitor tags ────────────────────────────────────────────────────────────────────────


OFF = "Phân quyền hệ thống Kho Mẫu cho user mã Inside 90001"


def test_the_person_tagged_by_the_monitor_is_listed_with_his_comments_after_the_tag():
    cm = [_comment("Em đồng ý", 1, "pp.mau"),
          _comment("Nhờ [~pp.mau] confirm giúp em yêu cầu này", 3, MON),
          _comment("Confirm", 5, "pp.mau"),
          _comment("Confirm hộ", 6, "nguoi.khac")]
    rec = _facts(description=OFF, comments=cm)
    assert rec["in_table"] == 0 and rec["tagged"] == ["pp.mau"]
    assert [(s["account"], s["raw"]) for s in rec["tag_said"]] == [("pp.mau", "Confirm")]  # not the comment before the tag


def test_a_tag_by_a_ledger_comment_counts_and_a_tag_by_anyone_else_does_not():
    by_ledger = _facts(description=OFF, comments=[_comment("Nhờ [~pp.mau] confirm", 3, "acc.khac"), _comment("ok", 5, "pp.mau")],
                       excluded="0")
    assert by_ledger["tagged"] == ["pp.mau"]
    by_requester = _facts(description=OFF, comments=[_comment("Nhờ [~pp.mau] confirm", 3), _comment("ok", 5, "pp.mau")])
    assert (by_requester["tagged"], by_requester["tag_said"]) == ([], [])


def test_the_reporter_the_monitor_and_a_system_in_the_table_are_never_tagged_confirmers():
    cm = [_comment("Nhờ [~nv.mau09] và [~monitor.mau09] xem giúp", 3, MON), _comment("ok", 5)]
    assert _facts(description=OFF, comments=cm)["tagged"] == []
    in_table = _facts(description="Phân quyền hệ thống AR",
                      comments=[_comment("Nhờ [~pp.mau] confirm", 3, MON), _comment("Confirm", 5, "pp.mau")])
    assert (in_table["in_table"], in_table["tagged"], in_table["tag_said"]) == (1, [], [])


def _confirm(confirmers: list, tag_confirmers, tagged: list, pics: list | None = None) -> dict:
    row = dict(_steps()["s02a_confirm"]["inputs"]["rows"][0])
    row.update({"stage": "ready", "reporter_name": "nv.mau09", "confirmers": confirmers, "people": [], "confirm_images": [],
                "image_failed": [], "long_comments": [], "who": "[~nv.mau09]", "pics": pics or [], "pic_line": "",
                "iam_state": "no_role", "conclusion_exists": 0, "project_commented": 0, "tag_confirmers": tag_confirmers,
                "tagged": tagged})
    return _derive("s02a_confirm", row)


def test_a_confirm_of_the_tagged_person_after_the_tag_is_a_valid_confirm():
    rec = _confirm([{"account": "pp.mau"}], [{"account": "pp.mau"}], ["pp.mau"])
    assert (rec["state"], rec["confirmed"], rec["confirm_names"]) == ("tagged", 1, "pp.mau")
    assert "tag xin confirm" in rec["confirm_line"]


def test_a_confirm_before_the_tag_or_of_another_person_is_not_valid():
    before = _confirm([{"account": "pp.mau"}], None, ["pp.mau"])  # the tag step had no comment after the tag: skipped
    assert (before["state"], before["confirmed"], before["wrong"]) == ("confirm-missing", 0, ["pp.mau"])
    other = _confirm([{"account": "nguoi.khac"}], [{"account": "nguoi.khac"}], ["pp.mau"])
    assert (other["state"], other["confirmed"]) == ("confirm-missing", 0)


def test_the_owner_rule_still_comes_first_for_a_system_in_the_table():
    rec = _confirm([{"account": "pic.ar"}], [], [], pics=["pic.ar"])
    assert rec["state"] == "owner"


def test_the_tag_step_reuses_the_opinion_scorer_of_the_block_on_the_filtered_comments():
    s = _steps()["s02t_tag_opinion"]
    blk = _steps()["ib_opinion"]
    assert s["skill_ref"] == blk["skill_ref"] == {"skill_id": "ams_reply_opinion", "version": "1.0.0"}
    assert s["inputs"]["rows"][0]["comments"] == "${s00b_ticket_facts.rows_derived.0.tag_said}"
    assert s["inputs"]["rows"][0]["words"] == blk["inputs"]["rows"][0]["words"]
    assert s["guard"] == "s00b_ticket_facts.rows_derived.0.tag_said.0"
    assert "s02t_tag_opinion" in _steps()["s02a_confirm"]["depends_on"]
