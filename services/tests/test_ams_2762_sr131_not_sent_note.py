"""SR-13.1 #2762 (2.5.0 → 2.5.1, spec ams-sr-13-1): the comment of the not_sent conclusion, as the tester asked
(test 08/12, TADS-68480 no message, TADS-68485 message outside the 2-hour window).
Comment kết luận not_sent theo yêu cầu tester: câu mở đầu cố định + tag người đang giữ ticket (hoặc Monitor).
Offline: the pack's own expressions (column_derive of s05_text, W1-02's s02e_transform), no run, no mock."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2172_sr131_pack import _derivation, _s05, _steps
from services.tests._ams_lead import strip_ams_lead

#: The sentence the tester wants every not_sent comment to begin with, up to the tag / after the tag.
OPENING = "Khách hàng báo có nhận được OTP nhưng check log PTT thì không thấy gửi. Nhờ anh/chị "


def _note(project: str = "TADS", **kw) -> str:
    return _s05("not_sent", project, msg_count=0, **kw)["ticket_note"]


@pytest.mark.parametrize("project", ["TADS", "VADS"])
def test_the_not_sent_comment_opens_with_the_testers_sentence_and_tags_the_ticket_assignee(project):
    """The comment is exactly the tester's sentence with the person who holds the ticket tagged; the table's
    Assignee (VietHQ3) no longer decides it. Red when reverted: the old «Em đã kiểm tra log gửi tin … Nhờ [~VietHQ3]».
    Câu mở đầu đúng như tester; tag người đang giữ ticket, không lấy VietHQ3 của bảng."""
    note = _note(project, ticket_assignee="DungDV18", monitor="106403")
    assert note == OPENING + "[~DungDV18] kiểm tra."
    assert "VietHQ3" not in note and "106403" not in note


def test_without_a_ticket_assignee_the_monitor_is_tagged():
    """Owner 2026-12-08: no Assignee on the ticket ⇒ the Monitor (the one W1-02 gives the ticket to)."""
    assert _note(monitor="106403") == OPENING + "[~106403] kiểm tra."
    assert _note(ticket_assignee="  ", monitor="106403") == OPENING + "[~106403] kiểm tra."


def test_with_nobody_to_tag_the_comment_names_no_one_and_never_invents_a_name():
    for who in ({}, {"ticket_assignee": "Việt HQ"}, {"monitor": "Nguyễn Văn A"}):
        note = _note(**who)
        assert note == OPENING + "bên dự án kiểm tra.", (who, note)
        assert "[~" not in note and "  " not in note


def test_a_message_outside_the_window_keeps_the_window_and_the_dropped_count_after_the_sentence():
    """TADS-68485 (message outside the 2-hour window): the tester's sentence first, then what the run looked at, so the
    dropped count still reads. Without dropped / unchecked messages the comment is the sentence alone.
    Tin ngoài khung: câu của tester đứng đầu, sau đó nêu khoảng đã tra + số tin bị loại."""
    note = _note(ticket_assignee="DungDV18", excluded=1)
    assert note == (OPENING + "[~DungDV18] kiểm tra. Em đã kiểm tra log gửi tin từ 15:10 đến 19:10 ngày 06/11/2026."
                    " Ngoài khoảng thời gian này còn 1 tin khác, em không tính.")
    unchecked = _note(ticket_assignee="DungDV18", unchecked=2)
    assert unchecked.startswith(OPENING + "[~DungDV18] kiểm tra.")
    assert unchecked.endswith(" Có 2 tin không rõ giờ gửi, em vẫn tính vào.")


def test_the_comment_has_no_workflow_internal_words():
    for note in (_note(ticket_assignee="DungDV18", excluded=1), _note(monitor="106403"), _note()):
        for bad in ("Tra log PTT", "khung", "(giờ VN)", "PL2.", "Bước", "s0", "đã loại", "{", "[~]", "Hệ thống PTT",
                    "ams_", "check_id", "Nhờ dự án"):
            assert bad not in note, (bad, note)


@pytest.mark.parametrize("project", ["TADS", "VADS"])
def test_the_hand_off_gives_the_ticket_to_its_assignee_or_to_the_monitor_never_to_the_table_person(project):
    """What W1-02 is told must match who the comment tags: the current Assignee (explicitly, because W1-02 would
    otherwise fall back to the single person of ams_assignee_by_pl · PL2.3 = VietHQ3), else «Monitor» — and PL / epic
    are untouched. Red when reverted: assignee VietHQ3.
    Bàn giao W1-02: giữ người đang giữ ticket, chưa có thì Monitor; PL / epic không đổi."""
    has = _s05("not_sent", project, msg_count=0, ticket_assignee="DungDV18", monitor="106403")
    assert (has["handoff_assignee"], has["handoff_assignee_from_monitor"]) == ("DungDV18", None)
    none = _s05("not_sent", project, msg_count=0, monitor="106403")
    assert (none["handoff_assignee"], none["handoff_assignee_from_monitor"]) == (None, True)
    for out in (has, none):
        assert out["handoff_pl"] == "PL2.3" and out["handoff_epic"] == ("TADS-2424" if project == "TADS" else None)
        assert out["handoff_to_testing"] is None


def test_w1_02_writes_the_ticket_assignee_or_the_monitor_not_viethq3():
    """Boundary SR-13.1 s06_handoff → WF-W1-02 (offline, W1-02's own expressions) for TADS not_sent: with a ticket
    Assignee W1-02 writes that person, without one it writes the Monitor; PL2.3 + epic TADS-2424 as before.
    Ranh giới SR-13.1 → W1-02: Assignee = người đang giữ ticket, chưa có ⇒ Monitor."""
    from services.runtime.specs.expr_engine import evaluate
    from services.tests._ams_need_info_w102 import resolve_handoff
    from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars, _steps as w1_steps, _tables

    for ticket_assignee, expected in (("DungDV18", "DungDV18"), ("", "106403")):
        s05 = _s05("not_sent", "TADS", msg_count=0, ticket_assignee=ticket_assignee, monitor="106403")
        board = {"issue_key": "TADS-9204", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
                 "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
                 "s00a_jira_get_issue": {"monitor_name": "106403", "updated": "2026-12-01T08:00:00.000+0700"}}
        inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
        assert inputs["ticket_note"].startswith(OPENING + f"[~{expected}] kiểm tra.")
        vars_ = _run_vars(ticket_monitor="106403", **{k: v for k, v in inputs.items() if k != "issue_key"})
        pl_rows = [r for r in _tables()["ams_assignee_by_pl"] if (r["project"], r["pl"]) == ("TADS", "PL2.3")]
        assert [r["assignee"] for r in pl_rows] == ["VietHQ3"]  # the fallback W1-02 would use without the hand-off person
        vars_.update({"s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"], "created": "2026-12-01T08:00:00.000+0700",
                                              "priority": "High", "assignee": None},
                      "s02b_jira_get_edit_fields": {"items": [
                          {"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL2.3"}]},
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
        assert col["fields"].get("assignee") == {"name": expected}, (ticket_assignee, col["fields"].get("assignee"))


def test_the_derivations_keep_their_order_and_the_note_does_not_use_the_table_assignee():
    names = [d["as"] for d in _steps()["s05_text"]["params"]["derivations"]]
    assert names.index("ticket_person") < names.index("handoff_assignee") < names.index("ticket_note")
    assert names.index("not_sent_who") < names.index("not_sent_comment") < names.index("ticket_note")
    assert names.index("not_sent_comment") < names.index("handoff_team_comment")
    text_expr = _derivation("s05_text", "not_sent_comment")
    assert "Khách hàng báo có nhận được OTP nhưng check log PTT thì không thấy gửi." in text_expr
    assert "not_sent_comment" in _derivation("s05_text", "ticket_note")  # one sentence for the card and for Jira
    assert _steps()["s06_handoff"]["params"]["handoff_inputs"]["team_comment"] == (
        "${s05_text.rows_derived.0.handoff_team_comment?}")
    assert "Nhờ dự án kiểm tra" not in text_expr


def _w1_02_comment(team_comment, written) -> str:
    """W1-02 ``s04e_comment_text`` (its own derivations) for a hand-off ``team_comment`` and the Assignee W1-02 wrote.
    Comment W1-02 đăng lên Jira, chạy biểu thức thật của W1-02."""
    from services.runtime.specs.expr_engine import evaluate
    from services.tests.test_ams_w1_02_conclusion_approval import _steps as w1_steps

    step = w1_steps()["s04e_comment_text"]
    col = {"assignee": written, "assignee_placeholder": step["inputs"]["rows"][0]["assignee_placeholder"],
           "old_body": "Tóm tắt do mô hình viết.\n\nghi chú", "team_comment": team_comment or "", "uc_note": "",
           "nc_text": None, "no_conclusion": None, "existing_comments": []}
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return strip_ams_lead(col["comment_body"])  # #2934: the AMS sheet sentence opens it


@pytest.mark.parametrize(("ticket_assignee", "monitor", "written"), [
    ("DungDV18", "106403", "DungDV18"), ("", "106403", "106403"), ("", "", "VietHQ3")])
def test_the_jira_comment_is_exactly_the_testers_sentence_tagging_the_person_w1_02_assigns(ticket_assignee, monitor,
                                                                                           written):
    """Senior review P1/P2: W1-02 puts its model summary above a plain ticket_note, so not_sent hands W1-02 a
    ``team_comment``: posted verbatim (no summary) with ``{assignee}`` replaced by the Assignee W1-02 actually writes —
    the ticket's Assignee, else the Monitor, else (neither) the PL person, never a name that differs from the field.
    Red when reverted: the comment starts with «Tóm tắt do mô hình viết.».
    Comment Jira đúng câu tester, tag đúng người W1-02 gán, không có đoạn tóm tắt."""
    from services.tests._ams_need_info_w102 import resolve_handoff

    s05 = _s05("not_sent", "TADS", msg_count=0, ticket_assignee=ticket_assignee, monitor=monitor)
    board = {"issue_key": "TADS-68480", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
             "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
             "s00a_jira_get_issue": {"monitor_name": monitor, "updated": "2026-12-01T08:00:00.000+0700"}}
    inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
    assert inputs["team_comment"] == OPENING + "{assignee} kiểm tra."
    assert _w1_02_comment(inputs["team_comment"], written) == OPENING + f"[~{written}] kiểm tra."
    with_window = _s05("not_sent", "TADS", msg_count=0, ticket_assignee="DungDV18", excluded=1)["handoff_team_comment"]
    assert _w1_02_comment(with_window, "DungDV18") == (
        OPENING + "[~DungDV18] kiểm tra. Em đã kiểm tra log gửi tin từ 15:10 đến 19:10 ngày 06/11/2026."
        " Ngoài khoảng thời gian này còn 1 tin khác, em không tính.")


@pytest.mark.parametrize("check_id", ["system_sent", "need_info", "noti_not_received"])
def test_the_other_conclusions_send_no_team_comment_so_w1_02_keeps_their_comment(check_id):
    """Only not_sent changes: the other conclusions hand W1-02 no team_comment (summary + note as before).
    Kết luận khác không gửi team_comment — comment như cũ."""
    out = _s05(check_id, "TADS", msg_count=1 if check_id == "system_sent" else 0)
    assert out["handoff_team_comment"] is None and out["not_sent_who"] == ""
    assert _w1_02_comment(out["handoff_team_comment"], "VietHQ3").startswith("Tóm tắt do mô hình viết.")
