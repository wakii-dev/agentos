"""SR-13.1 #2762 (2.5.1 → 2.5.2, spec ams-sr-13-1): the not_sent conclusion goes to the person of the masterdata row
(ams_w2_conclusions · SR-13.1 · not_sent = VietHQ3), never to the ticket's current Assignee / the Monitor, and its Jira
comment uses the AMS template sentence (row 6 «Support Request», phase Chuyển dự án, Bước 6) tagging that person.
Offline: the pack's own expressions (column_derive of s05_text, W1-02's s02e_transform), no run, no mock.
Hand-off not_sent theo masterdata (VietHQ3), comment theo câu mẫu AMS."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2172_sr131_pack import _derivation, _s05, _steps

#: The AMS template sentence (row 6, Support Request) with the person tagged.
def _ask(who: str) -> str:
    return f"Nhờ {who} hỗ trợ yêu cầu này giúp AMS ạ."


CHECKED = "Em đã kiểm tra log gửi tin từ 15:10 đến 19:10 ngày 06/11/2026: không thấy tin nào gửi tới số của khách."


def _note(project: str = "TADS", **kw) -> str:
    return _s05("not_sent", project, msg_count=0, **kw)["ticket_note"]


@pytest.mark.parametrize("project", ["TADS", "VADS"])
def test_the_not_sent_comment_is_the_ams_sentence_tagging_the_masterdata_person(project):
    """The table's person (VietHQ3) is tagged whoever holds the ticket now (Assignee / Monitor are ignored).
    Red when reverted: the comment tags the ticket Assignee / Monitor.
    Comment tag người theo masterdata, không theo Assignee hiện tại / Monitor."""
    note = _note(project, ticket_assignee="DungDV18", monitor="106403")
    assert note == CHECKED + " " + _ask("[~VietHQ3]")
    assert "DungDV18" not in note and "106403" not in note
    assert note == _note(project) == _note(project, monitor="106403")


def test_a_message_outside_the_window_keeps_the_dropped_count_before_the_ams_sentence():
    """TADS-68485 (message outside the 2-hour window): what the run looked at + the dropped count, then the template.
    Tin ngoài khung: kết quả kiểm tra + số tin bị loại, rồi câu mẫu."""
    note = _note(excluded=1)
    assert note == (CHECKED + " Ngoài khoảng thời gian này còn 1 tin khác, em không tính. " + _ask("[~VietHQ3]"))
    unchecked = _note(unchecked=2)
    assert unchecked == CHECKED + " Có 2 tin không rõ giờ gửi, em vẫn tính vào. " + _ask("[~VietHQ3]")


def test_the_comment_has_no_workflow_internal_words():
    for note in (_note(excluded=1), _note(monitor="106403"), _note()):
        for bad in ("Tra log PTT", "khung", "(giờ VN)", "PL2.", "Bước", "s0", "đã loại", "{", "[~]", "Hệ thống PTT",
                    "ams_", "check_id", "Nhờ dự án", "Nhờ anh/chị", "Khách hàng báo có nhận được OTP"):
            assert bad not in note, (bad, note)


@pytest.mark.parametrize("project", ["TADS", "VADS"])
def test_the_hand_off_gives_the_ticket_to_the_masterdata_person_never_to_the_monitor(project):
    """What W1-02 is told is the table's person for every ticket (the Assignee the ticket holds, often the Monitor W1
    set, no longer decides); PL / epic are untouched and the Monitor fallback is never requested for not_sent.
    Red when reverted: assignee = the ticket Assignee, or None + assignee_from_monitor.
    Bàn giao W1-02 theo masterdata, không bao giờ rơi về Monitor."""
    for who in ({"ticket_assignee": "DungDV18", "monitor": "106403"}, {"monitor": "106403"}, {}):
        out = _s05("not_sent", project, msg_count=0, **who)
        assert (out["handoff_assignee"], out["handoff_assignee_from_monitor"]) == ("VietHQ3", None), who
        assert out["handoff_pl"] == "PL2.3" and out["handoff_epic"] == ("TADS-2424" if project == "TADS" else None)
        assert out["handoff_to_testing"] is None


def test_a_row_without_a_person_hands_nobody_over_and_never_falls_back_to_the_monitor():
    """Masterdata gives no person (an unknown project / a blanked row): no assignee, no Monitor fallback — W1-02 then
    uses its own PL table and the comment names «bên dự án» instead of inventing a name.
    Dòng bảng không có người: không bàn giao người nào, không rơi về Monitor."""
    from services.tests.test_ams_2172_sr131_pack import _derive_step

    out, = _derive_step("s05_text", [{
        "check_id": "not_sent", "pl_row": "PL2.3", "assignee_row": "", "epic_row": "", "msg_count": 0,
        "window_label": "x", "lines": "", "sources": "", "need_text": "", "reply_result_row": "", "reply_cause_row": "",
        "channels": "", "failed_count": 0, "reporter_user": "nv.mau13", "ticket_assignee": "DungDV18",
        "excluded_count": 0, "unchecked_count": 0, "window_text": "từ 15:10 đến 19:10 ngày 06/11/2026", "burst_note": ""}])
    assert (out["handoff_assignee"], out["handoff_assignee_from_monitor"]) == (None, None)
    assert out["ticket_note"] == CHECKED + " " + _ask("bên dự án")


def test_w1_02_writes_the_masterdata_person_and_the_jira_comment_tags_them():
    """Boundary SR-13.1 s06_handoff → WF-W1-02 (offline, W1-02's own expressions) for TADS not_sent: W1-02 writes
    VietHQ3 whatever the ticket holds; PL2.3 + epic TADS-2424 as before.
    Ranh giới SR-13.1 → W1-02: Assignee ghi = VietHQ3 theo masterdata."""
    from services.runtime.specs.expr_engine import evaluate
    from services.tests._ams_need_info_w102 import resolve_handoff
    from services.tests.test_ams_w1_02_conclusion_approval import _resolve, _run_vars, _steps as w1_steps, _tables

    for ticket_assignee in ("DungDV18", ""):
        s05 = _s05("not_sent", "TADS", msg_count=0, ticket_assignee=ticket_assignee, monitor="106403")
        board = {"issue_key": "TADS-9204", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
                 "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
                 "s00a_jira_get_issue": {"monitor_name": "106403", "updated": "2026-12-01T08:00:00.000+0700"}}
        inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
        assert inputs["assignee"] == "VietHQ3" and not inputs["assignee_from_monitor"]
        assert inputs["ticket_note"].endswith(_ask("[~VietHQ3]"))
        vars_ = _run_vars(ticket_monitor="106403", **{k: v for k, v in inputs.items() if k != "issue_key"})
        pl_rows = [r for r in _tables()["ams_assignee_by_pl"] if (r["project"], r["pl"]) == ("TADS", "PL2.3")]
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
        assert col["fields"].get("assignee") == {"name": "VietHQ3"}, (ticket_assignee, col["fields"].get("assignee"))


def test_the_derivations_keep_their_order_and_the_note_uses_the_masterdata_assignee():
    names = [d["as"] for d in _steps()["s05_text"]["params"]["derivations"]]
    assert "ticket_person" not in names  # the ticket's Assignee / Monitor no longer decide anything
    assert names.index("handoff_assignee") < names.index("assignee_tag") < names.index("not_sent_who")
    assert names.index("not_sent_who") < names.index("not_sent_comment") < names.index("ticket_note")
    assert names.index("not_sent_comment") < names.index("handoff_team_comment")
    assert "ticket_assignee" not in _derivation("s05_text", "handoff_assignee")
    assert "monitor_name" not in str(_steps()["s05_text"]["inputs"])
    assert "Nhờ {assignee} hỗ trợ yêu cầu này giúp AMS ạ." in _derivation("s05_text", "not_sent_comment")
    assert "not_sent_comment" in _derivation("s05_text", "ticket_note")  # one sentence for the card and for Jira
    assert _steps()["s06_handoff"]["params"]["handoff_inputs"]["team_comment"] == (
        "${s05_text.rows_derived.0.handoff_team_comment?}")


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
    return col["comment_body"]


def test_the_jira_comment_is_exactly_the_ams_sentence_tagging_the_person_w1_02_assigns():
    """Senior review P1/P2 (2.5.1) kept: W1-02 puts its model summary above a plain ticket_note, so not_sent hands W1-02 a
    ``team_comment``: posted verbatim (no summary) with ``{assignee}`` replaced by the Assignee W1-02 actually writes.
    Red when reverted: the comment starts with «Tóm tắt do mô hình viết.».
    Comment Jira đúng câu mẫu AMS, tag đúng người W1-02 gán."""
    from services.tests._ams_need_info_w102 import resolve_handoff

    s05 = _s05("not_sent", "TADS", msg_count=0, ticket_assignee="DungDV18", monitor="106403")
    board = {"issue_key": "TADS-68544", "issue_type": "Support Request", "project_key": "TADS", "run_id": "run_x",
             "s05_text": {"rows_derived": [s05]}, "s05h_evidence": {"report": {"ref": "minio://x/y.png"}},
             "s00a_jira_get_issue": {"monitor_name": "106403", "updated": "2026-12-01T08:00:00.000+0700"}}
    inputs = resolve_handoff(_steps()["s06_handoff"]["params"]["handoff_inputs"], board)
    assert inputs["team_comment"] == CHECKED + " " + _ask("{assignee}")
    assert _w1_02_comment(inputs["team_comment"], "VietHQ3") == CHECKED + " " + _ask("[~VietHQ3]")
    with_window = _s05("not_sent", "TADS", msg_count=0, excluded=1)["handoff_team_comment"]
    assert _w1_02_comment(with_window, "VietHQ3") == (
        CHECKED + " Ngoài khoảng thời gian này còn 1 tin khác, em không tính. " + _ask("[~VietHQ3]"))


@pytest.mark.parametrize("check_id", ["system_sent", "need_info", "noti_not_received"])
def test_the_other_conclusions_send_no_team_comment_so_w1_02_keeps_their_comment(check_id):
    """Only not_sent changes: the other conclusions hand W1-02 no team_comment (summary + note as before).
    Kết luận khác không gửi team_comment — comment như cũ."""
    out = _s05(check_id, "TADS", msg_count=1 if check_id == "system_sent" else 0)
    assert out["handoff_team_comment"] is None and out["not_sent_who"] == ""
    assert _w1_02_comment(out["handoff_team_comment"], "VietHQ3").startswith("Tóm tắt do mô hình viết.")


@pytest.mark.parametrize(("use_case", "who", "sentence"), [
    ("SR-13.1", "[~VietHQ3]", "Nhờ [~VietHQ3] hỗ trợ yêu cầu này giúp AMS ạ."),
    # INC-26.01 (tester 10/12): the person is tagged at the head of the comment, the sentence says «anh/chị»
    # INC-26.01: người được tag ở đầu comment, câu mẫu nói «anh/chị»
    ("INC-26.01", "[~67442]", "Nhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ.")])
def test_the_transfer_sentence_follows_the_ams_template_of_the_ticket_type(use_case, who, sentence):
    """Phase Chuyển dự án (Bước 6): Support Request ⇒ template row 6, Incident (INC-26.01) ⇒ template row 5, tagging the
    masterdata person. Mẫu 5 / 6 theo loại ticket."""
    from services.tests.test_ams_2172_sr131_pack import _derive_step

    person = who.strip("[~]")
    out, = _derive_step("s05_text", [{
        "check_id": "noti_not_received", "pl_row": "PL2.3", "assignee_row": person, "epic_row": "", "msg_count": 0,
        "window_label": "x", "lines": "", "sources": "", "need_text": "", "reply_result_row": "", "reply_cause_row": "",
        "channels": "", "failed_count": 0, "reporter_user": "nv.mau13", "ticket_assignee": "", "excluded_count": 0,
        "unchecked_count": 0, "window_text": "", "burst_note": "", "use_case": use_case}])
    assert out["ticket_note"] == "Khách báo không nhận được thông báo trên app. " + sentence
    # SR-13.1 tags inside the sentence, INC-26.01 at the head via W1-02 {assignee} / Vị trí tag theo use case
    assert out["handoff_team_comment"] == (
        ("{assignee} " + out["ticket_note"]) if use_case == "INC-26.01" else None)
