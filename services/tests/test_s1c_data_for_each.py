"""S1c-data — step-level ``for_each`` (pilot W1-03#2 "nhắc từng ticket", W1-01#1.2).

Semantics are pinned on the shared runner (``step_for_each.run_items``) and on BOTH
engine adapters: the dev executor end-to-end on PG (each child through the real
``Executor._run_step``) and the Temporal adapter (``run_on_temporal``) over a host whose
``_execute_step`` records what it was asked to dispatch.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import step_for_each as fe
from services.runtime.workflow_resolve import _resolve

STEP = {"id": "s02_comment", "type": "activity", "activity": "mcp_call",
        "for_each": {"over": "${s01.issues}"},
        "inputs": {"step_id": "s02_comment", "server": "jira-confluence",
                   "arguments": {"issue_key": "${item.key}"}}}
ISSUES = [{"key": "AMS-1"}, {"key": "AMS-2"}, {"key": "AMS-3"}]


def _run(step, vars_, child):
    return asyncio.run(fe.run_items(step, vars_, _resolve, child))


def test_every_item_runs_in_order_with_its_own_id_and_the_usage_id_kept():
    seen = []

    async def child(c, scope):
        seen.append((c["id"], c["inputs"]["step_id"], c["inputs"]["usage_id"],
                     _resolve(c["inputs"]["arguments"], scope)["issue_key"]))
        return {"comment_id": c["id"]}, None

    out, control = _run(STEP, {"s01": {"issues": ISSUES}}, child)
    assert control is None
    assert seen == [(f"s02_comment[{i}]", f"s02_comment[{i}]", "s02_comment", k["key"])
                    for i, k in enumerate(ISSUES)]
    assert out["count"] == out["succeeded"] == 3 and out["failed"] == 0
    assert [r["comment_id"] for r in out["items"]] == [f"s02_comment[{i}]" for i in range(3)]


def test_items_do_not_leak_into_each_other_or_the_run():
    vars_ = {"s01": {"issues": ISSUES}}

    async def child(c, scope):
        scope["leak"] = c["id"]
        return {"ok": True}, None

    _run(STEP, vars_, child)
    assert "leak" not in vars_ and "item" not in vars_


def test_empty_list_is_a_success_with_zero_items():
    async def child(c, scope):  # pragma: no cover - must not run
        raise AssertionError("no item")

    out, _ = _run(STEP, {"s01": {"issues": []}}, child)
    assert out == {"items": [], "count": 0, "succeeded": 0, "failed": 0, "skipped": 0,
                   "degraded": 0, "report": []}


@pytest.mark.parametrize("value", [None, "AMS-1", {"key": "AMS-1"}])
def test_a_non_list_fails_loud(value):
    async def child(c, scope):  # pragma: no cover
        raise AssertionError

    with pytest.raises(fe.ForEachError, match="not a list"):
        _run(STEP, {"s01": {"issues": value}}, child)


def test_more_than_max_items_runs_nothing():
    calls = []

    async def child(c, scope):
        calls.append(c["id"])
        return {}, None

    step = {**STEP, "for_each": {"over": "${s01.issues}", "max_items": 2}}
    with pytest.raises(fe.ForEachError, match="more than max_items 2"):
        _run(step, {"s01": {"issues": ISSUES}}, child)
    assert calls == []


def _flaky(bad_index):
    async def child(c, scope):
        if c["id"].endswith(f"[{bad_index}]"):
            raise RuntimeError("tool refused")
        return {"ok": True}, None
    return child


def test_on_item_error_fail_runs_all_then_fails_naming_the_item():
    with pytest.raises(fe.ForEachError, match=r"1/3 item\(s\) failed.*'index': 1"):
        _run(STEP, {"s01": {"issues": ISSUES}}, _flaky(1))


def test_on_item_error_continue_keeps_the_partial_result():
    step = {**STEP, "for_each": {"over": "${s01.issues}", "on_item_error": "continue"}}
    out, _ = _run(step, {"s01": {"issues": ISSUES}}, _flaky(1))
    assert (out["succeeded"], out["failed"]) == (2, 1)
    assert out["items"][1] is None and out["report"][1]["status"] == "failed"
    assert "tool refused" in out["report"][1]["error"]


def test_a_guard_skipped_item_counts_as_skipped():
    async def child(c, scope):
        return ({"skipped": True} if scope["item"]["key"] == "AMS-2" else {"ok": 1}), None

    out, _ = _run(STEP, {"s01": {"issues": ISSUES}}, child)
    assert (out["succeeded"], out["skipped"]) == (2, 1)


def test_a_cancellation_is_never_an_item_error():
    class CancelledError(Exception):  # temporalio's is an Exception subclass, same name
        pass

    async def child(c, scope):
        raise CancelledError()

    with pytest.raises(CancelledError):
        _run(STEP, {"s01": {"issues": ISSUES}}, child)


@pytest.mark.parametrize(("patch", "match"), [
    ({"for_each": {"over": "s01.issues"}}, "over must be one"),
    ({"for_each": {"over": "${s01.issues}", "max_items": 500}}, "max_items"),
    ({"for_each": {"over": "${s01.issues}", "as": "Item"}}, "as must match"),
    ({"for_each": {"over": "${s01.issues}", "on_item_error": "skip"}}, "on_item_error"),
    ({"for_each": {"over": "${s01.issues}", "parallel": 2}}, "unknown key"),
    ({"type": "approval"}, "runs once, never per item"),
])
def test_static_shape_problems(patch, match):
    assert any(match in p for p in fe.config_problems({**STEP, **patch}))


# ── Temporal adapter ─────────────────────────────────────────────────────────


class _Host:
    def __init__(self):
        self.dispatched = []

    async def _execute_step(self, step, vars_, outputs, **kw):
        self.dispatched.append((step["id"], vars_["item"]["key"], sorted(kw)))
        vars_[step["id"]] = outputs[step["id"]] = {"comment_id": step["id"]}
        return "continue"


@pytest.fixture()
def parent_rows(monkeypatch):
    """The workflow seams ``run_on_temporal`` uses for the parent row (P1-1): a NEW run
    (``patched`` → True unless the test flips ``rows["patched"]``) whose activities are
    recorded instead of scheduled."""
    from temporalio import workflow

    rows: dict = {"patched": True, "calls": []}

    async def execute_activity(name, *, args, **kw):
        rows["calls"].append((name, args))

    monkeypatch.setattr(workflow, "patched", lambda pid: pid == fe.PARENT_ROW_PATCH
                        and rows["patched"])
    monkeypatch.setattr(workflow, "execute_activity", execute_activity)
    return rows


def test_temporal_adapter_dispatches_each_child_and_binds_the_collected_result(parent_rows):
    host, vars_, outputs = _Host(), {"s01": {"issues": ISSUES[:2]}}, {}
    ctl = asyncio.run(fe.run_on_temporal(host, STEP, vars_, outputs, resolve=_resolve,
                                         run_id="r1", inputs={}, guard=None,
                                         fail_loud_refs=True, route_fetch=False,
                                         fetch_task_queue=""))
    assert ctl == "continue"
    assert [d[:2] for d in host.dispatched] == [("s02_comment[0]", "AMS-1"),
                                               ("s02_comment[1]", "AMS-2")]
    assert outputs["s02_comment"]["count"] == 2
    assert vars_["s02_comment"]["items"][1] == {"comment_id": "s02_comment[1]"}
    assert "s02_comment[0]" not in vars_  # children live on the item copy only


def test_temporal_adapter_maps_a_for_each_error_to_a_terminal_application_error(parent_rows):
    from temporalio.exceptions import ApplicationError

    with pytest.raises(ApplicationError) as exc:
        asyncio.run(fe.run_on_temporal(_Host(), STEP, {"s01": {"issues": "x"}}, {},
                                       resolve=_resolve, run_id="r1"))
    assert exc.value.non_retryable and exc.value.type == "FOR_EACH"
    # the parent row records the failure, as the dev executor's _run_step does
    [(name, args)] = parent_rows["calls"]
    assert name == fe.PARENT_ROW_ACTIVITY
    assert args[:4] == ["r1", "s02_comment", "activity", "failed"] and args[4] is None
    assert "not a list" in args[5]


def test_temporal_adapter_records_the_parent_row_with_the_gathered_result(parent_rows):
    """Review P1-1: the parent's run_steps row carries the collected result incl.
    ``gather`` (dev-executor shape). RED when ``_record_parent_row`` is removed."""
    step = {**STEP, "for_each": {**STEP["for_each"], "gather": {"ids": "comment_id"}}}
    outputs: dict = {}
    asyncio.run(fe.run_on_temporal(_Host(), step, {"s01": {"issues": ISSUES[:2]}}, outputs,
                                   resolve=_resolve, run_id="r1"))
    [(name, args)] = parent_rows["calls"]
    assert name == "record_step_row" and args[:4] == ["r1", "s02_comment", "activity",
                                                      "succeeded"]
    assert args[4] == outputs["s02_comment"] and args[5] is None
    assert args[4]["ids"] == ["s02_comment[0]", "s02_comment[1]"]


def test_a_run_recorded_before_the_parent_row_patch_schedules_no_activity(parent_rows):
    parent_rows["patched"] = False  # replaying an older history: same commands as then
    outputs: dict = {}
    asyncio.run(fe.run_on_temporal(_Host(), STEP, {"s01": {"issues": ISSUES[:1]}}, outputs,
                                   resolve=_resolve, run_id="r1"))
    assert parent_rows["calls"] == [] and outputs["s02_comment"]["count"] == 1


def test_the_temporal_dispatcher_routes_a_for_each_step(monkeypatch):
    """``RunWorkflow._execute_step`` hands a for_each step to the adapter (wiring)."""
    from services.runtime import workflow as wf_mod

    seen = {}

    async def fake(host, step, vars_, outputs, **kw):
        seen["step"], seen["kw"] = step["id"], sorted(kw)
        return "continue"

    monkeypatch.setattr(wf_mod, "run_for_each_on_temporal", fake)
    # a NEW run (S1c-fix D-1: the dispatch is gated by workflow.patched(FOR_EACH_PATCH))
    monkeypatch.setattr(wf_mod.workflow, "patched", lambda patch_id: True)
    ctl = asyncio.run(wf_mod.RunWorkflow._execute_step(
        object(), STEP, {}, {}, run_id="r", inputs={}, guard=None, fail_loud_refs=True,
        route_fetch=False, fetch_task_queue=""))
    assert ctl == "continue" and seen["step"] == "s02_comment"
    assert "resolve" in seen["kw"]


# ── dev executor, end to end on PG ───────────────────────────────────────────


def test_dev_executor_runs_each_item_through_its_own_run_step(pg_store, tmp_path,
                                                              monkeypatch):
    from services.runtime import activities
    from services.runtime.dsl import parse_workflow
    from services.runtime.executor import Executor

    got = []

    async def search(ctx, **inputs):
        return {"issues": ISSUES}

    async def comment(ctx, **inputs):
        got.append((inputs["step_id"], inputs["usage_id"], inputs["arguments"]["issue_key"]))
        return {"comment_id": f"c-{inputs['arguments']['issue_key']}"}

    monkeypatch.setitem(activities.REGISTRY, "t_search", search)
    monkeypatch.setitem(activities.REGISTRY, "t_comment", comment)
    wf = parse_workflow({
        "id": "wf_s1c_for_each", "name": "s1c", "steps": [
            {"id": "s01", "type": "activity", "activity": "t_search", "depends_on": []},
            {"id": "s02_comment", "type": "activity", "activity": "t_comment",
             "depends_on": ["s01"], "guard": "item.key != 'AMS-3'",
             "for_each": {"over": "${s01.issues}"},
             "inputs": {"step_id": "s02_comment", "arguments": {"issue_key": "${item.key}"}}},
            {"id": "s03", "type": "activity", "activity": "t_search", "depends_on":
             ["s02_comment"], "guard": "s02_comment.succeeded == 2"}]})
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name, tenant_id) VALUES (%s, %s, %s) "
                          "ON CONFLICT (id) DO NOTHING", (wf.id, wf.name, "fptshop"))
        c.commit()
    run_id = asyncio.run(Executor(pg_store, tmp_path).run_sync(wf, {}))
    run = pg_store.get_run(run_id)
    assert run["status"] == "succeeded", run.get("error")
    assert got == [("s02_comment[0]", "s02_comment", "AMS-1"),
                   ("s02_comment[1]", "s02_comment", "AMS-2")]
    steps = {s["step_id"]: s["status"] for s in pg_store.list_steps(run_id)}
    assert steps["s02_comment[2]"] == "skipped" and steps["s02_comment"] == "succeeded"
    assert steps["s03"] == "succeeded"  # downstream guard read the collected result
