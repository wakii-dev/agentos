"""Senior review Pass 2 (teach-recorded-workflow-e2e): fixes found in the delta review.

Each test is red when its fix is reverted.
"""
from __future__ import annotations


def test_a_schedule_acts_for_the_activating_caller_not_the_supervisor_text(monkeypatch):
    """``workflow_schedules.created_by`` is the identity a firing acts for
    (``session_probe.RUNNER_SQL`` reads it first: BYOT vault ``on_behalf_of`` and the
    probed machine). The hand-typed supervisor must never become that identity."""
    from services.runtime.ai import activate_flow
    from services.tests.test_activate_flow import (
        _RecordingStore, _default_session_specs, _valid_graph,
    )

    class _SessStore:
        def get(self, sid):
            return {"analysis": {}, "skill_specs": _default_session_specs()}

    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _SessStore())
    monkeypatch.setattr(activate_flow, "_create_temporal_schedule",
                        lambda *a, **k: None)
    store = _RecordingStore()
    r = activate_flow.activate_workflow(
        "s1", _valid_graph(), "daily at 9:00", ["dept"], [], "someone.else",
        tenant_id="t1", store=store, created_by="owner.a")
    assert r["ok"] is True, r
    sched = [c for c in store.calls if "INTO workflow_schedules" in c[0]]
    cols = sched[0][0].split("(", 1)[1].split(")", 1)[0].replace(" ", "").split(",")
    assert sched[0][1][cols.index("created_by")] == "owner.a"


def test_a_filter_rule_compiles_only_in_its_stated_direction():
    """"bỏ dòng huỷ" can be written as a condition on the rows to keep OR to remove: a
    filter with no stated ``keep`` is asked (never guessed as keep_rows — that would
    invert the result silently); ``keep: false`` removes the matching rows."""
    from services.runtime.ai._rule_params import rule_params

    header = ["Trạng thái", "Mã hàng"]

    def op(**rule):
        return {"kind": "transform", "description": "bỏ dòng huỷ",
                "rule": {"type": "filter", "columns": ["Trạng thái"], "operator": "eq",
                         "values": ["Hủy"], **rule}}

    assert rule_params("transform", op(), header) is None
    assert rule_params("transform", op(keep="yes"), header) is None
    dropped = rule_params("transform", op(keep=False), header)
    assert dropped == {"rules": [{"type": "drop_rows", "match": "all", "conditions": [
        {"column": "Trạng thái", "op": "==", "value": "Hủy"}]}]}
    kept = rule_params("transform", op(keep=True), header)
    assert kept["rules"][0]["type"] == "keep_rows"


def test_a_filter_without_a_direction_is_asked_not_composed():
    from services.runtime.ai.team_compose import compose_team_from_analysis
    from services.tests.test_teach_rec_pi_compose import _analysis, _transforms

    data = compose_team_from_analysis(_analysis([
        {"kind": "transform", "description": "bỏ hàng ngừng bán",
         "rule": {"type": "filter", "columns": ["Trạng thái hàng"], "operator": "eq",
                  "values": ["ngừng bán"]}}]), name="t")["data"]
    assert _transforms(data) == []
    assert [q["reason"] for q in data["rule_questions"]] == ["rule_not_executable"]


def test_the_rule_contract_offers_the_filter_direction():
    from services.runtime.ai._job_analyzer_schema_parts import RULE_EVIDENCE_SCHEMA

    assert RULE_EVIDENCE_SCHEMA["properties"]["keep"]["type"] == "boolean"
