"""Factory Wave L — WL-gen: the generator / lint / library rules that close the Wave L
integration requests, on synthetic rows, the REAL library, config and bindings (no xlsx).

* config IR-1 — a row whose reviewed binding says ``no_step`` gets NO step (reported);
* hr IR-2 — dataset / candidate-pool rows become the platform's own activity steps;
* OQ-WLhr-2 — a narrative row on the KB chat surface is not a workflow step;
* hr IR-1 — alias keys answer through NEW patch versions; the old key keeps 1.0.0;
* OQ-WLhr-3 — the short-return rule is a definition parameter (default 5 days);
* hr IR-5 — the scorer's usages name no sensitive attribute (lint, list in data).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path[:0] = [str(SCRIPTS)]

import _pack_from_template_build as build  # noqa: E402
import _pack_from_template_flow as flow_mod  # noqa: E402
import _pack_from_template_report as report  # noqa: E402
import _pack_lint_sensitive as sensitive  # noqa: E402
from _pack_from_template_source import CATALOG, CONFIG, load_config  # noqa: E402

PACK_DIR = ROOT / "services/runtime/workforce_seed/packs"
HINTS = json.loads(CONFIG.read_text(encoding="utf-8"))["approver_hints"]
WORKER = {"code": "W9", "name": "Thử nghiệm", "tenant": "fptshop, long_chau",
          "level": "L2 – ghi", "team": "ams", "scope": ""}
HR_WORKER = {**WORKER, "code": "H9", "team": "hr"}


@pytest.fixture(scope="module")
def library():
    return build.load_library(PACK_DIR)


def _skill(key: str) -> str:
    return json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"][key]["skill"]


def _row(wf, tt, kind, system, text=None, key=None, team="ams", worker="W9"):
    return {"worker": worker, "wf_name": f"Quy trình {wf}", "rw": "Đọc", "team": team,
            "wf": wf, "tt": str(tt), "skill": text or _skill(key), "type": kind,
            "system": system, "who": "AI/Agent"}  # naming-ignore: template "Ai làm" value (external data)


def _build(rows, library, worker=WORKER, team="ams"):
    cfg = load_config()
    flow = flow_mod.Flow(team=team, cfg=cfg)
    tenants = {r["wf"]: ["fptshop", "long_chau"] for r in rows}
    _, pack, recs = build.build_pack(worker, rows, tenants, {}, library, "s", "Book-v1",
                                     HINTS, notify_channels=cfg["notify_channels"], flow=flow)
    for r in recs:
        r["pack"] = pack["pack_id"]
    return pack, recs


def _steps(pack, wf_id):
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]["steps"]


# ── config IR-1: no_step rows ─────────────────────────────────────────────────


def test_a_no_step_row_gets_no_step_and_the_chain_skips_it(library):
    rows = [_row("SR-05.1", 2, "approval", "AgentOS Portal", key="SR-05.1#2"),
            _row("SR-05.1", 3, "action", "DSMS", key="SR-05.1#3"),
            _row("SR-05.1", 4, "action", "DSMS", key="SR-05.1#4")]
    rows[0]["who"] = "AMS xác nhận"
    pack, recs = _build(rows, library)
    steps = _steps(pack, "wf_ams_sr_05_1")
    assert not [s for s in steps if s["source_ref"].endswith("#3")]
    after = next(s for s in steps if s["source_ref"].split("#")[1].startswith("4"))
    assert after["depends_on"] == ["s02_approval"]  # the chain skips the dropped row
    rec = next(r for r in recs if r["tt"] == 3)
    assert rec["status"] == "dropped" and "điều hướng" in rec["reason"]
    assert not [s for s in steps if (s.get("skill_ref") or {}).get("skill_id") == "todo_new_skill"
                and s["source_ref"].endswith("#3")]
    md = report.render({"x": pack}, recs, library, {"ams": "book.xlsx"})
    assert "SR-05.1#3" in md.split("## Không sinh bước")[1].split("##")[0]


def test_every_no_step_binding_has_no_tool_and_a_note():
    rows = json.loads(CATALOG.BINDINGS.read_text(encoding="utf-8"))["rows"]
    marked = {k: r for k, r in rows.items() if r.get("no_step")}
    # + INC-08.1#2 de6427b9 (#2035); INC-21.1#4 c58cdab9 (#2053); INC-02.1#1..3 ed6d150a
    # (#2321, #7 dropped again in 9766863d #2389); INC-12.1#1, #5 03b998a8 (#2302);
    # INC-09.1#2 b831e4af (#2176)
    assert sorted(marked) == ["INC-02.1#1", "INC-02.1#2", "INC-02.1#3", "INC-08.1#2",
                              "INC-09.1#2", "INC-12.1#1", "INC-12.1#5", "INC-12.2#1",
                              "INC-12.2#5", "INC-21.1#4", "SR-01.1#5", "SR-01.2#5",
                              "SR-05.1#3"]
    assert all(r["tools"] == {} and r["note"].strip() for r in marked.values())


def test_a_no_step_binding_that_calls_a_tool_fails_loud(library, monkeypatch):
    real = CATALOG.reviewed
    monkeypatch.setattr(CATALOG, "reviewed", lambda s: {**(real(s) or {}),
                                                        "tools": {"dsms": ["get_shop"]}})
    with pytest.raises(build.BuildError, match="no_step"):
        _build([_row("SR-05.1", 3, "action", "DSMS", key="SR-05.1#3")], library)


# ── hr IR-2 + OQ-WLhr-2: platform rows ────────────────────────────────────────


def test_dataset_and_candidate_pool_rows_become_platform_activity_steps(library):
    rows = [_row("WF-HR-91", 1, "fetch", "Pool ứng viên (HR-01); JD", text="Lấy CV + JD",
                 team="hr", worker="H9"),
            _row("WF-HR-91", 2, "dataset_sink", "Kho lưu trữ chung (chưa xác định)",
                 text="Ghi ứng viên vào kho chung", team="hr", worker="H9")]
    pack, recs = _build(rows, library, HR_WORKER, "hr")
    read, store = _steps(pack, "wf_hr_91")
    assert (read["type"], read["activity"]) == ("activity", "dataset_read")
    assert read["config"] == {"dataset_ref": "TODO_AUTHOR", "period": "TODO_AUTHOR"}
    assert (store["activity"], store["inputs"]) == ("dataset_store", {"rows": "TODO_AUTHOR"})
    assert store["depends_on"] == [read["id"]]
    assert [r["status"] for r in recs] == ["platform", "platform"]


def test_a_dataset_row_on_an_mcp_system_keeps_its_mcp_definition(library):
    rows = [_row("WF-HR-01", 1, "dataset_source", "Google Sheet, SharePoint, Bapp, Job website",
                 key="WF-HR-01#1", team="hr", worker="H9")]
    pack, recs = _build(rows, library, HR_WORKER, "hr")
    assert {r["status"] for r in recs} == {"mapped"}
    assert all(s["type"] == "ai_generated" for s in _steps(pack, "wf_hr_01"))


def test_a_kb_chat_answer_is_not_a_workflow_and_an_empty_workflow_is_left_out(library):
    rows = [_row("WF-HR-92", 1, "narrative", "KB chat / FPT Chat",
                 text="Hướng dẫn CBNV dùng kênh tự phục vụ", team="hr", worker="H9"),
            _row("WF-HR-93", 1, "fetch", "Pool ứng viên (HR-01); JD", text="Lấy CV",
                 team="hr", worker="H9")]
    pack, recs = _build(rows, library, HR_WORKER, "hr")
    assert [w["id"] for w in pack["workflows"]] == ["wf_hr_93"]
    assert pack["intent_labels"] == ["workflow:wf_hr_93"]
    rec = next(r for r in recs if r["wf"] == "WF-HR-92")
    assert rec["status"] == "dropped" and "kb_chat" in rec["reason"]


# ── hr IR-1: aliases ──────────────────────────────────────────────────────────

ALIASES = {"extractor:ocr cv dạng ảnh": "document_ocr_fields",
           "detect:phát hiện ứng viên": "row_duplicate_flag",
           "report:đề xuất shortlist": "table_report_file",
           "report:xuất báo cáo kết": "table_report_file",
           "report:xuất ds hợp lệ/không": "table_report_file",
           "transform:lập ds theo template": "template_columns_select",
           "transform:trộn nội dung cá": "column_derive"}


@pytest.mark.parametrize("key", sorted(ALIASES))
def test_an_alias_key_answers_through_the_new_patch_version(library, key):
    status, d, _ = build.match([key], library)
    assert (status, d.skill_id, d.version) == ("mapped", ALIASES[key], "1.1.0" if ALIASES[key] == "table_report_file" else "1.0.1")


def test_the_old_key_keeps_the_pinned_version_and_entries_are_unchanged(library):
    from services.runtime.workforce_seed.loader import load_pack

    for skill_id in set(ALIASES.values()):
        olds = [d for d in library if d.skill_id == skill_id and d.version == "1.0.0"]
        assert olds and all(build.match(sorted(d.keys), library)[1].version == "1.0.0"
                            for d in olds), skill_id
    for pack_id in ("library-text", "library-reconcile", "library-report", "library-table"):
        doc = load_pack(pack_id)
        for e in doc["skills"]:
            if e["version"] != "1.0.1":
                continue
            old = next(o for o in doc["skills"] if o["skill_id"] == e["skill_id"]
                       and o["version"] == "1.0.0")
            assert _strip(e) == _strip(old), e["skill_id"]  # same definition, more phrases


def _strip(entry: dict) -> dict:
    return {**entry, "version": None, "spec": {**entry["spec"], "provenance": None}}


# ── OQ-WLhr-3: the short-return rule ─────────────────────────────────────────


def _entry(skill_id, version="1.0.0"):
    from services.runtime.workforce_seed.loader import load_pack

    return next(e for e in load_pack("library-hr")["skills"]
                if e["skill_id"] == skill_id and e["version"] == version)


def test_the_short_return_threshold_is_a_definition_parameter_default_5():
    from services.runtime.skills.contract_trial import bind_usage

    e = _entry("short_return_flag")
    assert next(p for p in e["parameters"] if p["name"] == "max_days")["default"] == 5
    spec = bind_usage(e, {"stay_days_column": "so_ngay", "returned_column": "quay_ve"})
    cond = spec["operations"][0]["params"]["checks"][0]["conditions"][0]
    assert cond == {"column": "so_ngay", "op": "<=", "value": 5}
    spec = bind_usage(e, {"stay_days_column": "so_ngay", "returned_column": "quay_ve",
                          "max_days": 3})
    assert spec["operations"][1]["params"]["checks"][0]["conditions"][0]["value"] == 3


def test_the_short_return_definition_passes_its_contract_case():
    import tools.mcp_mock as mock
    from services.runtime.skills.contract_trial import trial
    from services.runtime.skills.versioning import gate_signature

    e = _entry("short_return_flag")
    assert trial(mock, e) == gate_signature(e["spec"])


def test_a_short_return_row_gets_the_part_after_the_rows_it_keeps(library):
    rows = [_row("WF-HR-94", 1, "transform", "—", team="hr", worker="H9",
                 text="Lọc theo rule (bỏ báo hồng, bỏ hỗ trợ ≤5 ngày)")]
    pack, _ = _build(rows, library, HR_WORKER, "hr")
    keep, short = _steps(pack, "wf_hr_94")
    assert keep["skill_ref"]["skill_id"] == "rule_partition"
    assert short["skill_ref"] == {"skill_id": "short_return_flag", "version": "1.0.0"}
    assert short["inputs"] == {"rows": f"${{{keep['id']}.unmatched}}"}
    plain, _ = _build([{**rows[0], "skill": "Lọc theo rule"}], library, HR_WORKER, "hr")
    assert len(_steps(plain, "wf_hr_94")) == 1


# ── hr IR-5: sensitive attributes (lint) ─────────────────────────────────────

SENSITIVE = ["gioi_tinh", "Tuổi", "nam_sinh", "dân tộc", "ton_giao", "tinh_trang_hon_nhan",
             "mang thai", "suc_khoe", "que_quan", "anh_chan_dung"]


def _workflow(params):
    return {"definition": {"steps": [{"id": "s", "type": "ai_generated", "params": params,
                                      "skill_ref": {"skill_id": "criteria_evidence_score",
                                                    "version": "1.0.0"}}]}}


@pytest.mark.parametrize("column", SENSITIVE)
def test_a_sensitive_evidence_column_is_refused(column):
    found = sensitive.check_sensitive_attributes(
        _workflow({"evidence_columns": ["ma_ho_so", column], "criteria": []}), "$")
    assert [f.where for f in found] == ["$.steps[0].params.evidence_columns[1]"]


def test_a_sensitive_criterion_column_value_or_reason_is_refused():
    criteria = [{"id": "c1", "conditions": [{"column": "ngay_sinh", "op": ">=", "value": 1990}],
                 "reason": "Sinh sau 1990"},
                {"id": "c2", "conditions": [{"column": "ghi_chu", "op": "contains",
                                             "value": "độc thân"}], "reason": "x"},
                {"id": "c3", "conditions": [{"column": "ky_nang", "op": "contains",
                                             "value": "bán hàng"}], "reason": "Dưới 30 tuổi"}]
    found = sensitive.check_sensitive_attributes(
        _workflow({"evidence_columns": ["ma_ho_so"], "criteria": criteria}), "$")
    assert sorted(f.where.split("params.")[1] for f in found) == [
        "criteria[0].conditions[0].column", "criteria[1].conditions[0].value",
        "criteria[2].reason"]


def _fed_workflow(feeder_params: dict, *, after: dict | None = None) -> dict:
    steps = [{"id": "sel", "type": "ai_generated", "params": feeder_params,
              "skill_ref": {"skill_id": "template_columns_select", "version": "1.0.1"}},
             {"id": "s", "type": "ai_generated", "depends_on": ["sel"],
              "params": {"evidence_columns": ["ma_ho_so", "c7"], "criteria": []},
              "skill_ref": {"skill_id": "criteria_evidence_score", "version": "1.0.0"}}]
    if after is not None:
        steps.append({"id": "m", "type": "ai_generated", "depends_on": ["s"], "params": after,
                      "skill_ref": {"skill_id": "group_pass_rate", "version": "1.2.0"}})
    return {"definition": {"steps": steps}}


def test_a_sensitive_attribute_aliased_upstream_of_the_scorer_is_refused():
    """Senior review 2026-10-25 (R-16): ``{"field": "gioi_tinh", "as": "c7"}`` in a select
    that feeds the scorer let it score gender under another name."""
    found = sensitive.check_sensitive_attributes(_fed_workflow(
        {"columns": [{"field": "ma_ho_so", "as": "ma_ho_so"},
                     {"field": "gioi_tinh", "as": "c7"}]}), "$")
    assert [f.where for f in found] == ["$.steps[0].params.columns[1].field"]


def test_the_measurement_after_the_scorer_may_name_the_monitoring_group():
    wf = _fed_workflow({"columns": [{"field": "ma_ho_so", "as": "ma_ho_so"}]},
                       after={"group_column": "gioi_tinh", "outcome_column": "dat"})
    assert sensitive.check_sensitive_attributes(wf, "$") == []


def test_job_related_evidence_is_accepted():
    case = json.loads((PACK_DIR / "trials/library-hr.json").read_text(encoding="utf-8"))
    params = next(c for c in case["cases"] if c["skill_id"] == "criteria_evidence_score")["params"]
    extra = {**params, "evidence_columns": [*params["evidence_columns"], "tieng_anh",
                                             "dao_tao", "so_nam_kinh_nghiem"]}
    assert sensitive.check_sensitive_attributes(_workflow(extra), "$") == []
    assert sensitive.check_sensitive_attributes(_workflow({"evidence_columns": "${cols}"}),
                                                "$") == []


def test_the_attribute_list_is_data(tmp_path):
    rules = json.loads(sensitive.RULES.read_text(encoding="utf-8"))
    assert set(rules["attributes"]) == {"gender", "age", "birth_year", "ethnicity", "religion",
                                        "marital_status", "pregnancy", "health",
                                        "region_of_origin", "photo"}
    rules["attributes"].pop("age")
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(rules, ensure_ascii=False), encoding="utf-8")
    wf = _workflow({"evidence_columns": ["tuoi"], "criteria": []})
    assert sensitive.check_sensitive_attributes(wf, "$", path) == []
    assert sensitive.check_sensitive_attributes(wf, "$")  # the shipped list refuses it


def test_pack_lint_runs_the_sensitive_check():
    import pack_lint
    from _pack_lint_context import build_context

    draft = json.loads((PACK_DIR / "drafts/hr-h2-candidate-screening.json").read_text(
        encoding="utf-8"))
    pack = copy.deepcopy(draft)
    step = next(s for w in pack["workflows"] for s in w["definition"]["steps"]
                if (s.get("skill_ref") or {}).get("skill_id") == "criteria_evidence_score")
    step["params"] = {"candidate_key": "ma_ho_so", "evidence_columns": ["ma_ho_so", "gioi_tinh"],
                      "criteria": []}
    found = pack_lint.lint_pack(pack, build_context())
    assert [f for f in found if f.check == sensitive.CHECK]


# ── OQ-WLhr-1 (B 2026-10-25): survey = a future AgentOS sub-system ────────────


def test_a_survey_row_stays_new_with_the_owner_reason(library):
    rows = [_row("WF-HR-95", 1, "fetch", "Công cụ survey (chưa nêu)", text="Thu kết quả survey",
                 team="hr", worker="H9")]
    pack, recs = _build(rows, library, HR_WORKER, "hr")
    (step,) = _steps(pack, "wf_hr_95")
    # S3i-gen: a person step carrying the owner's reason; the report keeps the backlog key
    assert step["type"] == "approval" and step["id"].endswith("_human_task")
    assert "chờ sub-system khảo sát của AgentOS" in step["degrade_when_skipped"]["reason"]
    assert recs[0]["status"] == "new"
    assert recs[0]["pending"].startswith("chờ sub-system khảo sát của AgentOS")
    md = report.render({"x": pack}, recs, library, {"hr": "book.xlsx"})
    assert "chờ sub-system khảo sát của AgentOS" in md
