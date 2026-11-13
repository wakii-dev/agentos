from __future__ import annotations

import pytest

from services.runtime.resolution_dag import ResolutionPlanError, plan_scoped_closure


def _step(step_id: str, deps=None, step_type: str = "ai_generated") -> dict:
    row = {"id": step_id, "type": step_type, "config": {"skill_spec": {}}}
    if deps is not ...:
        row["depends_on"] = deps
    return row


def test_union_of_producers_includes_complete_downstream_closure_in_definition_order():
    definition = {"steps": [
        _step("a", []), _step("b", []), _step("c", ["a"]),
        _step("d", ["b"]), _step("join", ["c", "d"]), _step("sink", ["join"]),
    ]}
    plan = plan_scoped_closure(definition, ["c", "d"])
    assert plan.step_ids == ("c", "d", "join", "sink")
    assert plan.dependencies == {
        "c": (), "d": (), "join": ("c", "d"), "sink": ("join",),
    }


def test_does_not_rerun_upstream_parent():
    plan = plan_scoped_closure(
        {"steps": [_step("source", []), _step("producer", ["source"]),
                   _step("consumer", ["producer"])]},
        ["producer"],
    )
    assert plan.step_ids == ("producer", "consumer")
    assert plan.dependencies["producer"] == ()


def test_legacy_definition_without_any_depends_on_is_linear():
    definition = {"steps": [
        _step("a", ...), _step("b", ...), _step("c", ...),
    ]}
    plan = plan_scoped_closure(definition, ["b"])
    assert plan.step_ids == ("b", "c")
    assert plan.dependencies == {"b": (), "c": ("b",)}


@pytest.mark.parametrize("definition,producer,message", [
    ({"steps": [_step("a", ["missing"])]}, "a", "missing step"),
    ({"steps": [_step("a", ["b"]), _step("b", ["a"])]}, "a", "cycle"),
    ({"steps": [_step("gate", [], "approval")]}, "gate", "unsupported"),
])
def test_invalid_or_unsupported_plan_fails_closed(definition, producer, message):
    with pytest.raises(ResolutionPlanError, match=message):
        plan_scoped_closure(definition, [producer])


def test_risky_ai_step_fails_closed():
    step = _step("publish", [])
    step["risky_action"] = True
    with pytest.raises(ResolutionPlanError, match="risky action"):
        plan_scoped_closure({"steps": [step]}, ["publish"])
