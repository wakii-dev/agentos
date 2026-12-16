"""INC-14.1 consolidates only replies for otherwise valid transfers dated before the order."""

import pytest

from services.tests._ams_need_info_w102 import TRANSITIONS
from services.tests.test_ams_2171_inc141_aegis import PIC_TEXT, WF, _derive as derive_uc, _handoffs, _pic, _w1
from services.tests.test_ams_2121_sr23_gapfix import _steps as uc_steps
from services.tests.test_ams_w1_02_conclusion_approval import _derive, _guard, _resolve, _run_vars
from services.tests.test_s3_w2_inc211 import _derive as derive_row

MISMATCH = "s_transfer_picture_before_the_order_not_paid"
W102_COMMENTS = ("s06b_jira_add_comment", "s06hb_jira_add_comment", "s06kb_jira_add_comment")
W102_UPDATES = ("s06c_jira_update_issue", "s06hc_jira_update_issue", "s06kc_jira_update_issue")
W102_ATTACHMENTS = ("s06a_jira_add_attachment", "s06ha_jira_add_attachment", "s06ka_jira_add_attachment")


def _steps(wf_id):
    return {step["id"]: step for step in _w1(wf_id)["definition"]["steps"]}


def _jira_calls(hand, *, card=None):
    """Resolve the shipped write guards and parameters on an approved W1-02 run and its reply."""
    w102 = _steps("wf_ams_w1_02")
    vars_ = _run_vars(ticket_monitor="39668", **{**hand, **(card or {})})
    evidence_ref = "minio://agentos-artifacts/tenants/long_chau/runs/fixture/sample.png"
    vars_.update({
        "s02a_jira_get_issue": {**vars_["s02a_jira_get_issue"], "created": "2026-12-15T09:00:00.000+0700",
                                "duedate": "2026-12-24", "customfield_10403": "2026-12-15", "priority": "High"},
        "s02b_jira_get_edit_fields": {"items": [
            {"id": "customfield_10530", "allowed_values": [{"id": "1", "value": "PL1.1"}]},
            {"id": "customfield_10403", "schema_type": "date"},
        ]},
        "s02c_team_pic": {"rows_mapped": [{"assignee": "KhiemHT"}]} if hand["assignee_team"] else {},
        "item": {"key": hand["issue_key"], "ref": evidence_ref, "filename": "sample.png"},
        "evidence_ref": None,
        "evidence_files": hand["evidence_files"],
    })
    for sid in ("s02e_transform", "s04e_comment_text"):
        step = w102[sid]
        row = _resolve(step["inputs"]["rows"][0], vars_)
        vars_[sid] = {"rows_derived": [derive_row(step["params"], row)]}
    vars_["s05cz_actor"] = {"rows_derived": [{"posted_dup": False}]}

    def enabled(steps, vars_, ids):
        return {sid: _resolve(steps[sid]["params"], vars_) for sid in ids if _guard(steps[sid]["guard"], vars_)}

    other_writes = enabled(w102, vars_, W102_UPDATES + W102_ATTACHMENTS + TRANSITIONS)
    comment_steps = [sid for sid in W102_COMMENTS if _guard(w102[sid]["guard"], vars_)]
    reply_steps = [w102[sid] for sid in ("s08_reply_handoff", "s08k_reply_handoff")
                   if _guard(w102[sid]["guard"], vars_)]
    reply_body = None
    if reply_steps:
        reply, = reply_steps
        reply_inputs = _resolve(reply["params"]["handoff_inputs"], vars_)
        w104 = _steps("wf_ams_w1_04")
        step = w104["s01b_reply_check"]
        reply_row = _derive(step, _resolve(step["inputs"]["rows"][0], reply_inputs))
        reply_vars = {**reply_inputs, "s01b_reply_check": {"rows_derived": [reply_row]}, "item": vars_["item"]}
        other_writes.update({"reply." + sid: params for sid, params in enabled(
            w104, reply_vars, ("s03b_jira_add_attachment", "s05c_jira_transition", "s06c_jira_transition",
                              "s07c_jira_transition")).items()})
        comments = enabled(w104, reply_vars, ("s04_jira_add_comment",))
        comment_steps.extend(comments)
        reply_body = comments["s04_jira_add_comment"]["comment_body"]
    return other_writes, comment_steps, reply_body


def test_mismatched_transfer_has_one_comment_and_preserves_jira_writes(tmp_path, monkeypatch):
    code, runs = _handoffs(tmp_path, monkeypatch)
    assert code == 0
    hand = runs[MISMATCH][1]
    assert hand["assignee"] == "nv.mau14"
    assert (hand["confirmed"], hand["pl"]) == (False, None)

    for card in (None, {"monitor": "39668", "pl": "PL1.1"}):
        legacy_reply = {**hand, "reply_only": None, "reply_greeting": None}
        old_writes, old_comments, _ = _jira_calls(legacy_reply, card=card)
        writes, comments, body = _jira_calls(hand, card=card)
        assert writes == old_writes
        assert len(old_comments) == 2 and comments == ["s04_jira_add_comment"]
        update, = (write["fields"] for sid, write in writes.items() if sid in W102_UPDATES)
        assert update["assignee"] == {"name": "nv.mau14"} and update["duedate"] == "2026-12-24"
        assert "customfield_10403" not in update
        assert update.get("customfield_10530") == ([{"id": "1"}] if card else None)
        assert body.startswith("Dear anh/chị [~nv.mau14],\n")
        assert body.count("còn thiếu 28000đ") == 1 and "đã thu 0đ / tổng đơn 28000đ" in body
        assert "chưa cho hoàn tất đơn" in body and "trước giờ tạo đơn" in body
        assert "giao dịch thành công của đúng đơn nếu khách đã trả đủ" in body
        assert "shop thu đủ tiền rồi bấm hoàn tất lại nếu khách chưa trả hoặc trả thiếu" in body
        assert "Confirmed" not in body and "TADS-" not in body

    for cid, (_, hand) in runs.items():
        if cid != MISMATCH and hand:
            assert hand["reply_only"] is None and hand["reply_greeting"] is None, cid


@pytest.mark.parametrize(("picture", "reporter", "one_comment"), [
    ({"at": "21:49 - 07/10/2026"}, "119999", True),
    ({"at": "21:49 - 07/10/2026"}, None, True),
    ({"at": "21:49 - 07/10/2026"}, "Display Name", True),
    ({"at": "16:00 - 11/12/2026"}, "119999", False),
    ({"at": ""}, "119999", False),
    ({"at": "21:49 - 07/10/2026", "to": "OTHER COMPANY"}, "119999", False),
    ({"to": ""}, "119999", False),
    ({"amount": ""}, "119999", False),
    ({"amount": "25,000 VND"}, "119999", False),
    ({"text": "Giao dịch không thành công 28,000 VND Long Châu"}, "119999", False),
    ({"text": PIC_TEXT + " Giao dịch đang được xử lý"}, "119999", False),
])
def test_only_preorder_transfer_reaches_single_reply(picture, reporter, one_comment):
    image = _pic(**picture)
    assert image["img_paid"] == 0
    step = uc_steps(WF)["s03d_ticket_text"]
    row = dict.fromkeys(step["inputs"]["rows"][0])
    row.update({k: image[k] for k in ("has_transfer", "mismatch_text", "early_transfer_only")})
    row.update(check_id="not_paid", issue_key="TADS-1", order_code="8662400", reporter_user=reporter,
               amount_text="đã thu 0đ / tổng đơn 28000đ, còn thiếu 28000đ")
    result, = derive_uc(WF, "s03d_ticket_text", [row])
    hand = _resolve(uc_steps(WF)["s03e_handoff"]["params"]["handoff_inputs"], {
        "issue_key": "TADS-1", "issue_type": "Incident", "project_key": "TADS",
        "s00a_jira_get_issue": {"monitor_name": "39668"},
        "s03d_ticket_text": {"rows_derived": [result]},
    })
    legacy = {**hand, "reply_only": None, "reply_greeting": None,
              "reply_action": "Nhờ shop kiểm tra lại giao dịch của khách; nếu khách chưa thanh toán đủ "
                              "thì thu đủ tiền rồi bấm hoàn tất lại."}
    old_writes, old_comments, old_body = _jira_calls(legacy)
    writes, comments, body = _jira_calls(hand)
    assert writes == old_writes
    if one_comment:
        assert comments == ["s04_jira_add_comment"]
        assert "giao dịch thành công của đúng đơn" in body
        if reporter == "119999":
            assert body.startswith("Dear anh/chị [~119999],\n")
        else:
            assert body.startswith("Kết quả: ") and "[~" not in body
    else:
        assert (comments, body) == (old_comments, old_body)
        assert len(comments) == 2
