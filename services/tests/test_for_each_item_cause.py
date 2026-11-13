"""#2021 — a ``for_each`` item's ``report[].error`` is the typed cause, not the wrapper.

UAT run run_088616452e344830 (INC-08.1): items ``s01a[0]``/``s01a[1]`` failed with
``McpCallActivityError`` "… chưa nhận được phiên đăng nhập công ty …, đăng nhập lại …", but on
Temporal the dispatcher raises the ``ActivityError`` WRAPPER, so the report said
"ActivityError: Activity task failed" and the pack's unresolved line told AMS to look the
order up again instead of signing in again. RED when ``run_items`` goes back to
``f"{type(exc).__name__}: {exc}"`` or ``run_on_temporal`` stops passing the describer.
"""
from __future__ import annotations

import asyncio

import pytest
from temporalio.exceptions import ActivityError, ApplicationError

from services.runtime import step_for_each as fe
from services.runtime.workflow_resolve import _resolve

STEP = {"id": "s01a", "type": "ai_generated", "for_each": {
    "over": "${s00.codes}", "as": "order", "on_item_error": "continue"}}
VARS = {"s00": {"codes": ["A1", "A2"]}}
RELOGIN = ("FPTShop — đọc đơn hàng và thanh toán chưa nhận được phiên đăng nhập công ty hiện "
           "tại của anh chị, thường do phiên đã cũ. Anh chị đăng xuất rồi đăng nhập lại.")


def _wrapped() -> ActivityError:
    """What ``workflow.execute_activity`` raises when the activity raised McpCallActivityError."""
    err = ActivityError("Activity task failed", scheduled_event_id=5, started_event_id=6,
                        identity="w", activity_type="mcp_call", activity_id="1",
                        retry_state=None)
    err.__cause__ = ApplicationError(RELOGIN, type="McpCallActivityError", non_retryable=True)
    return err


async def _child(c, scope):
    raise _wrapped()


def test_an_item_error_reports_the_typed_cause_not_the_activity_wrapper():
    out, _ = asyncio.run(fe.run_items(STEP, dict(VARS), _resolve, _child))
    assert out["failed"] == 2
    errors = [r["error"] for r in out["report"]]
    assert errors == [f"McpCallActivityError: {RELOGIN}"] * 2, errors
    assert all("Activity task failed" not in e for e in errors)


def test_a_plain_exception_keeps_type_and_message():  # dev executor: the raw cause
    assert fe.describe_item_error(KeyError("x")) == "KeyError: 'x'"


class _Host:
    async def _execute_step(self, step, vars_, outputs, **kw):
        raise _wrapped()


@pytest.fixture()
def patches(monkeypatch):
    from temporalio import workflow

    state = {"on": {fe.ITEM_CAUSE_PATCH}}

    async def execute_activity(name, *, args, **kw):
        return None

    monkeypatch.setattr(workflow, "patched", lambda pid: pid in state["on"])
    monkeypatch.setattr(workflow, "execute_activity", execute_activity)
    return state


def _temporal_errors() -> list[str]:
    outputs: dict = {}
    asyncio.run(fe.run_on_temporal(_Host(), STEP, dict(VARS), outputs, resolve=_resolve,
                                   run_id="r1"))
    return [r["error"] for r in outputs["s01a"]["report"]]


def test_temporal_adapter_reports_the_cause_on_a_new_run(patches):
    assert _temporal_errors() == [f"McpCallActivityError: {RELOGIN}"] * 2


def test_a_run_recorded_before_the_patch_replays_the_old_text(patches):
    patches["on"] = set()  # older history: the step result it recorded is unchanged
    assert _temporal_errors() == ["ActivityError: Activity task failed"] * 2
