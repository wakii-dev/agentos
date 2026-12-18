"""#3342 (VADS-35842 / VADS-35851): a required field the deterministic rules of W1-01 report
MISSING is looked up by the self-hosted model, like the mail-reply verdict of #3149: rules
FIRST; for the rows of ams_required_fields that declare ``model_find = '1'`` and are still
missing, ``ams_required_value_find`` gets the field label + the person's text on the ticket
(summary + description + human comments; AgentOS comments dropped; Jira markup stripped) and
answers ``found`` + a verbatim ``quote``. ``s03f_required_find_verdict`` accepts a field only
when the quote really occurs in that text (folded, whitespace and ``*`` ignored) and — for a
text row with a pattern — the pattern matches the folded quote; the value is then the QUOTE.
Anything else (no quote, invented quote, model error / skipped) leaves the field missing and
the ask exactly as before. The export_rule ask is just «thiếu rule lấy data».

Runs the REAL finished W1-01 steps (helpers of test_ams_3259) offline; the model is a fake.
Red when reverted: each test pins one part of the change.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_3259_export_rule_template import (
    ASK_BOT, L_ASK, LIST, PACKS, PERIOD, T_R1, _c, _lib, _step, _steps, _tables, _w1,
)

SKILL, SV = "ams_required_value_find", "1.0.0"
UCS = ("SR-06.1", "SR-07.1", "SR-08.1")
PURPOSE_35851 = "MKT có nhu cầu phân tích hiệu quả ra đơn của chương trình workshop."
DESC_35851 = (f"{{*}}Tóm tắt tình hình{{*}}: {PURPOSE_35851}\n"
              "Thông qua danh sách khách quay số may mắn, MKT muốn biết đơn phát sinh.\n"
              f"{LIST}\n\n{PERIOD}")
RULE_35842 = "Nhờ hệ thống hỗ trợ lấy giúp em serial đã sử dụng của mã ưu đãi bên dưới."
DESC_35842 = (f"Mục đích: đối soát mã ưu đãi\n{PERIOD}\n{RULE_35842}\n"
              "{color:#1d2939}UDMAU0001{color}\n{color:#1d2939}UDMAU0002{color}\n"
              "Cột cần xuất:\n- Mã ưu đãi\n- Serial")


def _labels(uc: str = "SR-06.1") -> dict[str, str]:
    return {r["field"]: r["label"] for r in _tables()["ams_required_fields"] if r["use_case"] == uc}


def _run(uc: str = "SR-06.1", *, description: str = "", comments=None, model=None,
         ledger=None, detected: dict | None = None) -> dict:
    """W1-01 s03r_required → s03f_* → s03b_ask_reasons. ``model`` = the fake extractor:
    a dict field → answer dict | ``"error"`` (that item failed); None ⇒ the step is skipped."""
    comments = comments or []
    issue = {"key": "VADS-1", "summary": "[AI TEST] Xuất data", "description": description,
             "comments": comments, "attachments": [], "reporter_name": "nv.mau3342",
             "monitor_email": "monitor@mock.example", "updated": "2026-12-17T10:00:00.000+0700"}
    v: dict = {"ticket": {"key": "VADS-1"}, "s01a_jira_get_issue": issue,
               "s07a_project_key": {"rows_derived": [{"use_case": uc}]},
               "s02_detect": {"extraction": {"data": detected or {}}},
               "s03r_required_agent_comments": {"rows": ledger or []},
               "s08k_confirm_gate": {"rows_derived": [{}]},
               "s03g_order_guard": {"rows_derived": [{}]},
               "s03i_req_classify": {"rows_derived": [{}]},
               "s08c_confirm_facts": {"rows_derived": [{}]},
               "s03x_export_model": {"skipped": True}}
    v["s03l_line_values"] = {"rows_derived": [{"required": [
        r for r in _tables()["ams_required_fields"] if r["use_case"] == uc]}]}
    v["s03x_export_check"] = {"rows_derived": [_step("s03x_export_check", v)]}
    v["s03x_export_verdict"] = {"rows_derived": [_step("s03x_export_verdict", v)]}
    v["s03r_required"] = {"rows_derived": [_step("s03r_required", v)]}
    v["s03r_required_values"] = {"rows_derived": [_step("s03r_required_values", v)]}
    v["s03f_required_find"] = {"rows_derived": [_step("s03f_required_find", v)]}
    items = v["s03f_required_find"]["rows_derived"][0]["find_items"]
    v["calls"] = [it["text"] for it in items] if model is not None else []
    if not items or model is None:
        v["s03f_required_find_model"] = {"skipped": True}
    else:
        v["s03f_required_find_model"] = {"items": [
            None if model.get(it["field"]) == "error" else
            {"extraction": {"data": model.get(it["field"]) or {"found": "unclear", "quote": None},
                            "evidence": {}}} for it in items]}
    v["s03f_required_find_verdict"] = {"rows_derived": [_step("s03f_required_find_verdict", v)]}
    missing = _verdict(v)["missing_text"]
    v["s03_evaluator"] = {"verdict": {"reasons": ["thiếu"] if missing else [],
                                      "by_check": {"missing_fields": 1 if missing else 0}}}
    v["s03b_ask_reasons"] = {"rows_derived": [_step("s03b_ask_reasons", v)]}
    return v


def _verdict(v: dict) -> dict:
    return v["s03f_required_find_verdict"]["rows_derived"][0]


def _ask(v: dict) -> str:
    return v["s03b_ask_reasons"]["rows_derived"][0]["ask_text"]


def _yes(quote: str) -> dict:
    return {"found": "yes", "quote": quote}


# ── real cases ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("uc", UCS)
def test_vads_35851_purpose_in_markup_is_found_and_the_quote_is_the_value(uc):
    before = _run(uc, description=DESC_35851)
    assert before["s03r_required_values"]["rows_derived"][0]["missing_text"] == \
        _labels(uc)["export_purpose"]  # the rules alone miss it (as on CI)
    v = _run(uc, description=DESC_35851, model={"export_purpose": _yes(PURPOSE_35851)})
    assert "Tóm tắt tình hình" in v["calls"][0] and "{*}" not in v["calls"][0]
    assert v["calls"][0].startswith(f"Thông tin cần tìm: {_labels(uc)['export_purpose']}")
    assert _verdict(v)["values"] == {"export_purpose": PURPOSE_35851}
    assert _verdict(v)["missing_text"] == ""
    assert _ask(v) == ""
    assert PURPOSE_35851 in _verdict(v)["model_note"]


def test_vads_35851_answer_in_a_human_comment_is_found():
    reply = _c(T_R1, PURPOSE_35851, "nv.mau3342")
    v = _run(description=f"{LIST}\n\n{PERIOD}", comments=[ASK_BOT, reply],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}],
             model={"export_purpose": _yes(PURPOSE_35851)})
    assert "AMS đã tiếp nhận" not in v["calls"][0]  # the bot's own comment is never a source
    assert _verdict(v)["missing_text"] == ""


@pytest.mark.parametrize("uc", UCS)
def test_vads_35842_rule_written_as_a_sentence_is_found(uc):
    before = _run(uc, description=DESC_35842, detected={"export_purpose": "đối soát"})
    assert _labels(uc)["export_rule"] in before["s03r_required_values"]["rows_derived"][0][
        "missing_text"]
    v = _run(uc, description=DESC_35842, detected={"export_purpose": "đối soát"}, model={"export_rule": _yes(RULE_35842)})
    assert "{color" not in v["calls"][0] and "UDMAU0001" in v["calls"][0]
    assert _verdict(v)["values"] == {"export_rule": RULE_35842}
    assert _verdict(v)["missing_text"] == ""
    assert "rule" not in _ask(v)


# ── deterministic acceptance ─────────────────────────────────────────────────────

@pytest.mark.parametrize("answer", [
    _yes("MKT cần phân tích hiệu quả chương trình workshop năm nay."),  # paraphrase, not in text
    {"found": "unclear", "quote": None},
    _yes(""),
    {"found": "unclear", "quote": PURPOSE_35851},  # a quote without yes
    "error",
])
def test_a_quote_not_in_the_text_unclear_or_error_keeps_the_same_ask(answer):
    base = _run(description=DESC_35851)
    v = _run(description=DESC_35851, model={"export_purpose": answer})
    assert _verdict(v)["values"] == {}
    assert _verdict(v)["missing_text"] == _labels()["export_purpose"]
    assert _ask(v) == _ask(base) and "thiếu mục đích xuất dữ liệu" in _ask(v)


def test_a_quote_that_is_only_in_a_bot_comment_is_refused():
    bot = _c(T_R1, f"Mục đích: {PURPOSE_35851}", "ams.bot")
    v = _run(description=f"{LIST}\n\n{PERIOD}", comments=[bot],
             ledger=[{"created": "2026-12-15T03:00:00.000000Z", "id": "1", "unresolved": 0}],
             model={"export_purpose": _yes(PURPOSE_35851)})
    assert PURPOSE_35851 not in v["calls"][0]
    assert _verdict(v)["missing_text"] == _labels()["export_purpose"]


def test_a_period_quote_must_match_the_row_pattern():
    desc = f"Mục đích: đối soát\n{LIST}\nThời điểm: sau đợt khuyến mãi vừa rồi"
    bad = _run(description=desc, detected={"export_purpose": "đối soát"}, model={"export_period": _yes("sau đợt khuyến mãi vừa rồi")})
    assert _verdict(bad)["missing_text"] == _labels()["export_period"]
    desc2 = f"Mục đích: đối soát\n{LIST}\nLấy dữ liệu tháng 11"
    ok = _run(description=desc2, detected={"export_purpose": "đối soát"}, model={"export_period": _yes("Lấy dữ liệu tháng 11")})
    assert _verdict(ok)["missing_text"] == ""


def test_all_fields_found_by_rules_means_no_model_item():
    v = _run(description=f"{LIST}\n\n{PERIOD}", detected={"export_purpose": "đánh giá"},
             model={"export_purpose": _yes("x")})
    assert v["s03f_required_find"]["rows_derived"][0]["find_items"] == []
    assert v["calls"] == []
    assert _steps()["s03f_required_find_model"]["guard"] == "find_doc and find_doc.text"
    assert _verdict(v)["missing_text"] == "" and _ask(v) == ""


def test_rows_without_model_find_are_never_sent():
    v = _run("INC-01.1", description="Đơn lỗi", model={})
    assert v["s03f_required_find"]["rows_derived"][0]["find_items"] == []
    rows = _tables()["ams_required_fields"]
    on = sorted((r["use_case"], r["field"]) for r in rows if r["model_find"] == "1")
    assert on == sorted((uc, f) for uc in UCS
                        for f in ("export_purpose", "export_period", "export_rule"))


# ── wiring, ask text, versions ───────────────────────────────────────────────────

def test_downstream_reads_the_merged_verdict():
    st = _steps()
    assert st["s03_evaluator"]["inputs"]["facts"][0]["missing_fields"].startswith(
        "${s03f_required_find_verdict.rows_derived.0.missing_text")
    assert st["s03b_ask_reasons"]["inputs"]["rows"][0]["present"].startswith(
        "${s03f_required_find_verdict.rows_derived.0.present")
    m = st["s03f_required_find_model"]
    assert m["skill_ref"] == {"skill_id": SKILL, "version": SV}
    assert (m["for_each"]["on_item_error"], m["for_each"]["over"]) == (
        "continue", "${s03f_required_find.rows_derived.0.find_items}")
    h = st["s07c_action"]["params"]["handoff_inputs"]
    assert "s03f_required_find_verdict.rows_derived.0.values.export_purpose" in h["export_purpose"]


@pytest.mark.parametrize("uc", UCS)
def test_the_export_rule_ask_is_only_that_it_is_missing(uc):
    row = next(r for r in _tables()["ams_required_fields"]
               if (r["use_case"], r["field"]) == (uc, "export_rule"))
    assert row["ask"] == "thiếu rule lấy data"
    v = _run(uc, description=DESC_35842, detected={"export_purpose": "đối soát"})
    assert "thiếu rule lấy data" in _ask(v) and "ghi theo từng cột" not in _ask(v)


def test_versions():
    wf = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    assert wf["version"] == "1.171.0"
    auth = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == "1.171.0"
    assert next(t for t in _w1()["tables"]
                if t["name"] == "ams_required_fields")["version"] == "1.61.0"
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    assert lib["pack_version"] == "1.25.0"


def test_the_extractor_is_two_fixed_fields_like_reply_approval_classify():
    skill = _lib(SKILL, SV)
    assert (skill["spec"]["skill_type"], skill["delegation_level"]) == ("extractor", "L0")
    (op,) = skill["spec"]["operations"]
    assert op["kind"] == "extract"
    fields = {f["name"]: f for f in op["params"]["fields"]}
    assert fields["found"]["options"] == ["yes", "unclear"] and fields["quote"]["type"] == "string"


def test_every_find_skill_version_passes_its_contract_trial():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))
    entries = [e for e in lib["skills"] if e["skill_id"] == SKILL]
    assert [e["version"] for e in entries] == [SV]
    for e in entries:
        assert trial(mock, e) == gate_signature(e["spec"]), e["version"]
