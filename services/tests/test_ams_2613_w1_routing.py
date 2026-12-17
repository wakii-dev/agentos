"""T-5 of spec ams-sr-data-export (#2613, Phase 1): W1 routes, gates and hands «xuất data»
tickets to W7 with DATA only — no expression of W1 names SR-06.1 / 07.1 / 08.1.

* R-1 ``ams_use_case_keywords`` 1.28.0: the 12 rows of the three use cases carry their project
  (FADS ⇒ SR-06.1, VADS ⇒ SR-07.1, TADS ⇒ SR-08.1). Before, ``project = ""`` made «xuất data» tie
  the three on every project (no route).
* R-3 ``ams_required_fields`` 1.5.0: four rows each (purpose · period · rule · template file or
  image, ``source = template_attachment`` of ``ams_ticket_required_check@1.3.0``), the old
  approval / requester-mail rows gone; one ask-back lists every missing item.
* R-18 ``ams_use_case_fields`` 1.32.0: the SR-04.2 convention (``monitor_only``, no AMS-monitor
  requirement, PL + Epic filled, Assignee blank) — W1-01 / W1-02 attach the Monitor with the
  logic they already have; W7 receives ``monitor``.

Offline (no DB, no model): table rows through the steps' own expressions, and W1-01 end to end on
the golden fake engine. Synthetic, PII-free tickets (mock keys, mock monitor address).
"""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed.pack_tables import table_problems
from services.tests.test_s1_w1_pack import _pack, _table, effective_step

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
AUTHORING = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl"
#: use case → (project, workflow, PL, Epic) — spec §Design «Bảng cấu hình», OQ-10 epics.
UCS = {"SR-06.1": ("FADS", "wf_ams_sr_06_1", "Data", "FADS-2445"),
       "SR-07.1": ("VADS", "wf_ams_sr_07_1", "Data", "VADS-597"),
       "SR-08.1": ("TADS", "wf_ams_sr_08_1", "GORIC", "TADS-6550")}
FIELDS = ["export_purpose", "export_period", "export_rule", "export_template"]
XLSX = {"id": "9301", "filename": "mau-xuat.xlsx", "size": 2048,
        "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
MONITOR_MAIL = "monitor.mau26@mock.example"


def _wf(pack: dict, wf_id: str = "wf_ams_w1_01") -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_pack())["definition"]["steps"]}


def _tbl(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


# ── versions, pins, table shape ─────────────────────────────────────────────────


def test_versions_pins_and_tables_are_valid():
    auth = json.loads(AUTHORING.read_text("utf-8"))
    assert _wf(_pack())["version"] == auth["workflows"]["wf_ams_w1_01"]["version"] == "1.162.0"  # TADS-68600 INC-06.1 OCR image-type; #2618: W1-01 1.100.4 (s07a ghim route@1.2.2 — nhận nhóm use case từ mã trước, +input route_keys; ghép ci: W1-01 1.99.2 của #2641)
    assert [_tbl(n)["version"] for n in ("ams_use_case_keywords", "ams_required_fields",
                                         "ams_use_case_fields")] == ["1.51.1", "1.55.0", "1.60.1"]  # #2724  # INC-12.4 Nháp 12: fields 1.36.0; #2579: fields 1.34.0 (INC-12.2)
    for name in ("ams_use_case_keywords", "ams_required_fields", "ams_use_case_fields"):
        assert table_problems(_tbl(name)) == [], name
    steps = _steps()
    assert steps["s02_detect"]["skill_ref"] == {"skill_id": "ams_use_case_detect",
                                                "version": "1.1.0"}
    for sid in ("s03l_comment_history", "s03r_required"):
        assert steps[sid]["skill_ref"] == {"skill_id": "ams_ticket_required_check",
                                           "version": "1.4.0"}, sid  # TADS-68538: 1.4.0 counts images
    provided = steps["s03r_required"]["inputs"]["rows"][0]["provided"]
    assert provided["export_rule"] == "${s02_detect.extraction.data.export_rule?}"
    # the overlay's stale evaluator lost the two per-use-case rules (R-3)
    ev = json.dumps(auth["workflows"]["wf_ams_w1_01"]["steps"]["s03_evaluator"])
    assert "missing_export_approval" not in ev and "missing_requester_email" not in ev


def test_no_w1_expression_names_the_three_use_cases():
    """R-18: data only — the codes live in the tables, the workflows name only the targets."""
    for wf in _pack()["workflows"]:
        text = json.dumps(wf["definition"], ensure_ascii=False)
        assert not [uc for uc in UCS if uc in text], wf["id"]
    routes = {r["use_case"]: r for r in _table(_pack(), "ams_use_case_routes")}
    for uc, (_, wf_id, _, _) in UCS.items():
        assert (routes[uc]["workflow_id"], routes[uc]["concludes"]) == (wf_id, False)  # Phase 1


# ── R-1 route by project ────────────────────────────────────────────────────────


def _route(text: str, project: str, rules: list) -> tuple[str, dict[str, float]]:
    step = effective_step(_steps()["s07a_project_key"])
    row = {"key": f"{project}-1", "text": text, "use_case_code": "", "target_user": "",
           "comments": None, "attachments": None, "kw_rules": rules}
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    r = out.iloc[0]
    return r["use_case"] or "", dict(r["kw_scores"] or [])


TEXTS = ["[AI TEST] Nhờ AMS xuất data doanh số tháng 10 theo template excel đính kèm",
         "Xin export data khách hàng theo mẫu",
         "Đề nghị trích xuất dữ liệu đơn hàng đã huỷ",
         "nho ams xuat data doanh so"]  # typed without accents (folded match)


@pytest.mark.parametrize("text", TEXTS)
def test_the_same_text_routes_to_one_use_case_per_project(text):
    rules = _table(_pack(), "ams_use_case_keywords")
    for uc, (project, *_) in UCS.items():
        got, scores = _route(text, project, rules)
        assert got == uc, (project, text, scores)
        assert not set(scores) & (set(UCS) - {uc}), scores
    got, scores = _route(text, "LADS", rules)
    assert got not in UCS and not set(scores) & set(UCS), scores


def test_keyword_rows_are_twelve_with_their_project():
    rows = [r for r in _table(_pack(), "ams_use_case_keywords") if r["use_case"] in UCS]
    assert len(rows) == 12
    for uc, (project, *_) in UCS.items():
        own = [r for r in rows if r["use_case"] == uc]
        assert len(own) == 4 and {r["project"] for r in own} == {project}
        assert all(r["weight"] == 1 and r["none_of"] == [] for r in own)
    # the bare word «export» (0.25) is gone: alone it would now route a non-export ticket
    assert not [r for r in rows if r["all_of"] == ["(?i)export"]]
    got, scores = _route("Lỗi export báo cáo trên Bravo", "FADS", _table(_pack(), "ams_use_case_keywords"))
    assert not set(scores) & set(UCS), scores


def test_without_the_project_the_old_rows_tie_again():
    """Mutation proof: the same rows with ``project = ""`` (1.27.0) give no route."""
    rules = copy.deepcopy(_table(_pack(), "ams_use_case_keywords"))
    for r in rules:
        if r["use_case"] in UCS:
            r["project"] = ""
    got, scores = _route(TEXTS[2], "FADS", rules)
    assert got == "" and {scores[u] for u in UCS} == {1}


# ── R-3 four required items, one ask-back ───────────────────────────────────────


def test_each_use_case_requires_exactly_the_four_items():
    rows = _table(_pack(), "ams_required_fields")
    for uc in UCS:
        own = [r for r in rows if r["use_case"] == uc]
        assert [r["field"] for r in own] == FIELDS, uc
        # #3259: rule per column + template typed or a file (never an image)
        assert [r["source"] for r in own] == ["text", "text", "column_rule", "column_template"]
        assert all(r["tier"] == "" and r["ask"].startswith("thiếu ") for r in own)
        # #2936: only the period carries a pattern (a date / month / quarter / year, or the
        # «thời gian cần xuất: <value>» line); purpose, rule and template stay presence-only.
        assert {r["field"]: bool(r["pattern"]) for r in own} == {
            "export_purpose": False, "export_period": True, "export_rule": True,  # #3083: rule pattern
            "export_template": False}, uc
    assert not [r for r in rows if r["use_case"] in UCS
                and r["field"] in ("approval_confirmation", "requester_email")]


def _required(use_case: str, provided: dict, attachments: list) -> dict:
    """``s03r_required`` on its PINNED skill version, rows as ``s03l_line_values`` hands them."""
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter

    ref = _steps()["s03r_required"]["skill_ref"]
    lib = json.loads((PACKS / "library-ams-intake.json").read_text("utf-8"))["skills"]
    entry = next(e for e in lib if (e["skill_id"], e["version"]) == (ref["skill_id"], ref["version"]))
    required = [r for r in _table(_pack(), "ams_required_fields") if r["use_case"] == use_case]
    row = {"use_case": use_case, "required": required, "summary": "Xin xuất data",
           "description": "Mục đích: đối soát. Thời gian: 2026-10.", "comments": [],
           "attachments": attachments, "provided": provided, "agent_comment_times": []}
    out = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(entry, {}), {"rows": pd.DataFrame([row])}, extra={"run_id": "t", "step_id": "t"}))
    return out.outputs["rows_derived"].to_dict("records")[0]


@pytest.mark.parametrize("use_case", list(UCS))
def test_missing_rule_and_template_are_both_listed_once(use_case):
    got = _required(use_case, {"export_purpose": "đối soát", "export_period": "2026-10"}, [])
    assert (got["complete"], list(got["missing_list"])) == (0, [  # #3259 labels
        "rule lấy data", "template (danh sách cột hoặc file mẫu)"])
    full = _required(use_case, {"export_purpose": "đối soát", "export_period": "2026-10",
                                "export_rule": "đơn đã huỷ"}, [XLSX])
    assert (full["complete"], list(full["missing_list"])) == (1, [])
    image = _required(use_case, {"export_purpose": "a", "export_period": "b", "export_rule": "c"},
                      [{"filename": "mau.png", "mime_type": "image/png"}])
    assert image["complete"] == 0  # #3259 R-2 (owner OQ-1): an image is no template any more


# ── R-18 Monitor by the W1 convention ───────────────────────────────────────────


def test_fields_rows_copy_the_sr_04_2_convention():
    rows = {r["use_case"]: r for r in _table(_pack(), "ams_use_case_fields")}
    sr042 = rows["SR-04.2"]
    for uc, (project, _, pl, epic) in UCS.items():
        assert rows[uc] == {"project": project, "use_case": uc, "pl": pl, "epic": epic,
                            "assignee": "", "monitor_only": sr042["monitor_only"],
                            "monitor_ams_required": sr042["monitor_ams_required"],
                            "required_in_use_case": False, "ack_comment": "",
                            # #3047 (R-24/R-25): PL / Epic / nhãn cho lượt kết luận + phiếu duyệt tay
                            "labels": ["GORIC"] if uc == "SR-08.1" else [],
                            "final_assign_manual": True}


@pytest.mark.parametrize("use_case", list(UCS))
def test_the_existing_monitor_gate_runs_for_the_three(use_case):
    from services.tests.test_ams_2332_monitor_gate_by_route import _fields, _guard, _vars

    project, wf_id, _, epic = UCS[use_case]
    none = _fields(use_case, wf_id, project=project)
    assert (none["applies"], none["monitor"], none["monitor_only"]) == (1, "", True)
    assert _guard("s07e_fields_handoff", _vars(none, wf_id)) is True   # W1-02 attaches it
    assert _guard("s07c_action", _vars(none, wf_id)) is False          # W7 waits
    got = _fields(use_case, wf_id, monitor="70480", project=project)
    # #2993 R-13: Assignee = Monitor for every use case, monitor_only included (was "");
    # empty Assignee ⇒ W1-02 sets it (s07e was False), the use case still runs (s07c)
    assert (got["monitor"], got["monitor_only"], got["epic"], got["assignee"]) == \
        ("70480", True, epic, "70480")
    assert _guard("s07e_fields_handoff", _vars(got, wf_id)) is True
    assert _guard("s07c_action", _vars(got, wf_id)) is True


# ── golden W1 on the fake engine (spec §Verification a / a2) ───────────────────

DETECT: dict[str, dict] = {}


def _model(vars_: dict, step: dict, spec: dict) -> dict:
    op = next(o for o in spec["operations"] if o["kind"] == "extract")
    got = DETECT.get(str(vars_["ticket"]["key"]), {})
    return {"extraction": {"data": {f["name"]: got.get(f["name"]) for f in op["params"]["fields"]}}}


def _case(cid: str, key: str, tenant: str, *, monitor: bool, attachments: list,
          extracted: dict, expect: dict) -> dict:
    DETECT[key] = extracted
    title = "[AI TEST] Xin xuất data doanh số theo template"
    desc = "; ".join(f"{k}: {v}" for k, v in extracted.items())
    ticket = {"key": key, "summary": title, "status": "To Do", "priority": "High", "duedate": None,
              "updated": "2026-12-01T09:00:00.000+0700", "assignee": None, "reporter": "nv.mau02"}
    # #3260 R-15: a received ticket is in the real Jira status «0. OPEN» (ams_open_statuses)
    issue = {"key": key, "summary": title, "issuetype": "Service Request", "status": "0. OPEN",
             "priority": "High", "assignee": None, "reporter": "nv.mau02",
             "created": "2026-12-01T08:00:00.000+0700", "updated": "2026-12-01T09:00:00.000+0700",
             "duedate": "2026-12-08", "labels": [], "description": desc, "comments": [],
             "attachments": attachments, "links": [], "reporter_name": "nvmau02", "pl": []}
    if monitor:
        issue.update(monitor_name="70480", monitor_email=MONITOR_MAIL)
    return {"id": cid, "kind": "routing", "tenant": tenant,
            "trigger": {"type": "run", "inputs": {"ticket": ticket}}, "as_user": "requester",
            "mock": {"fixtures": {}, "records": {"jira": [{"key": key, "outputs": {
                "jira_get_issue": issue}}]}},
            "approvals": [{"step_id": "s04_approval", "decision": "approved",
                           "as_user": "approver"}],
            "expect": {"decisions": expect, "evidence": [{
                "conclusion": "outputs.s07a_project_key.rows_derived.0.use_case",
                "tools": ["jira.jira_get_issue"]}]}}


def _cases() -> list[dict]:
    done = {"export_purpose": "đối soát", "export_period": "2026-10", "export_rule": "đơn đã huỷ"}
    out = [
        # a_missing_rule_and_template: ONE ask-back names both items; W7 does not run (R-3)
        _case("a_missing_rule_and_template", "FADS-96131", "fptshop", monitor=True,
              attachments=[], extracted={"export_purpose": "đối soát", "export_period": "2026-10"},
              expect={"outputs.s07a_project_key.rows_derived.0.use_case": "SR-06.1",
                      "run.status": "degraded", "outputs.s03_evaluator.verdict.blocked": 1,
                      "outputs.s03r_required.rows_derived.0.missing_text":
                          "rule lấy data, template (danh sách cột hoặc file mẫu)",  # #3259
                      "outputs.s03b_ask_reasons.rows_derived.0.ask_text":
                          "thiếu rule lấy data (ghi theo từng cột, vd «Mã sản phẩm: chỉ lấy sku "
                          "bán trong chương trình»); thiếu template (liệt kê các cột cần xuất "
                          "trong ticket, hoặc đính kèm file mẫu)",
                      "steps.s07c_action.status": "skipped",
                      # #2993 R-13 (issue #2993 itself): the ask-back branch also hands W1-02
                      # Assignee = Monitor when the AMS Monitor is not the Assignee (was skipped)
                      "steps.s07e_fields_handoff.status": "succeeded",
                      "outputs.s07e_fields_handoff.inputs.assign_only": False,  # #3166 R-14
                      "outputs.s07e_fields_handoff.inputs.monitor_confirm": True,
                      "calls.jira-write.jira_add_comment": 1, "human_approvals": 1}),
        # a2_monitor_only_scan: no Monitor ⇒ W1-02 attaches only the Monitor (R-18)
        _case("a2_monitor_only_scan", "FADS-96132", "fptshop", monitor=False,
              attachments=[XLSX], extracted=done,
              expect={"outputs.s07a_project_key.rows_derived.0.use_case": "SR-06.1",
                      "outputs.s03_evaluator.verdict.blocked": 0,
                      "outputs.s07e_fields_handoff.target_workflow": "wf_ams_w1_02",
                      "outputs.s07e_fields_handoff.inputs.monitor_only": True,
                      "outputs.s07e_fields_handoff.inputs.pl": "",
                      "outputs.s07e_fields_handoff.inputs.assignee": "",
                      "steps.s07c_action.status": "skipped",
                      "calls.jira-write.jira_add_comment": 0}),
    ]
    for n, (uc, (project, wf_id, _, _)) in enumerate(UCS.items()):
        key = f"{project}-9614{n}"
        out.append(_case(f"a3_monitor_hands_to_{wf_id}", key,
                         "fptshop" if project == "FADS" else "long_chau", monitor=True,
                         attachments=[XLSX], extracted=done,
                         expect={"outputs.s07a_project_key.rows_derived.0.use_case": uc,
                                 "run.status": "succeeded",
                                 "outputs.s07c_action.target_workflow": wf_id,
                                 "outputs.s07c_action.inputs.issue_key": key,
                                 "outputs.s07c_action.inputs.project_key": project,
                                 "outputs.s07c_action.inputs.monitor": MONITOR_MAIL,
                                 "outputs.s07c_action.inputs.export_purpose": "đối soát",
                                 "outputs.s07c_action.inputs.period": "2026-10",
                                 # #2993 R-13: AMS Monitor + empty Assignee ⇒ W1-02 also sets
                                 # Assignee = Monitor (s07e was skipped); W7 still runs (s07c)
                                 "steps.s07e_fields_handoff.status": "succeeded",
                                 "outputs.s07e_fields_handoff.target_workflow": "wf_ams_w1_02",
                                 "calls.jira-write.jira_add_comment": 0, "human_approvals": 0}))
    key = "FADS-96150"
    partial = _case(
        "sr06_partial_period_reaches_w7", key, "fptshop", monitor=True, attachments=[XLSX],
        extracted={"export_purpose": "đối soát", "export_rule": "đơn đã huỷ"},
        expect={
            "outputs.s07a_project_key.rows_derived.0.use_case": "SR-06.1",
            "run.status": "succeeded",
            "outputs.s03r_required_values.rows_derived.0.missing_text": "",
            "outputs.s07c_action.target_workflow": "wf_ams_sr_06_1",
            "calls.jira-write.jira_add_comment": 0,
            "human_approvals": 0,
        },
    )
    issue = partial["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
    issue["description"] = (
        "Mục đích: đối soát doanh số.\nRule lấy data: đơn đã huỷ.\nđến hết 25/10"
    )
    out.append(partial)

    from services.tests.test_ams_3008_template_text import COLUMNS, DESCRIPTION

    described = _case(
        "sr06_description_template_reaches_w7", "FADS-96151", "fptshop", monitor=True,
        attachments=[], extracted={"export_purpose": "đối soát", "export_rule": "đơn đã huỷ"},
        expect={
            "outputs.s07a_project_key.rows_derived.0.use_case": "SR-06.1",
            "run.status": "succeeded",
            "outputs.s03r_required_values.rows_derived.0.description_columns": COLUMNS,
            "outputs.s03r_required_values.rows_derived.0.missing_text": "",
            "outputs.s07c_action.target_workflow": "wf_ams_sr_06_1",
            "calls.jira-write.jira_add_comment": 0,
            "human_approvals": 0,
        },
    )
    issue = described["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
    issue["description"] = (
        f"Mục đích: đối soát doanh số.\nRule lấy data: đơn đã huỷ.\nđến hết 25/10\n{DESCRIPTION}"
    )
    described["approvals"] = []
    out.append(described)
    return out


def test_w1_golden_cases_pass_on_the_fake_engine(tmp_path):
    from services.tests._golden_fake_engine import assert_all_strict, run_golden_by_tenant

    header = GOLDEN.read_text("utf-8").splitlines()[0]
    lines = [header] + [json.dumps(c, ensure_ascii=False) for c in _cases()]
    res = run_golden_by_tenant(lines, tmp_path / "t5", _pack(), model=_model)
    assert set(res) == {"fptshop", "long_chau"}
    failed = [(c["id"], c["failed_fields"]) for _, (_, scores, _) in res.items()
              for c in scores["cases"] if c["failed_fields"] or c.get("error")]
    assert failed == []
    assert_all_strict(res)


def test_w7_accepts_what_w1_01_hands_over():
    """Boundary W1-01 → W7: the resolved hand-off keys are declared by every W7 workflow."""
    from services.runtime.triggers.targets import check_declared_inputs

    w7 = json.loads((PACKS / "ams-w7-data-export.json").read_text("utf-8"))
    keys = _steps()["s07c_action"]["params"]["handoff_inputs"]
    for uc, (project, wf_id, _, _) in UCS.items():
        inputs = {k: None for k in keys}  # an absent `?` reference resolves to null
        inputs.update(issue_key=f"{project}-1", project_key=project, issue_type="Service Request",
                      monitor=MONITOR_MAIL)
        check_declared_inputs(_wf(w7, wf_id)["definition"], inputs)
