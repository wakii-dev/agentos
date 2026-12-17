"""#2497 (spec ams-sr-04-2 bản 5) — SR-04.2 writes ONE requester comment, in the sentences B chose.

* W1-01 1.66.0: table ``ams_ask_styles`` (SR-04.2 = ``dear`` only) ⇒ «Dear anh/chị
  [~reporter], <ask>.»; every other use case keeps the old body byte-for-byte.
* W1-02: ``reply_text`` alone is enough to hand W1-04; ``reply_only`` drops the W1-02 proposal
  comment (narrative + s06b / s06kb / s06hb), nothing else.
* W1-04 1.13.0: ``reply_body`` is written as-is (still screened for Jira status names).
* wf_ams_sr_04_2 2.3.0: B1–B4 sentences, B5 (rejected) no comment, B6–B9 no comment ⇒ degraded
  with a review code (tab «Cần xử lý»), B2 gets a current-state evidence image.
Offline: packs + derive_column + the run_terminal rule; no DB."""
from __future__ import annotations

import pytest

from services.tests.test_ams_2465_sr042 import W5, WF, _derive, _steps, _table

W1 = "ams-w1-ticket-coordination.json"
R = "[~31184]"


# ── W1-01 ask body ────────────────────────────────────────────────────────
def _ask(style: str, asks: list[str]) -> str:
    uc = "SR-04.2" if style == "dear" else "SR-10.1"
    return _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": [{"ask": a} for a in asks], "present": [0] * len(asks), "reasons": ["r"],
        "missing_hit": 1, "styles": _table("ams_ask_styles")["rows"], "use_case": uc,
        "reporter_name": "31184",
        "mention": R + " ", "key": "TADS-1", "route_note": ""})["ask_body"]


def test_sr_04_2_asks_start_with_dear_and_other_use_cases_keep_the_old_body():
    assert _table("ams_ask_styles")["rows"] == [
        {"use_case": "SR-04.2", "ask_style": "dear"},
        {"use_case": "SR-18.1", "ask_style": "dear_info"},  # #2824, #2922
        {"use_case": "SR-22.1", "ask_style": "dear_ams"},
        {"use_case": "SR-22.2", "ask_style": "dear_basis"},  # #2798
    ]
    sr181 = next(r["ask"] for r in _table("ams_required_fields")["rows"] if r["use_case"] == "SR-18.1" and r["field"] == "image")
    body = _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": [{"ask": sr181}], "present": [0], "reasons": ["r"], "missing_hit": 1,
        "styles": _table("ams_ask_styles")["rows"], "use_case": "SR-18.1", "reporter_name": "31184",
        "mention": R + " ", "key": "VADS-1", "route_note": ""})["ask_body"]
    assert body == (f"Dear anh/chị {R}, nhờ anh/chị cung cấp thêm hình ảnh mã khách trên RSA và mã TCQG cho yêu cầu này "
                    "trước khi thực hiện trên hệ thống ạ.")  # #2922 sheet AMS v02
    a3 = next(r["ask"] for r in _table("ams_required_fields")["rows"]
              if r["use_case"] == "SR-04.2" and r["field"] == "confirmation_approved")
    assert _ask("dear", [a3]) == (f"Dear anh/chị {R}, nhờ Trưởng bộ phận CSKH xác nhận bằng cách "
                                  "comment trực tiếp trên ticket.")
    sr221_user = next(r for r in _table("ams_required_fields")["rows"]
                      if r["use_case"] == "SR-22.1" and r["field"] == "user")
    assert sr221_user["ask"] == "User thao tác, ví dụ User: baobtg"
    sr221 = _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": [sr221_user], "present": [0], "reasons": ["r"],
        "missing_hit": 1, "styles": _table("ams_ask_styles")["rows"], "use_case": "SR-22.1",
        "reporter_name": "31184", "mention": R + " ", "key": "TADS-68078", "route_note": ""})
    assert sr221["ask_body"] == (
        f"Dear {R}, AMS đã tiếp nhận ticket TADS-68078.\n"
        "Để xử lý tiếp, nhờ anh/chị bổ sung thêm thông tin User thao tác, ví dụ User: baobtg")
    assert sr221["ask_reporter"] == ""
    assert sr221["reask_after_reply"] == 1
    assert _ask("", ["thiếu X"]) == (f"{R} AMS đã tiếp nhận ticket TADS-1. Để xử lý tiếp, nhờ "
                                     "anh/chị bổ sung/làm rõ: thiếu X.")
    steps = _steps(W1, "wf_ams_w1_01")
    assert steps["s05a_ask_text"]["inputs"]["rows"][0]["body"] == \
        "${s03b_ask_reasons.rows_derived.0.ask_body}"
    assert steps["s05a_ask_text"]["inputs"]["rows"][0]["reask_after_reply"] == \
        "${s03b_ask_reasons.rows_derived.0.reask_after_reply || 0}"


def test_sr_22_1_reasks_after_invalid_user_comment_but_never_loops_without_reply():
    import asyncio
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    from services.tests._pack_step_params import effective_steps

    s05a = next(s for s in effective_steps(list(_steps(W1, "wf_ams_w1_01").values())) if s["id"] == "s05a_ask_text")

    def run_s05a(row: dict) -> dict:
        out = asyncio.run(derive_column.execute(s05a["params"], pd.DataFrame([row]), OpContext(expr=ExprEngine())))
        return out.iloc[0].to_dict()

    ask_body = f"Dear {R}, AMS đã tiếp nhận ticket TADS-68133. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: Mã inside / Acc name; mong muốn."
    # First ask: no comments yet -> posted_before=0
    c0 = run_s05a({
        "key": "TADS-68133", "comments": [], "body": ask_body,
        "ticket_monitor_email": "m@x", "reporter_name": "", "reask_after_reply": 1})
    assert c0["posted_before"] == 0
    # Next scan with no user reply: latest comment is bot's own ask -> posted_before=1 (no spam)
    c1 = run_s05a({
        "key": "TADS-68133",
        "comments": [{"body": ask_body, "created": "2026-12-03T10:00:00+0700"}],
        "body": ask_body, "ticket_monitor_email": "m@x", "reporter_name": "", "reask_after_reply": 1})
    assert c1["posted_before"] == 1
    # User replies with invalid format ("66096") after bot's ask -> posted_before=0 -> re-asks!
    c2 = run_s05a({
        "key": "TADS-68133",
        "comments": [
            {"body": ask_body, "created": "2026-12-03T10:00:00+0700"},
            {"body": "66096", "created": "2026-12-03T10:05:00+0700"},
        ],
        "body": ask_body, "ticket_monitor_email": "m@x", "reporter_name": "", "reask_after_reply": 1})
    assert c2["posted_before"] == 0
    # After bot re-asks, latest comment is bot's ask again -> posted_before=1 (stops cleanly)
    c3 = run_s05a({
        "key": "TADS-68133",
        "comments": [
            {"body": ask_body, "created": "2026-12-03T10:00:00+0700"},
            {"body": "66096", "created": "2026-12-03T10:05:00+0700"},
            {"body": ask_body, "created": "2026-12-03T10:08:00+0700"},
        ],
        "body": ask_body, "ticket_monitor_email": "m@x", "reporter_name": "", "reask_after_reply": 1})
    assert c3["posted_before"] == 1
    # Other use cases (reask_after_reply=0) keep R-8: same text never posted twice even after reply
    other = run_s05a({
        "key": "TADS-68133",
        "comments": [
            {"body": ask_body, "created": "2026-12-03T10:00:00+0700"},
            {"body": "66096", "created": "2026-12-03T10:05:00+0700"},
        ],
        "body": ask_body, "ticket_monitor_email": "m@x", "reporter_name": "", "reask_after_reply": 0})
    assert other["posted_before"] == 1


def test_w1_01_sr_22_1_order_mismatch_between_summary_and_description():
    """TADS-68143: W1-01 blocks SR-22.1 when Summary and Description carry different 23-digit order codes
    and emits the exact mismatch message tagging the reporter."""
    rv = _derive(W1, "wf_ams_w1_01", "s03r_required_values", {
        "rules": [], "initial_present": [], "provided": {}, "text": "", "ticket_raw": "",
        "summary": "[AI TEST] SR-22.1 Check log thao tác của user trên đơn 80006523641796138406526",
        "description": "Mã đơn 80006523641796138406525.\nMô tả hành động: tạo đơn.",
        "use_case": "SR-22.1"})
    assert rv["order_mismatch"] == 1 and rv["missing_text"] != ""
    ask = _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
        "rules": [], "present": [], "reasons": ["r"], "missing_hit": 1,
        "styles": _table("ams_ask_styles")["rows"], "use_case": "SR-22.1",
        "reporter_name": "baobtg", "mention": "[~baobtg] ", "key": "TADS-68143",
        "route_note": "", "order_mismatch": rv["order_mismatch"]})
    assert ask["ask_body"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề và Description , nhờ anh/ chị kiểm tra lại")
    # Matching codes -> no mismatch
    ok = _derive(W1, "wf_ams_w1_01", "s03r_required_values", {
        "rules": [], "initial_present": [], "provided": {}, "text": "", "ticket_raw": "",
        "summary": "[AI TEST] SR-22.1 Check log đơn 80006523641796138406525",
        "description": "Mã đơn 80006523641796138406525.",
        "use_case": "SR-22.1"})
    assert ok["order_mismatch"] == 0 and ok["missing_text"] == ""


def test_the_sr_04_2_consent_ask_does_not_satisfy_its_own_pattern():
    import re

    from services.runtime.specs.expr_text import _fold_text

    rows = {r["field"]: r for r in _table("ams_required_fields")["rows"]
            if r["use_case"] == "SR-04.2"}
    assert not re.search(rows["customer_consent"]["pattern"],
                         _fold_text(_ask("dear", [rows["customer_consent"]["ask"]])))


# ── W1-04 reply_body ──────────────────────────────────────────────────────
def _w104(**over) -> dict:
    row = {"issue_key": "T", "result": "", "cause": "", "requester_action": "",
           "keep_status": "true", "greeting": "", "reply_body": "", **over}
    return _derive(W1, "wf_ams_w1_04", "s01b_reply_check", row)


def test_w1_04_writes_the_prepared_sentence_as_is():
    got = _w104(reply_body=f"Dear anh/chị {R}, xong.")
    assert (got["ready"], got["reply_text"]) == (1, f"Dear anh/chị {R}, xong.")


def test_w1_04_without_reply_body_is_unchanged():
    got = _w104(result="R", cause="C", greeting=R)
    assert got["reply_text"] == f"{R}\nKết quả: R\nNguyên nhân: C"
    assert _w104()["ready"] == 0


def test_w1_04_still_blocks_a_jira_status_name_in_the_prepared_sentence():
    assert _w104(reply_body="Dear anh/chị, ticket chuyển 3. Testing.")["ready"] == 0


# ── W1-02 reply_only ──────────────────────────────────────────────────────
def test_w1_02_reply_only_drops_only_the_proposal_comment():
    steps = _steps(W1, "wf_ams_w1_02")
    for sid in ("s04_narrative", "s04k_conclusion_narrative", "s06b_jira_add_comment",
                "s06kb_jira_add_comment", "s06hb_jira_add_comment"):
        # #2589: the three comment writes also skip a conclusion already on the ticket
        g = steps[sid]["guard"]
        for dup in (" and not s04e_comment_text.rows_derived.0.dup_comment", " and not s05cz_actor.rows_derived.0.posted_dup"):
            g = g[:-len(dup)].removesuffix(")") if g.endswith(dup) else g  # #2589
        assert g.endswith(
            " and not (reply_only and s00_run_inputs.rows_derived.0.reply_ready)"), sid
    for sid in ("s06ka_jira_add_attachment", "s06kc_jira_update_issue", "s08k_reply_handoff"):
        assert "reply_only" not in steps[sid].get("guard", ""), sid
    assert steps["s08k_reply_handoff"]["params"]["handoff_inputs"]["reply_body"] == \
        "${s04e_comment_text.rows_derived.0.reply_body || reply_text?}"  # #3344


def test_w1_02_reply_text_alone_is_a_ready_reply():
    got = _derive(W1, "wf_ams_w1_02", "s00_run_inputs", {
        **{k: "" for k in _steps(W1, "wf_ams_w1_02")["s00_run_inputs"]["inputs"]["rows"][0]},
        "issue_key": "T", "handoff_parent": "run_1", "reply_text": "Dear anh/chị, xong.",
        "pl_hold_cfg": []})
    assert (got["reply_run"], got["reply_missing"], got["reply_ready"]) == (True, "", True)


# ── SR-04.2 sentences ─────────────────────────────────────────────────────
def _text(outcome: str, **over) -> dict:
    row = {"issue_key": "TADS-1", "outcome": outcome, "family_line": "Tài khoản gia đình F1",
           "note_text": "TADS-1: x", "phone_ok": 1, "has_monitor": 1, "ticket_unread": 0,
           "who": R, "monitor_name": "70480", "members": 3, "evidence_ref": None,
           "evidence_filename": "a.png", "evidence_ref_now": None,
           "evidence_filename_now": "b.png", **over}
    return _derive(W5, WF, "s06_ticket_text", row)


@pytest.mark.parametrize("outcome,over,want", [
    ("done", {"evidence_ref": "s3://x"},
     f"Dear anh/chị {R}, AMS đã huỷ tài khoản gia đình của khách (3 thành viên), trạng thái hiện "
     "tại: Inactive. Ảnh trước / sau khi huỷ đính kèm ticket."),
    ("already_inactive", {"evidence_ref_now": "s3://y"},
     f"Dear anh/chị {R}, tài khoản gia đình của khách (3 thành viên) đã ở trạng thái Inactive từ "
     "trước, không cần huỷ thêm. Ảnh trạng thái hiện tại đính kèm ticket."),
    ("no_customer", {},
     f"Dear anh/chị {R}, không tìm thấy khách hàng theo số điện thoại trên ticket nên chưa huỷ "
     "tài khoản gia đình. Nhờ anh/chị kiểm tra lại số điện thoại và update mô tả ticket giúp em."),
    ("no_family", {},
     f"Dear anh/chị {R}, số điện thoại khách hàng trên ticket hiện không thuộc tài khoản gia "
     "đình nào nên không có gì để huỷ. Nhờ anh/chị kiểm tra lại số điện thoại và cập nhật số "
     "điện thoại trên ticket giúp em."),  # #2695: R-10, «mô tả» dropped (was #2653)
])
def test_b1_to_b4_are_the_chosen_sentences_through_w1_02(outcome, over, want):
    got = _text(outcome, **over)
    assert (got["reply_text"], got["to_w102"], got["attention"]) == (want, 1, 0)
    a = _steps(W5, WF)["s07a_handoff_w102"]["params"]["handoff_inputs"]
    assert a["reply_only"] is True and a["reply_text"].endswith("reply_text}")


def test_b1_without_an_image_says_nothing_about_an_image():
    assert "Ảnh" not in _text("done")["reply_text"]


@pytest.mark.parametrize("outcome,over", [
    ("write_failed", {}), ("not_inactive", {}), ("read_failed", {}),
    ("read_failed", {"ticket_unread": 1, "phone_ok": 0}), ("missing_info", {"has_monitor": 0}),
])
def test_b6_to_b9_write_no_comment_and_need_a_person(outcome, over):
    got = _text(outcome, **over)
    assert (got["to_w102"], got["requester_ask"], got["attention"]) == (0, 0, 1)


def test_b5_a_rejected_card_writes_nothing_and_needs_no_one():
    got = _derive(W5, WF, "s04b_result", {
        "state": "active", "family_id": "F1", "family_name": "", "before": "ACTIVE", "members": 2,
        "write_status": "", "write_after": "", "after": "ACTIVE", "issue_key": "T",
        "note_text": "T: x", "actor": "m", "approval": "rejected"})
    assert got["outcome"] == "rejected"
    t = _text("rejected")
    assert (t["to_w102"], t["requester_ask"], t["attention"], t["reply_text"]) == (0, 0, 0, "")


def test_the_degrade_cases_carry_review_codes_and_only_attention_degrades():
    b = _steps(W5, WF)["s07b_handoff_w104"]
    dws = b["degrade_when_skipped"]
    assert dws["unless"] == "s06_ticket_text.rows_derived.0.attention == 0"
    assert [c["review"] for c in dws["cases"]] == ["write_failed", "not_inactive", "read_failed",
                                                   "no_monitor"]
    assert b["guard"] == "s06_ticket_text.rows_derived.0.requester_ask == 1"


def test_b2_gets_a_current_state_image():
    steps = _steps(W5, WF)
    s = steps["s05b_evidence_now"]
    assert s["guard"] == "s04b_result.rows_derived.0.outcome == 'already_inactive'"
    assert s["params"]["columns"] == ["Thông tin", "Hiện tại (đọc lúc kiểm tra)"]
    got = _derive(W5, WF, "s04b_result", {
        "state": "already_inactive", "family_id": "F1", "family_name": "G", "before": "INACTIVE",
        "members": 3, "write_status": "", "write_after": "", "after": "", "issue_key": "T",
        "note_text": "T: x", "actor": "m", "approval": ""})
    job = got["evidence_now"][0]
    assert [r["v"] for r in job["rows"]] == ["F1", "G", "INACTIVE", "3"]
    assert _text("already_inactive", evidence_ref_now="s3://y")["evidence_files"] == [
        {"ref": "s3://y", "filename": "b.png"}]


# ── B1 / B2 move the ticket to 3. Testing (B 2026-11-26) ─────────────────
@pytest.mark.parametrize("outcome,want", [("done", True), ("already_inactive", True), ("no_customer", False),
                                          ("no_family", False)])
def test_b1_and_b2_ask_w1_04_to_move_to_testing(outcome, want):
    assert _text(outcome)["to_testing"] is want  # #2508: boolean, W1-02 declares it so
    hi = _steps(W5, WF)["s07a_handoff_w102"]["params"]["handoff_inputs"]
    assert hi["reply_to_testing"] == "${s06_ticket_text.rows_derived.0.to_testing}"


@pytest.mark.parametrize("flag,keep", [("1", False), ("True", False), ("", True), ("0", True)])
def test_w1_02_keeps_the_status_unless_reply_to_testing(flag, keep):
    steps = _steps(W1, "wf_ams_w1_02")
    row = {k: "" for k in steps["s00_run_inputs"]["inputs"]["rows"][0]}
    got = _derive(W1, "wf_ams_w1_02", "s00_run_inputs", {
        **row, "issue_key": "T", "handoff_parent": "run_1", "reply_text": "x",
        "pl_hold_cfg": [], "reply_to_testing": flag})
    assert got["reply_keep_status"] is keep
    for sid in ("s08_reply_handoff", "s08k_reply_handoff"):
        assert steps[sid]["params"]["handoff_inputs"]["keep_status"] == \
            "${s00_run_inputs.rows_derived.0.reply_keep_status}"


def test_2508_the_testing_flag_passes_w1_02_input_check():
    """TADS-67682 run_8076d79de65741b1: 1/0 ⇒ HandoffInputInvalid at W1-02."""
    from services.runtime.triggers.targets import check_declared_inputs

    w2 = next(w for w in __import__("json").loads(
        (__import__("pathlib").Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed"
         / "packs" / W1).read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")
    flag = _text("done")["to_testing"]
    required = {d["name"]: (d.get("values") or ["x"])[0] for d in w2["definition"]["inputs"]
                if d.get("required")}
    check_declared_inputs(w2["definition"], {**required, "reply_only": True,
                                             "reply_to_testing": flag})


# ── #2512: fields at the conclusion only; one name after «Dear» ───────────
def test_2512_the_scan_only_attaches_the_monitor_and_the_conclusion_writes_pl_epic():
    row = next(r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] == "SR-04.2")
    assert (row["monitor_only"], row["pl"], row["epic"]) == (True, "FP", "TADS-59033")
    hi = _steps(W5, WF)["s07a_handoff_w102"]["params"]["handoff_inputs"]
    assert (hi["pl"], hi["epic"]) == (row["pl"], row["epic"])
    assert "assignee" not in hi  # set once by the first (monitor_only) pass: Assignee = Monitor


def test_2512_dear_style_hands_no_reporter_to_the_ask_skill_so_the_name_is_not_doubled():
    def ask(uc, mention):
        return _derive(W1, "wf_ams_w1_01", "s03b_ask_reasons", {
            "rules": [{"ask": "nhờ X"}], "present": [0], "reasons": ["r"], "missing_hit": 1,
            "styles": _table("ams_ask_styles")["rows"], "use_case": uc, "mention": mention,
            "key": "T", "route_note": "", "reporter_name": "71176"})
    got = ask("SR-04.2", "[~71176] ")
    assert (got["ask_body"], got["ask_reporter"]) == ("Dear anh/chị [~71176], nhờ X.", "")
    assert ask("SR-04.2", "")["ask_body"] == "Dear anh/chị [~71176], nhờ X."
    assert ask("SR-10.1", "[~71176] ")["ask_reporter"] == "71176"
    s05a = _steps(W1, "wf_ams_w1_01")["s05a_ask_text"]["inputs"]["rows"][0]
    assert s05a["reporter_name"] == "${s03b_ask_reasons.rows_derived.0.ask_reporter || ''}"
