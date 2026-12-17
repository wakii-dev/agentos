"""#3259 (spec ams-export-rule-template-detect R-1..R-5, AD-1..AD-6): W1-01 accepts the «rule lấy
data» written per column and a template typed in the ticket (description or a person's comment) or
attached as a file (never an image), for SR-06.1 / 07.1 / 08.1 — the rows of ams_required_fields
with source column_rule / column_template, nothing per use case in the steps.

Real cases (dev EKS, PII stripped — reporter / names are placeholders): FADS-53967 (list in the
description), FADS-53965 (list + period in two comments after the ask), FADS-53951 (list in a
comment after the ask; today silent). The model step is a fake: a quote found in the ticket ⇒ ok,
an invented one / an error ⇒ still missing.

Runs the REAL W1-01 steps (s03x_export_check → s03x_export_model → s03x_export_verdict →
s03r_required → s03r_required_values → s03b_ask_reasons → ams_requester_ask_text 1.3.0) and the
REAL W7 ib_template step. Offline, no DB, no model. Red when reverted: each block pins one change.
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-ams-intake.json"
UCS = ("SR-06.1", "SR-07.1", "SR-08.1")
CHECK = "ams_ticket_required_check"
CLAUSE = "AMS đã nhận phản hồi nhưng thông tin chưa hợp lệ."
REPORTER = "nv.mau3259"

LIST = ("hỗ trợ cung cấp thông tin theo các chỉ số như sau:\n"
        " * Mã sản phẩm: sku được mua theo chương trình suất mua đặc quyền\n"
        " * Tên sản phẩm: theo sku\n"
        " * Mã đơn hàng RSA: mã đơn hàng có sku được mua theo chương trình suất mua đặc quyền\n"
        " * Ngày cập nhật doanh thu\n"
        " * Doanh số thực: theo sku")
PERIOD = "Thời gian cần xuất: 20/12 (data đến hết 25/12)"
INTRO = ("Dear anh/chị,\nĐể đánh giá hiệu quả chương trình Suất mua đặc quyền, nhờ AMS ")
PURPOSE = "Mục đích: đánh giá hiệu quả chương trình"
COLUMNS = ["Mã sản phẩm", "Tên sản phẩm", "Mã đơn hàng RSA", "Ngày cập nhật doanh thu",
           "Doanh số thực"]
XLSX = {"filename": "mau.xlsx",
        "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
PNG = {"filename": "mau.png", "mime_type": "image/png"}
T_ASK, T_R1, T_R2 = ("2026-12-15T09:00:00.000+0700", "2026-12-15T10:00:00.000+0700",
                     "2026-12-15T10:05:00.000+0700")
L_ASK = "2026-12-15T02:00:00.000000Z"  # T_ASK in UTC (the ledger's shape)


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _w1() -> dict:
    return _load(W1)


def _steps() -> dict[str, dict]:
    wf = next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _tables() -> dict[str, list]:
    return {t["name"]: t["rows"] for t in _w1()["tables"]}


def _lib(skill_id: str, version: str) -> dict:
    return next(e for e in _load(LIB)["skills"]
                if (e["skill_id"], e["version"]) == (skill_id, version))


def _skill(entry: dict, row: dict) -> dict:
    out = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(entry, {}), {"rows": pd.DataFrame([row])}, extra={"run_id": "t", "step_id": "t"}))
    return out.outputs["rows_derived"].to_dict("records")[0]


def _step(sid: str, vars_: dict) -> dict:
    """One W1-01 step on its inputs resolved like the executor (tables bound by name)."""
    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    from services.runtime.workforce_seed.data_flow import bind_tables

    step = _steps()[sid]
    row = _resolve_value(bind_tables(step["inputs"], _tables())["rows"][0], vars_)
    ref = step["skill_ref"]
    if ref["skill_id"] != "column_derive":
        return _skill(_lib(ref["skill_id"], ref["version"]), row)
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _c(created: str, body: str, who: str = REPORTER) -> dict:
    return {"author": who, "author_name": who, "created": created, "body": body}


ASK_BOT = _c(T_ASK, f"[~{REPORTER}] AMS đã tiếp nhận ticket FADS-1. Để xử lý tiếp, nhờ anh/chị "
             "bổ sung/làm rõ: thiếu thời gian cần xuất; thiếu rule lấy data; thiếu template file "
             "hoặc ảnh.", "ams.bot")


def _run(uc: str = "SR-06.1", *, description: str = "", comments=None, attachments=None,
         model=None, ledger=None, detected_rule: str | None = None) -> dict:
    """W1-01 from the export pre-check to the ask text. ``model`` = the fake extractor's
    answer: a dict of fields, ``"error"`` (the item failed), or None (step skipped)."""
    comments = comments or []
    issue = {"key": "FADS-1", "summary": "[AI TEST] Xuất data suất mua đặc quyền",
             "description": description, "comments": comments, "attachments": attachments or [],
             "reporter_name": REPORTER, "monitor_email": "monitor@mock.example",
             "updated": max([T_ASK] + [c["created"] for c in comments])}
    v: dict = {"ticket": {"key": "FADS-1"}, "s01a_jira_get_issue": issue,
               "s07a_project_key": {"rows_derived": [{"use_case": uc}]},
               "s02_detect": {"extraction": {"data": {"export_purpose": "đánh giá",
                                                      "export_rule": detected_rule}}},
               "s03r_required_agent_comments": {"rows": ledger or []},
               "s08k_confirm_gate": {"rows_derived": [{}]},
               "s03g_order_guard": {"rows_derived": [{}]},
               "s03i_req_classify": {"rows_derived": [{}]},
               "s08c_confirm_facts": {"rows_derived": [{}]},
               "s05r_reread_comments": {"comments": comments},
               "s05l_comment_history": {"rows_derived": [{}]}}
    v["s03l_line_values"] = {"rows_derived": [{"required": [
        r for r in _tables()["ams_required_fields"] if r["use_case"] == uc]}]}
    v["s03x_export_check"] = {"rows_derived": [_step("s03x_export_check", v)]}
    items = v["s03x_export_check"]["rows_derived"][0]["model_items"]
    if not items or model is None:
        v["s03x_export_model"] = {"skipped": True}
    else:
        v["s03x_export_model"] = {"items": [None] if model == "error" else [
            {"extraction": {"data": model, "evidence": {}}}]}
    v["s03x_export_verdict"] = {"rows_derived": [_step("s03x_export_verdict", v)]}
    v["s03r_required"] = {"rows_derived": [_step("s03r_required", v)]}
    v["s05l_comment_history"] = {"rows_derived": [
        {"_excluded_indexes": v["s03r_required"]["rows_derived"][0]["_excluded_indexes"]}]}
    v["s03r_required_values"] = {"rows_derived": [_step("s03r_required_values", v)]}
    missing = v["s03r_required_values"]["rows_derived"][0]["missing_text"]
    v["s03_evaluator"] = {"verdict": {"reasons": ["thiếu"] if missing else [],
                                      "by_check": {"missing_fields": 1 if missing else 0}}}
    v["s03b_ask_reasons"] = {"rows_derived": [_step("s03b_ask_reasons", v)]}
    v["s05a_ask_text"] = {"rows_derived": [_step("s05a_ask_text", v)]}
    return v


def _missing(v: dict) -> str:
    return v["s03r_required_values"]["rows_derived"][0]["missing_text"]


def _labels(uc: str = "SR-06.1") -> dict[str, str]:
    return {r["field"]: r["label"] for r in _tables()["ams_required_fields"] if r["use_case"] == uc}


# ── data, pins, versions (AD-1, AD-6) ────────────────────────────────────────────

def test_only_the_three_export_rows_use_the_new_sources():
    rows = _tables()["ams_required_fields"]
    new = [(r["use_case"], r["field"], r["source"]) for r in rows
           if r["source"] in ("column_rule", "column_template")]
    assert sorted(new) == sorted([(uc, f, s) for uc in UCS for f, s in
                                  (("export_rule", "column_rule"),
                                   ("export_template", "column_template"))])
    assert not [r for r in rows if r["use_case"] in UCS and r["source"] == "template_attachment"]
    words = _tables()["ams_data_export_template_words"]
    assert [r["kind"] for r in words].count("column-rule-word") == 1


def test_w1_pins_1_7_0_and_other_packs_keep_their_pins():
    st = _steps()
    for sid in ("s03l_comment_history", "s03r_required", "s05l_comment_history",
                "s03x_export_check"):
        assert st[sid]["skill_ref"] == {"skill_id": CHECK, "version": "1.7.0"}, sid
    assert st["s03x_export_model"]["skill_ref"] == {"skill_id": "ams_export_spec_classify",
                                                    "version": "1.0.0"}
    for name in ("ams-w2-order-payment-investigation", "ams-w5-customer-vaccination-data",
                 "ams-w6-access-config-admin"):
        for wf in _load(PACKS / f"{name}.json")["workflows"]:
            for s in wf["definition"]["steps"]:
                ref = s.get("skill_ref") or {}
                assert not (ref.get("skill_id") == CHECK and ref.get("version") == "1.7.0"), \
                    (name, wf["id"], s["id"])


def test_pack_versions_of_w1_and_w7_are_unchanged():
    """AD-6: no new RAI signature — only workflow / table / skill versions move."""
    assert _w1()["pack_version"] == "0.1.1"
    assert _load(PACKS / "ams-w7-data-export.json")["pack_version"] == "1.11.0"


def test_1_6_0_is_unchanged_and_1_7_0_equals_it_for_every_other_source():
    import hashlib
    six = json.dumps(_lib(CHECK, "1.6.0"), ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(six.encode()).hexdigest()[:12] == SIX_DIGEST
    rows = [r for r in _tables()["ams_required_fields"] if r["use_case"] not in UCS]
    for uc in sorted({r["use_case"] for r in rows})[:25]:
        row = {"use_case": uc, "required": rows, "summary": "x",
               "description": f"{LIST}\nMã đơn 12345678901234567890123", "comments": [],
               "attachments": [PNG], "provided": {}, "agent_comment_times": []}
        a, b = _skill(_lib(CHECK, "1.6.0"), copy.deepcopy(row)), \
            _skill(_lib(CHECK, "1.7.0"), copy.deepcopy(row))
        for col in ("present", "missing_list", "complete", "invalid_sources", "image_link_only"):
            assert a[col] == b[col], (uc, col)


SIX_DIGEST = "2b8933b97bbb"  # 1.6.0 as on origin/ci


# ── R-1 rule per column ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("uc", UCS)
def test_r1_fads_53967_list_in_the_description_is_complete(uc):
    v = _run(uc, description=f"{INTRO}{LIST}\n\n{PERIOD}\n{PURPOSE}")
    assert _missing(v) == ""
    assert v["s03r_required_values"]["rows_derived"][0]["description_columns"] == COLUMNS
    assert v["s03x_export_check"]["rows_derived"][0]["model_items"] == []  # no model call


def test_r1_one_condition_column_plus_one_column_is_a_rule():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\n- Tên người: chỉ lấy tên bắt đầu bằng A\n- Tuổi")
    assert _missing(v) == ""


def test_r1_column_names_only_is_a_template_without_rule():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\n- Mã sản phẩm\n- Tên sản phẩm\n- Doanh số")
    assert _missing(v) == _labels()["export_rule"]


# ── R-2 template typed or a file, never an image ─────────────────────────────────

def test_r2_only_an_image_is_template_missing():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\nRule: chỉ lấy đơn online", attachments=[PNG])
    assert _missing(v) == _labels()["export_template"]
    ask = v["s03b_ask_reasons"]["rows_derived"][0]["ask_text"]
    assert "liệt kê các cột cần xuất trong ticket, hoặc đính kèm file mẫu" in ask
    assert "ảnh" not in _labels()["export_template"]


def test_r2_an_xlsx_is_a_template():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\nRule: chỉ lấy đơn online", attachments=[XLSX])
    assert _missing(v) == ""


def test_r2_a_list_in_a_comment_is_a_template():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\nRule: chỉ lấy đơn online",
             comments=[_c(T_R1, "- Mã sản phẩm\n- Doanh số thực")])
    assert _missing(v) == ""


def test_r2_a_bot_comment_never_counts():
    bot = _c(T_ASK, "- Mã sản phẩm: chỉ lấy sku\n- Doanh số thực", "ams.bot")
    v = _run(description=f"{PURPOSE}\n{PERIOD}", comments=[bot],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}])
    assert _missing(v) == ", ".join([_labels()["export_rule"], _labels()["export_template"]])


# ── real cases with comments (R-1, R-2, R-4) ─────────────────────────────────────

def test_fads_53965_list_and_period_in_two_comments_is_complete():
    v = _run(description=f"{INTRO}xuất data giúp em.\n{PURPOSE}",
             comments=[ASK_BOT, _c(T_R1, LIST), _c(T_R2, PERIOD)],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}])
    assert _missing(v) == ""


def test_fads_53951_list_in_a_comment_is_complete():
    v = _run(description=f"{INTRO}xuất data giúp em.\n{PURPOSE}\n{PERIOD}",
             comments=[ASK_BOT, _c(T_R1, LIST)],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}])
    assert _missing(v) == ""


def test_r4_reply_still_missing_is_asked_again_with_the_3230_sentence():
    names = "- Mã sản phẩm\n- Doanh số thực"  # a template, still no rule
    v = _run(description=f"{INTRO}xuất data giúp em.\n{PURPOSE}\n{PERIOD}",
             comments=[ASK_BOT, _c(T_R1, names)],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}])
    assert _missing(v) == _labels()["export_rule"]
    assert v["s03b_ask_reasons"]["rows_derived"][0]["reask_after_reply"] == 1
    out = v["s05a_ask_text"]["rows_derived"][0]
    assert (out["reasked"], out["posted_before"]) == (1, 0)
    assert CLAUSE in out["body"] and "thiếu rule lấy data" in out["body"]  # #3342: no example in the ask


def test_r4_no_reply_is_not_posted_again():
    v = _run(description=f"{INTRO}xuất data giúp em.\n{PURPOSE}", comments=[ASK_BOT],
             ledger=[{"created": L_ASK, "id": "1", "unresolved": 0}])
    assert _missing(v) != ""
    out = v["s05a_ask_text"]["rows_derived"][0]
    assert out["reasked"] == 0


def _reask_flag(uc: str) -> int:
    """The new clause of s03b ``reask_after_reply`` alone: the table rows of ``uc``, no ask style."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps()["s03b_ask_reasons"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "reask_after_reply")
    rules = [r for r in _tables()["ams_required_fields"] if r["use_case"] == uc]
    out = asyncio.run(derive_column.execute(
        {"derivations": [{"as": "f", "expr": expr}]},
        pd.DataFrame([{"rules": rules, "ask_style": "", "image_link_only": 0}]),
        OpContext(expr=ExprEngine())))
    return int(out.iloc[0]["f"])


def test_r4_the_new_reask_clause_is_data_driven_and_off_for_every_other_use_case():
    """Owner 2026-12-16: impact on other use cases controlled. The clause reads the table rows only
    (no use-case code in the expression) and is 0 for every use case without a column row."""
    step = _steps()["s03b_ask_reasons"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "reask_after_reply")
    assert not [uc for uc in UCS if uc in expr]
    every = sorted({r["use_case"] for r in _tables()["ams_required_fields"]})
    on = [uc for uc in every if _reask_flag(uc) == 1]
    assert on == list(UCS)
    for uc in ("INC-04.1", "SR-01.1", "SR-22.1", "SR-02.1-VAC", "INC-06.1"):
        assert _reask_flag(uc) == 0, uc
    v = _run("SR-02.1-VAC", description="Shop: 40001")
    assert v["s03b_ask_reasons"]["rows_derived"][0]["reask_after_reply"] == 0


# ── R-3 the model for unclear cases, checked by its quote ────────────────────────

PROSE = (f"{PURPOSE}\n{PERIOD}\nNhờ AMS xuất giúp em các đơn trả góp đã giao thành công trong "
         "tháng, kèm cột mã đơn, tên khách và số tiền.")


def test_r3_a_found_quote_makes_both_present():
    model = {"has_rule": "yes", "rule_evidence": "các đơn trả góp đã giao thành công",
             "has_template": "yes", "template_evidence": "kèm cột mã đơn, tên khách và số tiền"}
    v = _run(description=PROSE, model=model)
    assert _missing(v) == ""
    assert "mô hình tự host" in v["s03x_export_verdict"]["rows_derived"][0]["model_note"]


@pytest.mark.parametrize("model", [
    {"has_rule": "yes", "rule_evidence": "chỉ lấy đơn huỷ", "has_template": "yes",
     "template_evidence": "cột A, cột B"},                             # invented quotes
    {"has_rule": "unclear", "rule_evidence": None, "has_template": "unclear"},
    {"has_rule": "yes", "rule_evidence": "   ", "has_template": "yes", "template_evidence": ""},
    "error", None,
])
def test_r3_invented_unclear_error_or_skipped_stays_missing(model):
    v = _run(description=PROSE, model=model)
    assert _missing(v) == ", ".join([_labels()["export_rule"], _labels()["export_template"]])


def test_r3_the_model_never_removes_a_field_the_pattern_found():
    v = _run(description=f"{PURPOSE}\n{PERIOD}\n- Mã sản phẩm\n- Doanh số", model="error")
    assert _missing(v) == _labels()["export_rule"]  # template kept although the model failed


def test_r3_model_step_wiring_and_extractor():
    st = _steps()
    m = st["s03x_export_model"]
    assert m["for_each"]["over"] == "${s03x_export_check.rows_derived.0.model_items}"
    assert m["for_each"]["on_item_error"] == "continue"
    prov = st["s03r_required"]["inputs"]["rows"][0]["provided"]
    assert prov["export_template"] == "${s03x_export_verdict.rows_derived.0.export_template || ''}"
    skill = _lib("ams_export_spec_classify", "1.0.0")
    assert (skill["spec"]["skill_type"], skill["delegation_level"]) == ("extractor", "L0")
    (op,) = skill["spec"]["operations"]
    fields = {f["name"]: f for f in op["params"]["fields"]}
    assert fields["has_rule"]["options"] == fields["has_template"]["options"] == ["yes", "unclear"]


def test_r3_the_extract_op_redacts_before_the_model_and_fails_closed(monkeypatch):
    from services.runtime.ai import job_analyzer
    from services.runtime.operations import extract
    from services.runtime.operations.base import OpContext, OperationError
    from services.runtime.specs.expr_engine import ExprEngine

    called = []

    def boom(*_a, **_k):
        raise RuntimeError("redactor down")

    class NoModel:
        def complete_with_tool(self, **kw):
            called.append(kw)
            raise AssertionError("model called without redaction")

    monkeypatch.setattr(job_analyzer, "apply_redaction", boom)
    monkeypatch.setattr("services.runtime.ai.llm_service.LLMService", NoModel)
    params = _lib("ams_export_spec_classify", "1.0.0")["spec"]["operations"][0]["params"]
    with pytest.raises(OperationError, match="PII"):
        asyncio.run(extract.execute(params, PROSE,
                                    OpContext(expr=ExprEngine(), extra={"tenant_id": "fptshop"})))
    assert called == []


# ── AD-5 W7 reads a typed template from the requester's comment ─────────────────

@pytest.mark.parametrize("wf_id", ["wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1"])
def test_w7_template_from_a_typed_list_in_a_comment(wf_id):
    from services.tests.test_ams_2613_w7_flow import comment, run

    reporter = "NV-MOCK-2602"
    names = "\n".join(f" * {c}" for c in COLUMNS)
    v = run(wf_id, reporter=reporter, sheets={}, description="Xuất data giúp em",
            comments=[comment(reporter, names)])
    t = v["ib_template"]["rows_derived"][0]
    assert (t["template_source"], t["description_columns"]) == ("description", COLUMNS)


def test_w7_an_other_persons_list_is_not_the_template():
    from services.tests.test_ams_2613_w7_flow import comment, run

    v = run(reporter="NV-MOCK-2602", sheets={}, description="Xuất data giúp em",
            comments=[comment("NV-KHAC-01", "- Mã sản phẩm\n- Doanh số")])
    assert v["ib_template"]["rows_derived"][0]["description_columns"] == []
