"""#3312 / #3316 / #3318 (spec ams-w7-pii-review-mail-title R-1..R-10, AD-1..AD-9) — W7 SR-06.1 / 07.1 / 08.1.

* R-1 (#3312): an image is never a template (sheet → typed list); image-only ⇒ template-missing (W1-04).
* R-2..R-5 (#3316): a template with a personal-data column and a non-BOD reporter opens ONE AMS card
  ``ib_pii_review`` (Monitor, ams.approver) with the ticket block + every template column + the AI's
  PII columns grouped by class; the AMS choice (``pii_review`` agree | disagree, a 2-value select,
  missing = agree) drives ``ib_decide.need``; reject stops the run; never auto-approved.
* R-6 (#3318): a multi-line value keeps the lead of the template line holding its placeholder
  (Jira bullets dropped) in the body; the subject is always one line.
* R-8 / R-9 (#3318): the subject is ``[Request - Data - <chain>] Hỗ trợ xuất data <title> - <period>``;
  the model's ``title_part`` / ``period_part`` is taken only when it passes the deterministic check,
  otherwise the deterministic fallback (ticket title cleaned, detected period verbatim).

Real case shapes (PII stripped): TADS-69102 (17-column sheet, «Địa chỉ gửi», «Địa chỉ nhận»),
FADS-54141 (multi-line Jira-bullet rule). Runs the REAL finished steps (derive_column / guards) through
the scripted blackboard of ``test_ams_2613_w7_flow.run``; the model is a fake (good / bad / error).
Offline, no DB, no model. Red when reverted: each block pins one change.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2613_w7_flow import (
    PACKS, WFS, _derive, _pack, _steps, _wf, outcome, run,
)

#: TADS-69102 (run_b20e9ef3f72f4bab on dev): the 17 columns of the attached sheet
VTP = ["Mã vận đơn", "Mã đơn hàng", "Ngày tạo", "Ngày giao hàng", "Mã trạng thái", "Tên trạng thái",
       "Tên NVC", "Người gửi", "Mã shop gửi", "Địa chỉ gửi", "Tên tỉnh/thành gửi", "Tên phường/xã gửi",
       "Tên người nhận", "Địa chỉ nhận", "Tên tỉnh/thành nhận", "Tên phường/xã nhận", "Cước phí"]
SHEET = {"Mẫu template xuất data VTP.xlsx": VTP}
PHO_PHONG, STAFF, BOD = "NV-MOCK-2602", "NV-MOCK-2603", "NV-MOCK-2691"


def _resolve(step: dict, vars_: dict) -> dict:
    from services.runtime.executor import _resolve_value

    return _resolve_value(step["inputs"]["rows"][0], vars_, fail_loud=True)


def _decide_with(wf: str, vars_: dict, review: str | None) -> dict:
    """ib_decide re-run with the AMS choice on the card (the run input the card amends)."""
    v = dict(vars_)
    v.pop("pii_review", None)
    if review is not None:
        v["pii_review"] = review
    step = _steps(wf)["ib_decide"]
    return _derive(step, _resolve(step, v))


def _guard(expr: str, vars_: dict):
    from services.runtime.specs.guard import eval_guard_tristate

    return eval_guard_tristate(expr, vars_)


# ── R-1 (#3312): the image is never a template ─────────────────────────────────
def test_an_image_only_ticket_is_template_missing_and_asks_w1_04():
    v = run(reporter=PHO_PHONG, sheets={}, images={"mau.png": "Mã KH | Họ tên | Số điện thoại"})
    t = v["ib_template"]["rows_derived"][0]
    assert (t["template_source"], t["has_pii"], t["template_missing"]) == ("", 0, 1)
    assert outcome(v) == "template-missing" and v["ib_w104"] == {"handed": True}  # the existing ask


def test_an_image_and_a_typed_list_take_the_list_and_check_pii_on_it():
    desc = "Mục đích: báo cáo (mẫu).\nCác cột gồm như sau:\n- Mã đơn hàng\n- Doanh thu"
    v = run(reporter=PHO_PHONG, sheets={}, images={"mau.png": "Mã KH | Họ tên | Số điện thoại"},
            description=desc)
    t = v["ib_template"]["rows_derived"][0]
    assert t["template_source"] == "description"
    assert t["template_columns"] == ["Mã đơn hàng", "Doanh thu"] and t["has_pii"] == 0
    assert outcome(v) == "card" and t["attachments"] == []  # the image is not attached as template


def test_a_confirm_image_keeps_its_role():
    v = run(reporter=STAFF, images={"cf.png": "Re: xuất data — Đồng ý, A."})
    assert [x["file"] for x in v["ib_template"]["rows_derived"][0]["confirm_images"]] == ["cf.png"]
    assert outcome(v) == "card"


def test_no_image_branch_is_left_in_the_template_step():
    text = json.dumps(_steps("wf_ams_sr_06_1")["ib_template"]["params"], ensure_ascii=False)
    assert "template_images" not in text and "== 'image'" not in text


# ── R-2..R-5 (#3316): the AMS card on the AI verdict ────────────────────────────
def test_tads_69102_opens_the_card_with_every_column_and_the_pii_group():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=PHO_PHONG)
    steps = _steps("wf_ams_sr_08_1")
    assert _guard(steps["ib_pii_review"]["guard"], v) is True
    t = v["ib_template"]["rows_derived"][0]
    assert t["template_columns"] == VTP and len(VTP) == 17
    assert t["pii_groups"] == [{"pii": "địa chỉ cư trú", "columns": ["Địa chỉ gửi", "Địa chỉ nhận"]}]
    text = t["pii_card_text"]
    # AD-3: the ticket block first (key · title, requester, link), then template and PII lines
    lines = text.split("\n")
    assert lines[0] == "TADS-9001 · Xin xuất dữ liệu doanh thu (mẫu)"
    assert lines[1] == "Người yêu cầu: Người Tạo Mẫu"
    assert lines[2].startswith("Template (nguồn: tệp Mẫu template xuất data VTP.xlsx")
    assert "17 cột" in text and ", ".join(VTP) in text
    assert "- địa chỉ cư trú: Địa chỉ gửi, Địa chỉ nhận" in text
    assert "Từ chối phiếu = dừng" in text
    card = steps["ib_pii_review"]
    assert card["payload"]["summary"] == "${ib_template.rows_derived.0.pii_card_text}"
    v["ib_ticket"]["self"] = "https://jira.mock.test/rest/api/2/issue/1"
    t2 = _derive(steps["ib_template"], _resolve(steps["ib_template"], v))
    assert "Link ticket: https://jira.mock.test/browse/TADS-9001" in t2["pii_card_text"].split("\n")[:3]
    assert card["payload"]["title"].startswith("${issue_key} · ")  # ticket block: approval_ticket


@pytest.mark.parametrize("wf", WFS)
def test_the_card_is_the_monitor_s_and_can_never_be_auto_approved(wf):
    from services.runtime.approval_auto_rules import EDITABLE_INPUTS, step_refusal

    card = _steps(wf)["ib_pii_review"]
    assert (card["type"], card["approver_role"], card["approver_from"]) == (
        "approval", "ams.approver", "${monitor?}")
    assert step_refusal(_wf(wf)["definition"], "ib_pii_review") == EDITABLE_INPUTS
    assert card["amend_recheck_guard"] is False and "auto_approve_allowed" not in card
    # the mail card (wf_mail_send) and the old step ids are untouched
    ids = [s["id"] for s in _wf(wf)["definition"]["steps"]]
    for sid in ("ib_facts", "ib_template", "ib_decide", "ib_w104", "ib_mail", "ib_mail_send"):
        assert sid in ids
    assert ids.index("ib_pii_review") < ids.index("ib_decide")
    assert "ib_pii_review" in _steps(wf)["ib_decide"]["depends_on"]


@pytest.mark.parametrize("wf", WFS)
def test_pii_review_is_a_two_value_select_and_the_api_refuses_any_other_value(wf):
    from services.runtime.ai.chat_card_form import _build_field
    from services.runtime.approval_amendments import amendment_problems, editable_inputs

    definition = _wf(wf)["definition"]
    entry, spec = editable_inputs(definition, "ib_pii_review")["pii_review"]
    assert entry["required"] is True and spec.get("handoff_only") is not True
    field = _build_field(spec, params={}, text="", today=__import__("datetime").date(2026, 12, 17))
    assert (field["type"], field["values"], field["value"]) == ("enum", ["agree", "disagree"], "agree")
    ok, bad = amendment_problems(definition, "ib_pii_review", {"pii_review": "disagree"},
                                 current={"pii_review": "agree"})
    assert ok == {"pii_review": ("agree", "disagree")} and bad == {}
    _ok, bad = amendment_problems(definition, "ib_pii_review", {"pii_review": "bod"}, current={})
    assert "pii_review" in bad


def test_agree_goes_the_bod_way():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=PHO_PHONG)
    d = _decide_with("wf_ams_sr_08_1", v, "agree")
    assert (d["need"], d["outcome"]) == ("bod", "confirm-missing")


def test_disagree_goes_the_title_way_and_says_so():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=PHO_PHONG)
    d = _decide_with("wf_ams_sr_08_1", v, "disagree")
    assert (d["need"], d["outcome"]) == ("none-title", "card")
    assert "AMS không đồng ý nhận định dữ liệu cá nhân của AI" in d["confirm_line"]
    staff = _decide_with("wf_ams_sr_08_1", run("wf_ams_sr_08_1", sheets=SHEET, reporter=STAFF),
                         "disagree")
    assert (staff["need"], staff["outcome"]) == ("tbp", "confirm-missing")


def test_a_missing_choice_is_agree():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=PHO_PHONG)
    assert _decide_with("wf_ams_sr_08_1", v, None)["need"] == "bod"
    assert _decide_with("wf_ams_sr_08_1", v, "")["need"] == "bod"


def test_reject_stops_the_run_and_no_mail_leaves():
    from services.runtime.approval_decision import APPROVAL_REJECT, approval_branch

    card = _steps("wf_ams_sr_08_1")["ib_pii_review"]
    assert approval_branch({"status": "rejected"}, has_on_approve=False) == APPROVAL_REJECT
    assert "on_approve" not in card and "on_reject_steps" not in card  # plain stop, as every card


def test_a_bod_reporter_never_gets_the_card():
    v = run("wf_ams_sr_08_1", sheets=SHEET, reporter=BOD)
    assert _guard(_steps("wf_ams_sr_08_1")["ib_pii_review"]["guard"], v) is False
    assert outcome(v) == "card"


def test_no_pii_opens_no_card_and_the_flow_is_unchanged():
    v = run(reporter=PHO_PHONG)
    assert v["ib_template"]["rows_derived"][0]["has_pii"] == 0
    assert _guard(_steps("wf_ams_sr_06_1")["ib_pii_review"]["guard"], v) is False
    d = v["ib_decide"]["rows_derived"][0]
    assert d["outcome"] == "card" and d["confirm_line"].endswith(
        "template không có dữ liệu cá nhân.")


def test_switching_to_disagree_re_runs_decide_but_never_reopens_the_card():
    from services.runtime.approval_amendments import dependent_steps, own_guard

    steps = _wf("wf_ams_sr_08_1")["definition"]["steps"]
    card = next(s for s in steps if s["id"] == "ib_pii_review")
    assert own_guard(card) is None  # amend_recheck_guard false: no re-check, no re-open
    assert dependent_steps(steps, "ib_pii_review", {"pii_review"}) == []  # nothing before it reads it
    assert "${pii_review?}" in json.dumps(_steps("wf_ams_sr_08_1")["ib_decide"]["inputs"])


def test_one_card_per_run_no_reuse_key():
    card = _steps("wf_ams_sr_06_1")["ib_pii_review"]
    assert "item_key" not in json.dumps(card) and "single_card" not in card


# ── R-6 (#3318): multi-line values keep their indentation (body only) ───────────
FADS_54141_RULE = "* Lấy đơn đã giao trong kỳ\n* Loại đơn hủy / đổi trả\n- chỉ shop ICT"
BODY = ("Dear anh Khôi,\n\n- **Rule lấy:**\n    + Thời gian: {export_period}\n    + {export_rule}\n\n"
        "Ticket: {issue_link}\n\nAMS phụ trách: {ams_owner}\n\nEm cảm ơn anh,")


def test_fads_54141_every_rule_line_keeps_the_plus_and_no_jira_star():
    v = run(reporter=PHO_PHONG, export_rule=FADS_54141_RULE, body_template=BODY)
    body = v["ib_mail"]["rows_derived"][0]["body_text"]
    assert ("    + Lấy đơn đã giao trong kỳ\n    + Loại đơn hủy / đổi trả\n    + chỉ shop ICT"
            in body)
    assert "* " not in body
    html = v["ib_mail"]["rows_derived"][0]["mail_body_html"]
    assert html.count("&nbsp;&nbsp;&nbsp;&nbsp;+ ") == 4  # Thời gian + three rule lines


def test_a_single_line_value_is_unchanged_and_the_subject_stays_one_line():
    v = run(reporter=PHO_PHONG, export_rule="Theo cửa hàng, theo tháng", body_template=BODY)
    assert "    + Theo cửa hàng, theo tháng\n\n" in v["ib_mail"]["rows_derived"][0]["body_text"]
    v = run(reporter=PHO_PHONG, export_rule=FADS_54141_RULE,
            body_template=BODY.replace("Dear", "{export_rule} Dear"))
    subject = v["ib_mail"]["rows_derived"][0]["mail_subject"]
    assert "\n" not in subject and "\r" not in subject


# ── R-8 / R-9 (#3318): the subject ─────────────────────────────────────────────
def _title(summary: str, period: str, model: dict | None, purpose: str = "Đối soát",
           created: str = "2026-10-08T09:00:00.000+0700") -> dict:
    step = _steps("wf_ams_sr_06_1")["ib_mail_title"]
    row = {"summary": summary, "purpose": purpose, "purpose_found": "", "period": period,
           "period_found": "", "created": created,
           "model_items": [{"extraction": {"data": model}}] if model is not None else []}
    return _derive(step, row)


@pytest.mark.parametrize("summary,period,model,want", [
    ("[FADS] Xuất data bán hàng qua GrabMart", "29/09 - 07/10/2026",
     {"title_part": "bán hàng qua GrabMart", "period_part": "29/09 - 07/10/2026"},
     ("bán hàng qua GrabMart", "29/09 - 07/10/2026")),
    ("Hỗ trợ xuất data báo cáo CSAT Long Châu", "tháng 11/2026",
     {"title_part": "báo cáo CSAT Long Châu", "period_part": "tháng 11/2026"},
     ("báo cáo CSAT Long Châu", "tháng 11/2026")),
])
def test_the_two_owner_samples(summary, period, model, want):
    r = _title(summary, period, model)
    assert (r["title_part"], r["period_part"]) == want
    assert (r["title_source"], r["period_source"]) == ("model", "model")


@pytest.mark.parametrize("model", [
    {"title_part": "doanh thu Shopee", "period_part": "29/09 - 07/10/2026"},        # invented words
    {"title_part": "Hỗ trợ xuất data bán hàng qua GrabMart", "period_part": "x"},    # repeats the prefix
    {"title_part": "[SR-06.1] bán hàng qua GrabMart", "period_part": "x"},            # tag / code
    {"title_part": "bán hàng qua GrabMart 29/09", "period_part": "x"},               # a date in the title
    {"title_part": "bán hàng\nqua GrabMart", "period_part": "x"},                    # two lines
])
def test_a_bad_title_falls_back_to_the_deterministic_one(model):
    r = _title("[FADS] Xuất data bán hàng qua GrabMart", "29/09 - 07/10/2026", model)
    assert (r["title_part"], r["title_source"]) == ("bán hàng qua GrabMart", "fallback")


@pytest.mark.parametrize("period_part", [
    "29/09 - 08/10/2026",          # a number changed
    "29/09 - 07/10/2025",          # another year
    "từ 29/09 đến 07/10/2026 ạ",   # a word that is not a time word
    "",                             # empty
])
def test_a_bad_period_falls_back_to_the_detected_text(period_part):
    r = _title("Xuất data bán hàng qua GrabMart", "29/09 - 07/10/2026",
               {"title_part": "bán hàng qua GrabMart", "period_part": period_part})
    assert (r["period_part"], r["period_source"]) == ("29/09 - 07/10/2026", "fallback")


def test_the_year_is_added_only_when_it_is_the_ticket_year():
    ok = _title("Xuất data CSAT", "tháng 11", {"title_part": "CSAT", "period_part": "tháng 11/2026"},
                created="2026-12-01T00:00:00.000+0700")
    assert (ok["period_part"], ok["period_source"]) == ("tháng 11/2026", "model")
    other = _title("Xuất data CSAT", "tháng 11", {"title_part": "CSAT", "period_part": "tháng 11/2025"},
                   created="2026-12-01T00:00:00.000+0700")
    assert (other["period_part"], other["period_source"]) == ("tháng 11", "fallback")


def test_no_detected_period_is_never_invented():
    r = _title("Xuất data CSAT", "", {"title_part": "CSAT", "period_part": "tháng 11/2026"})
    assert (r["period_part"], r["period_source"]) == ("", "fallback")


def test_a_model_error_or_no_answer_is_the_deterministic_title():
    for model in (None, {}, {"title_part": None, "period_part": None}):
        r = _title("[AI TEST] SR-08.1 HỖ TRỢ XUẤT DATA CÁC ĐƠN HÀNG VIETTELPOST GIAO CHO KHÁCH",
                   "Tháng 10/2026", model)
        assert r["title_part"] == "các đơn hàng viettelpost giao cho khách"  # tag, code, action, CAPS
        assert (r["period_part"], r["title_source"]) == ("Tháng 10/2026", "fallback")


def test_the_subject_is_the_prefix_title_and_period_in_one_line():
    v = run(reporter=PHO_PHONG)
    steps = _steps("wf_ams_sr_06_1")
    v["ib_ticket"]["summary"] = "[FADS] Xuất data bán hàng qua GrabMart"
    v["ib_mail_title_model"] = {"items": [{"extraction": {"data": {
        "title_part": "bán hàng qua GrabMart", "period_part": "tháng 10/2026"}}}]}
    v["ib_mail_title"] = {"rows_derived": [_derive(steps["ib_mail_title"],
                                                   _resolve(steps["ib_mail_title"], v))]}
    m = _derive(steps["ib_mail"], _resolve(steps["ib_mail"], v))
    assert m["mail_subject"] == "[Request - Data - ICT] Hỗ trợ xuất data bán hàng qua GrabMart - tháng 10/2026"
    assert m["mail_state"] == "ready"
    v.pop("ib_mail_title")  # no title step output (skipped / failed) ⇒ the purpose, never empty
    m = _derive(steps["ib_mail"], _resolve(steps["ib_mail"], v))
    assert m["mail_subject"].startswith("[Request - Data - ICT] Hỗ trợ xuất data Báo cáo doanh thu (mẫu) - ")  # #3339: purpose + detected period


@pytest.mark.parametrize("wf,label", [("wf_ams_sr_06_1", "ICT"), ("wf_ams_sr_07_1", "VAC"),
                                      ("wf_ams_sr_08_1", "THUỐC")])
def test_the_subject_template_of_each_chain(wf, label):
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    row = next(r for r in chains["rows"] if r["use_case"] == {"wf_ams_sr_06_1": "SR-06.1",
                                                               "wf_ams_sr_07_1": "SR-07.1",
                                                               "wf_ams_sr_08_1": "SR-08.1"}[wf])
    assert row["mail_subject_template"] == (
        f"[Request - Data - {label}] Hỗ trợ xuất data {{ticket_title_short}}")  # #3339


@pytest.mark.parametrize("wf", WFS)
def test_the_model_runs_only_on_a_card_outcome_and_the_mail_waits_for_the_title(wf):
    steps = _steps(wf)
    for sid in ("ib_mail_title_model", "ib_mail_title"):
        assert steps[sid]["guard"] == "ib_decide.rows_derived.0.outcome == 'card'", sid
    assert steps["ib_mail_title_model"]["skill_ref"] == {"skill_id": "ams_mail_title_write",
                                                         "version": "1.1.0"}  # #3339
    assert steps["ib_mail_title_model"]["for_each"]["on_item_error"] == "continue"
    assert "ib_mail_title" in steps["ib_mail"]["depends_on"]


def test_the_title_skill_is_an_l0_self_hosted_extractor_with_two_fields():
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    entry = next(e for e in lib["skills"] if e["skill_id"] == "ams_mail_title_write" and e["version"] == "1.1.0")
    assert (entry["version"], entry["delegation_level"], entry["spec"]["skill_type"]) == (
        "1.1.0", "L0", "extractor")
    op = entry["spec"]["operations"][0]
    assert op["kind"] == "extract"  # one gateway: redaction fail-closed, ai_invocations, metrics
    assert [f["name"] for f in op["params"]["fields"]] == ["title_part", "period_part", "subject_rest"]


# ── R-10: other use cases and versions ─────────────────────────────────────────
def test_versions_pass_the_portal_ones_and_the_pack_keeps_its_rai_version():
    assert [_wf(w)["version"] for w in WFS] == ["5.8.0", "4.9.0", "4.9.0"]  # #3342-mail > CI 5.7.0 / 4.8.0; #3339 > dev 5.6.0 / 4.7.0
    assert _pack()["pack_version"] == "1.12.0"


def test_the_mail_body_template_cells_are_untouched_by_the_pack():
    # R-7 / AD-6: the owner moves «AMS phụ trách» under «Ticket» on the Portal (hand-edited cell)
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    for row in chains["rows"]:
        if row["use_case"] != "SR-20.1":
            body = row["mail_body_template"]
            assert body.startswith("Dear anh/chị,") and body.index("AMS phụ trách") < body.index("Ticket")


def test_the_sr_20_1_row_and_the_mail_result_flow_are_unchanged():
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    row = next(r for r in chains["rows"] if r["use_case"] == "SR-20.1")
    assert row["mail_subject_template"] == "[Request - Data - Key phần mềm] Hỗ trợ xuất key phần mềm {summary}"
    assert _wf("wf_ams_sr_data_export_mail_result")["version"] == "3.5.0"  # #3339 comment


# ── #3339: the model writes the whole part after the prefix; no repeated time ──
TADS_69150 = "[AI TEST] SR-08.1 Hỗ trợ export báo cáo CSAT Long Châu tháng 11"


def _rest(summary: str, period: str, model: dict | None) -> tuple[str, str]:
    r = _title(summary, period, model, purpose="Phục vụ báo cáo chất lượng của QA",
               created="2026-12-17T09:00:00.000+0700")
    return r["subject_rest"], r["subject_source"]


@pytest.mark.parametrize("rest,want", [
    ("báo cáo CSAT Long Châu tháng 11/2026", "báo cáo CSAT Long Châu tháng 11/2026"),
    ("export báo cáo CSAT Long Châu - Tháng 11/2026", "báo cáo CSAT Long Châu - Tháng 11/2026"),
])
def test_tads_69150_the_model_rest_is_taken_and_a_leading_action_is_cut(rest, want):
    assert _rest(TADS_69150, "Tháng 11/2026", {"subject_rest": rest}) == (want, "model")


@pytest.mark.parametrize("rest", [
    "báo cáo CSAT Long Châu tháng 11 - Tháng 11/2026",  # the time twice (the TADS-69150 subject)
    "doanh thu Shopee tháng 11/2026",                   # invented words
    "báo cáo CSAT Long Châu tháng 12/2026",             # a number not in the detected time
    "báo cáo CSAT Long Châu",                           # the detected time dropped
    "[SR-08.1] báo cáo CSAT Long Châu tháng 11/2026",   # tag / code
])
def test_a_bad_rest_falls_back_to_title_without_time_plus_period(rest):
    assert _rest(TADS_69150, "Tháng 11/2026", {"subject_rest": rest}) == (
        "báo cáo CSAT Long Châu - Tháng 11/2026", "fallback")


def test_no_model_answer_is_the_title_without_its_time_plus_period():
    assert _rest(TADS_69150, "Tháng 11/2026", None) == (
        "báo cáo CSAT Long Châu - Tháng 11/2026", "fallback")
    assert _rest("Xuất data bán hàng qua GrabMart", "", None) == ("bán hàng qua GrabMart", "fallback")


def test_the_subject_template_has_no_second_period():
    chains = next(t for t in _pack()["tables"] if t["name"] == "ams_data_export_chains")
    for row in chains["rows"]:
        assert "{period_text}" not in row["mail_subject_template"], row["use_case"]


def test_every_title_skill_version_passes_its_contract_trial():
    """#3339: ams_mail_title_write 1.1.0 shipped without a contract case ⇒ the trial fell to
    rule_trial (params ``rules``) and the boot pack sync of library-ams-intake failed on dev."""
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    entries = [e for e in lib["skills"] if e["skill_id"] == "ams_mail_title_write"]
    assert sorted(e["version"] for e in entries) == ["1.0.0", "1.1.0"]
    for e in entries:
        assert trial(mock, e) == gate_signature(e["spec"]), e["version"]
