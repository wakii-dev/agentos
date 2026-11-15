"""#2094 — a degrading read is optional at the doors only when it is genuinely a read, and a
``for_each`` never lets a degraded item pass for "nothing found" (``tools/mcp_soft_read``).

Pinned (red when the property is broken):
  * ``for_each`` counts a degraded child apart (status ``degraded``, ``report[].tool_error``),
    keeps its result in ``items`` and leaves it out of every ``gather``; an older history
    (``DEGRADED_PATCH`` not taken) keeps the old shape;
  * a usage is optional only when the recorded op kind is a read: a hand-stamped
    ``compiled_effects: "read"`` on a ``tool_call`` (or with no op kind) stays mandatory;
  * the publish gate refuses ``on_tool_error`` on a step whose effects resolve to a write;
  * both readiness doors read ONE helper (``mandatory_usages``);
  * a tool answer that merely carries a ``degraded`` field is not a degraded item.
No database.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import step_for_each as fe
from services.runtime.tools import mcp_credentials_resolve as resolve
from services.runtime.tools import mcp_requester_identity
from services.runtime.tools.mcp_gate import McpGateError, mcp_step_levels
from services.runtime.tools.mcp_soft_read import (DEGRADED_FIELD, TOOL_ERROR_FIELD,
                                                  declared_optional, degraded_output,
                                                  mandatory_usages)
from services.runtime.workflow_resolve import _resolve

STEP = {"id": "s01p", "type": "activity", "activity": "mcp_call",
        "for_each": {"over": "${s01.orders}", "on_item_error": "continue",
                     "gather": {"promos": "promotions"}},
        "inputs": {"step_id": "s01p", "server": "ict-order-read",
                   "arguments": {"orderCode": "${item}"}}}


def _each(answers, mark=True):
    """Run the shared runner: item i answers ``answers[i]`` (a dict) or raises it."""
    async def child(c, scope):
        answer = answers[int(c["id"].split("[")[1].rstrip("]"))]
        if isinstance(answer, Exception):
            raise answer
        return answer, None

    vars_ = {"s01": {"orders": [f"O{i}" for i in range(len(answers))]}}
    return asyncio.run(fe.run_items(STEP, vars_, _resolve, child, mark_degraded=mark))[0]


def _degraded(reason="sso_required"):
    """The ``mcp_call`` result of a degraded read (``_result``: flat output + envelope)."""
    out = degraded_output(reason)
    return {**out, "ok": True, "output": out, "server": "ict-order-read"}


def test_degraded_items_are_counted_apart_and_never_gathered():
    out = _each([_degraded(), {"promotions": ["P1"]}, _degraded("http"), RuntimeError("x")])
    assert (out["succeeded"], out["degraded"], out["failed"]) == (1, 2, 1)
    assert [r["status"] for r in out["report"]] == ["degraded", "succeeded", "degraded",
                                                    "failed"]
    assert [r.get("tool_error") for r in out["report"]][:3] == ["sso_required", None, "http"]
    assert out["promos"] == ["P1"]
    assert out["items"][0][TOOL_ERROR_FIELD] == "sso_required"  # ${s01p.items.0.tool_error}


def test_all_degraded_is_not_an_empty_success():
    out = _each([_degraded(), _degraded()])
    assert out["promos"] == [] and out["succeeded"] == 0 and out["degraded"] == 2


def test_a_tool_answer_with_its_own_degraded_field_is_a_success():
    """A health tool answering ``{"degraded": true}`` is data, not a degraded read."""
    answer = {"degraded": True, "promotions": ["P9"]}
    out = _each([{**answer, "ok": True, "output": answer}])
    assert (out["succeeded"], out["degraded"], out["promos"]) == (1, 0, ["P9"])


def test_an_older_history_keeps_the_old_shape():
    out = _each([_degraded()], mark=False)
    assert out["succeeded"] == 1 and "degraded" not in out
    assert out["report"] == [{"index": 0, "status": "succeeded"}]


def test_degraded_keys_match_the_sandbox_copies():
    assert (fe._DEGRADED_FIELD, fe._TOOL_ERROR_FIELD) == (DEGRADED_FIELD, TOOL_ERROR_FIELD)
    assert "degraded" in fe.RESULT_KEYS


def _compiled(op_kind, effects="read", degrade=True):
    step = {"id": "s1", "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": "s1", "server": "srv", "tool": "t", "idempotency": "none",
                       "compiled_effects": effects, "arguments": {}},
            "mcp_for": {"skill_id": "k", "skill_type": "fetch", "op_id": "o1",
                        "op_kind": op_kind}}
    if degrade:
        step["inputs"]["on_tool_error"] = "degrade"
    if op_kind is None:
        del step["mcp_for"]
    return step


@pytest.mark.parametrize(("op_kind", "effects", "optional"), [
    ("fetch", "read", True),        # the compiler's shape
    ("tool_call", "read", False),   # hand-stamped "read" on a write op
    (None, "read", False),          # no recorded op kind: fail-closed
    ("fetch", "write", False),      # stamp says write
])
def test_only_a_genuine_read_is_optional(op_kind, effects, optional):
    step = _compiled(op_kind, effects)
    assert declared_optional(step) is optional
    usages = resolve.definition_usages({"steps": [step]})
    assert bool(usages[0].get("optional")) is optional


@pytest.mark.parametrize("stamp", ["read", "write", None])
def test_the_publish_gate_refuses_a_degrading_write(stamp):
    """Whatever ``compiled_effects`` says (or none): a write never carries the declaration."""
    def lookup(server, tool):
        return {"effects": "write", "delegation_level": "L2", "destructive": False}

    step = _compiled("tool_call", stamp or "read")
    if stamp is None:
        del step["inputs"]["compiled_effects"]
    step["mcp_for"]["skill_type"] = "action"
    with pytest.raises(McpGateError, match="on_tool_error"):
        mcp_step_levels({"steps": [step]}, tool_lookup=lookup)
    del step["inputs"]["on_tool_error"]  # the same write without the declaration publishes
    mcp_step_levels({"steps": [step]}, tool_lookup=lookup)


def test_both_doors_read_the_one_helper(monkeypatch):
    """Behaviour, not text: each door asks the ONE helper which usages it must check."""
    from services.runtime.tools import mcp_soft_read

    assert mandatory_usages([{"usage_id": "a", "optional": True}, {"usage_id": "b"}]) == [
        {"usage_id": "b"}]
    asked: list[str] = []

    def spy(usages):
        asked.append("x")
        return []  # nothing mandatory: both doors must then pass without reading the DB

    monkeypatch.setattr(mcp_soft_read, "mandatory_usages", spy)
    definition = {"steps": [_compiled("fetch")]}
    mcp_requester_identity.assert_requester_identity(
        object(), tenant_id="t", workflow_id="w", definition=definition, identity_provider=None)
    monkeypatch.setattr(resolve, "usage_strategies", lambda *_a, **_k: {"srv": resolve.STRATEGY})
    assert resolve.missing_credentials(object(), tenant_id="t", workflow_id="w",
                                       definition=definition,
                                       scope=resolve.SCOPE_WORKFLOW) == []  # a door's scope
    assert len(asked) == 2


def test_pack_lint_and_data_flow_let_a_workflow_read_the_degrade_marks():
    """The signal is usable: a degrading read declares ``tool_error`` + ``degraded`` (pack
    result lint, data flow) and a ``for_each`` declares its ``degraded`` count."""
    from services.runtime.workforce_seed import data_flow, pack_checks

    keys = pack_checks.mcp_result_keys(_compiled("fetch"), {"output_schema": {
        "type": "object", "properties": {"x": {}}}})
    assert {"tool_error", "degraded", "x"} <= keys
    assert "degraded" in pack_checks.mcp_result_keys(STEP, None)
    assert data_flow.FOR_EACH_OUTPUTS["degraded"] == "number"
