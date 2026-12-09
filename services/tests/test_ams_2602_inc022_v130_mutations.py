"""RED mutation proofs for wf_ams_inc_02_2 1.3.0 (#2602, spec ams-inc-02-2-aegis).

Every test deliberately mutates one invariant of the shipped W4 pack and asserts
that the corresponding guard/oracle catches it (fails RED with AssertionError).
"""
from __future__ import annotations

import copy

import pytest

from services.tests.test_ams_2602_inc022_v130_no_error import (
    CONCL,
    STEPS,
    _base_s02e_row,
    _base_s03d_row,
    _eval_guard,
    _eval_w102_chain,
    _eval_w104,
    _exec_derive,
    _fe_attr,
    _pim_attr,
    _resolve_s03f,
    _valid_issue,
)


def test_red_mutation_01_need_input_to_testing_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "handoff_reply_to_testing":
            d["expr"] = "True if col['check_id'] in ['spec_match', 'need_input'] else False"
    out = _exec_derive(mut, _base_s03d_row(CONCL, check_id="need_input"))
    with pytest.raises(AssertionError):
        assert out["handoff_reply_to_testing"] is False


def test_red_mutation_02_spec_mismatch_reply_only_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "handoff_reply_only":
            d["expr"] = "True"
    out = _exec_derive(mut, _base_s03d_row(CONCL, check_id="spec_mismatch"))
    with pytest.raises(AssertionError):
        assert out["handoff_reply_only"] is False


def test_red_mutation_03_missing_skip_narrative_must_fail():
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_mismatch"))
    hi_ok = _resolve_s03f(s03d)
    assert hi_ok["skip_narrative"] is True
    res_ok = _eval_w102_chain(hi_ok, s02a_issue=_valid_issue())
    assert res_ok["guards"]["s04_narrative"] is False and res_ok["guards"]["s04k_conclusion_narrative"] is False
    # Mutation: drop skip_narrative on spec_mismatch -> real W1-02 s04_narrative would run LLM!
    hi_mut = {k: v for k, v in hi_ok.items() if k != "skip_narrative"}
    res_mut = _eval_w102_chain(hi_mut, s02a_issue=_valid_issue())
    with pytest.raises(AssertionError):
        assert res_mut["guards"]["s04_narrative"] is False


def test_red_mutation_04_second_w104_handoff_on_spec_match_must_fail():
    old_guard = "s03a_detect.decisions.0.check_id in ['need_input', 'need_media', 'product_unresolved', 'spec_match', 'lookup_error']"
    vars_m = {"s03a_detect": {"decisions": [{"check_id": "spec_match"}]}}
    g1 = _eval_guard(old_guard, vars_m)
    g2 = _eval_guard(STEPS["s03f_handoff"]["guard"], vars_m)
    with pytest.raises(AssertionError):
        assert not (g1 and g2)


def test_red_mutation_05_web_evidence_mentions_app_or_pim_missing_must_fail():
    mut = copy.deepcopy(STEPS["s02e_spec_compare"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "evidence_conclusion":
            d["expr"] = "'Thông số trên trang (web / ảnh App) lệch PIM portal hoặc PIM chưa có giá trị — gán PL ICT2.1'"
    out = _exec_derive(mut, _base_s02e_row(
        channel="web",
        fe_item={"skuCode": "00905860", "groups": [{"groupName": "Lưu trữ", "attributes": [_fe_attr("ssd", "Dung lượng SSD", "512")]}]},
        sku_item={"sku": "00905860", "attributeValues": [_pim_attr("ssd", "Dung lượng SSD", "512", "1", "GB")]},
    ))
    with pytest.raises(AssertionError):
        assert "App" not in out["evidence_conclusion"] and "PIM chưa có giá trị" not in out["evidence_conclusion"]


def test_red_mutation_06_unbounded_ticket_note_loses_conclusion_at_w102_4000_cap():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "body_budget":
            d["expr"] = "99999"
    mis_lines = [f"|Thông số lệch {i}|{'A'*100}|{'B'*100}|Web khác PIM|" for i in range(30)]
    out = _exec_derive(mut, _base_s03d_row(
        CONCL, check_id="spec_mismatch", n_compared=30, n_mismatch=30, n_ok=0, table_lines=mis_lines,
        summary_line="Đã đối chiếu 30 thông số: 0 khớp, 30 lệch.",
    ))
    w102 = _eval_w102_chain(
        {"issue_key": "FADS-1", "project_key": "FADS", "monitor": "70480", "pl": "ICT2.1", "ticket_note": out["ticket_note"]},
        s02a_issue=_valid_issue(key="FADS-1"),
    )
    with pytest.raises(AssertionError):
        assert "Kết luận:" in w102["s04e"]["comment_body"]


def test_red_mutation_07_dropping_pl_classify_only_assigns_doannt19_and_confirm():
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_match"))
    res = _eval_w102_chain(
        {
            "issue_key": "FADS-52876", "project_key": "FADS", "monitor": "70480",
            "pl": "ICT2.1", "pl_classify_only": False,
            "reply_only": True, "reply_to_testing": True,
            "reply_text": s03d["reply_text"], "reply_result": s03d["reply_result"],
            "reply_cause": s03d["reply_cause"], "reply_action": s03d["reply_action"],
            "reply_greeting": s03d["reply_greeting"], "skip_narrative": True,
        },
        s02a_issue=_valid_issue(),
    )
    with pytest.raises(AssertionError):
        assert res["final_fields"].get("assignee") != {"name": "DoanNT19"}
        assert res["guards"]["s07ka_confirm"] is False


def test_red_mutation_08_spec_match_without_reply_body_leaks_nguyen_nhan():
    s03d = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_match"))
    w104 = _eval_w104({
        "issue_key": "FADS-52876", "result": s03d["reply_result"], "cause": s03d["reply_cause"],
        "requester_action": s03d["reply_action"], "greeting": s03d["reply_greeting"],
        "keep_status": False, "reply_body": "",
    })
    with pytest.raises(AssertionError):
        assert "Nguyên nhân:" not in w104["reply_text"]


def test_red_mutation_09_unstripped_requester_markup_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "rep_s":
            d["expr"] = "cell_text(col['reported_summary'])[:500]"
    out = _exec_derive(mut, _base_s03d_row(
        CONCL, check_id="spec_match", reported_summary="RAM [~DoanNT19] | {code}boom{code}",
    ))
    with pytest.raises(AssertionError):
        assert "[~DoanNT19]" not in out["reply_text"] and "|" not in out["reply_text"] and "{" not in out["reply_text"]


def test_red_mutation_10_dropping_reopen_reminder_normal_match_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "reply_action":
            d["expr"] = "'Anh/chị làm mới trang sản phẩm rồi kiểm tra lại; nếu vẫn sai, chụp lại màn hình kèm link và mã SKU vào ticket.'"
    out = _exec_derive(mut, _base_s03d_row(CONCL, check_id="spec_match"))
    with pytest.raises(AssertionError):
        assert "mở lại ticket" in out["reply_text"]


def test_red_mutation_11_dropping_reopen_reminder_all_named_empty_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "reply_action":
            d["expr"] = "'Nếu sản phẩm cần bổ sung thông số này trên trang, anh/chị cập nhật dữ liệu trên PIM portal.'"
    out = _exec_derive(mut, _base_s03d_row(
        CONCL, check_id="spec_match", evidence_ref="", n_compared=0, n_ok=0, n_both_empty_named=1,
        both_empty_named_text="Cổng Thunderbolt",
    ))
    with pytest.raises(AssertionError):
        assert "mở lại ticket" in out["reply_text"]


def test_red_mutation_12_all_named_empty_not_moving_to_testing_must_fail():
    mut = copy.deepcopy(STEPS["s03d_ticket_note"]["params"])
    for d in mut["derivations"]:
        if d["as"] == "handoff_reply_to_testing":
            d["expr"] = "True if (col['is_spec_match'] and not col['all_named_empty']) else False"
    out = _exec_derive(mut, _base_s03d_row(
        CONCL, check_id="spec_match", evidence_ref="", n_compared=0, n_ok=0, n_both_empty_named=1,
        both_empty_named_text="Cổng Thunderbolt",
    ))
    with pytest.raises(AssertionError):
        assert out["handoff_reply_to_testing"] is True


def test_red_mutation_13_internal_jira_status_in_reopen_reminder_caught_by_w104():
    for bad_status in ("8. Re-Open", "3. Testing"):
        bad_body = (
            "Dear anh/chị [~toaind1],\n"
            "Kết quả: Thông số SKU 00907960 trên trang Web khớp dữ liệu PIM portal.\n"
            f"Nếu vẫn sai, chuyển từ {bad_status} để kiểm tra lại."
        )
        w104 = _eval_w104({"issue_key": "FADS-1", "reply_body": bad_body, "keep_status": False})
        with pytest.raises(AssertionError):
            assert w104["ready"] == 1 and w104["leaks"] == []


def test_red_mutation_14_posted_dup_attachment_invariants():
    s03d_mis = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(
        CONCL, check_id="spec_mismatch", n_compared=2, n_ok=1, n_mismatch=1,
        table_lines=["|Dung lượng SSD|512 GB|512|Web thiếu đơn vị|"],
        summary_line="Đã đối chiếu 2 thông số: 1 khớp, 1 lệch.",
    ))
    hi_mis = _resolve_s03f(s03d_mis, issue_key="FADS-52875", run_id="run_222")
    # #2934: the comment W1-02 posts = the AMS sheet sentence + the note; a manual full copy of it
    first = _eval_w102_chain(hi_mis, s02a_issue=_valid_issue(key="FADS-52875"))
    res_mis = _eval_w102_chain(hi_mis, s02a_issue=_valid_issue(
        key="FADS-52875", comments=[{"id": "c1", "body": first["s04e"]["base_body"]}]
    ))
    assert res_mis["s05cz"]["posted_dup"] is True
    assert res_mis["guards"]["s06ka_attach"] is False and res_mis["guards"]["s06kb_comment"] is False

    old_s06ka_guard = "(evidence_ref or evidence_files) and s02h_ticket_state.rows_derived.0.conclusion_lane"
    mut_attach = _eval_guard(old_s06ka_guard, {
        "evidence_ref": hi_mis["evidence_ref"], "evidence_files": None,
        "s02h_ticket_state": {"rows_derived": [res_mis["s02h"]]},
    })
    with pytest.raises(AssertionError):
        assert mut_attach is False

    s03d_m = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_match"))
    hi_m = _resolve_s03f(s03d_m, run_id="run_333")
    bare_uc = "Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái ticket."
    res_bare = _eval_w102_chain(hi_m, s02a_issue=_valid_issue(comments=[{"id": "c1", "body": bare_uc}]))
    assert res_bare["s05cz"]["posted_dup"] is False and res_bare["guards"]["s06ka_attach"] is True

    # #2774: the Jira comment is the ticket note; #2934: preceded by the AMS sheet sentence
    full_copy = _eval_w102_chain(hi_m, s02a_issue=_valid_issue())["s04e"]["base_body"]
    res_3b = _eval_w102_chain(hi_m, s02a_issue=_valid_issue(comments=[{"id": "c1", "body": full_copy}]))
    assert res_3b["s05cz"]["posted_dup"] is True and res_3b["guards"]["s06ka_attach"] is False
    assert res_3b["guards"]["s08k_reply_handoff"] is True
    with pytest.raises(AssertionError):
        assert ("ảnh đính kèm" not in s03d_m["reply_text"]) or res_3b["guards"]["s06ka_attach"] is True


def test_red_mutation_15_empty_ticket_note_reintroduces_generic_body_key_collision():
    s03d_m = _exec_derive(STEPS["s03d_ticket_note"]["params"], _base_s03d_row(CONCL, check_id="spec_match"))
    hi_mut = _resolve_s03f(s03d_m, run_id="run_444")
    hi_mut["ticket_note"] = ""
    bare_uc = "Kết luận không cần chuyển đội dự án: giao AMS (Monitor) theo dõi, giữ nguyên trạng thái ticket."
    res_mut = _eval_w102_chain(hi_mut, s02a_issue=_valid_issue(comments=[{"id": "c1", "body": bare_uc}]))
    # #2774 (TADS-68366): the generic note is no longer appended, so an empty ticket note leaves an
    # empty body (no body key) — it can no longer collide with a bare note comment.
    assert res_mut["s04e"]["comment_body"] == "" and res_mut["s04e"]["body_key"] == ""
    assert res_mut["s05cz"]["posted_dup"] is False
