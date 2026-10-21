"""DEAD_END_STEP: in an intake-built team (deliverables declared in ``output[]``) a wired-in
ingest/transform step that feeds nothing is refused at build, naming the step. Real case: the
"hours" derive a join skipped, so the deliverable silently lacked the column.
"""
from __future__ import annotations

from services.runtime.ai._contract_dead_end import dead_end_issues


def _step(sid, skill_type, depends_on=None, step_type="ai_generated"):
    spec = {"skill_id": sid, "skill_type": skill_type, "inputs": [], "operations": [],
            "outputs": [{"name": f"{sid}_out", "type": "table"}]}
    step = {"id": sid, "type": step_type, "title": f"An {sid}", "config": {"skill_spec": spec}}
    if depends_on:
        step["depends_on"] = depends_on
    return step


def _where(steps):
    return [i["where"] for i in dead_end_issues(steps)]


def test_a_skipped_transform_branch_is_a_dead_end_named_by_its_title():
    steps = [_step("src", "form_upload"), _step("hours", "transform", ["src"]),
             _step("join", "transform", ["src"]), _step("report", "report", ["join"])]
    issues = dead_end_issues(steps)
    assert [i["where"] for i in issues] == ["step:hours"]
    assert "An hours" in issues[0]["message"] and "step:" not in issues[0]["message"]


def test_sinks_findings_and_deliverable_less_flows_may_end_anywhere():
    assert _where([_step("src", "form_upload"), _step("t", "transform", ["src"]),
                   _step("report", "report", ["t"]), _step("notify", "notify", ["t"]),
                   _step("spike", "detect", ["src"]),
                   {"id": "gate", "type": "approval", "title": "gate", "depends_on": ["t"]}]) == []
    assert _where([_step("a", "form_upload"), _step("b", "transform", ["a"])]) == []


def test_intake_build_refuses_a_dead_end_branch():
    from services.runtime.ai.intake_builder import build_from_mapped

    # A literal step fork: T2 and T3 both read T1 (a ``from_ref`` naming a STEP stays
    # literal), the deliverable reads T2 → the "hours" derive T3 feeds nothing. (Two
    # ``from_ref: "A"`` siblings no longer fork: under spec intake-source-ref-lineage
    # R-1 a SOURCE ref resolves to that source's branch head, so they chain.)
    intake = {
        "sources": [{"name": "A", "kind": "file", "role": "input"}],
        "transforms": [
            {"op": "filter", "from_ref": "A", "params": {"mode": "keep", "match": "all",
             "conditions": [{"column": "Mail", "op": "!=", "value": ""}]}},
            {"op": "derive", "from_ref": "T1", "description": "flag",
             "params": {"field": "f", "expr": "1"}},
            {"op": "derive", "from_ref": "T1", "description": "hours",
             "params": {"field": "h", "expr": "1"}},
        ],
        "output": [{"name": "Out", "format": "xlsx", "from_ref": "T2"}],
    }
    refs = ["sources[0]", "transforms[0]", "transforms[1]", "transforms[2]"]
    res = build_from_mapped(intake, {"mapped": [{"element_ref": r, "unknown": False} for r in refs]},
                            tenant_id="fptshop", name="n")
    assert res.get("ok") is False, res
    assert any("không chuyển kết quả" in i for i in res["issues"])
