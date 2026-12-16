"""``for_each.batch`` — a list longer than a read tool's cap is read in groups and merged
(spec ``cowork-folder-transfer`` R-8). Red when the key stops cutting, loses or repeats an
item, or when a group and a per-item acting person can be combined."""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import step_for_each as fe
from services.runtime.workflow_resolve import _resolve

CAP = 500


def _step(**loop) -> dict:
    return {"id": "s_read", "type": "activity", "activity": "mcp_call",
            "for_each": {"over": "${s01.files.*.code}", "batch": CAP,
                         "gather": {"people": "output.people"}, **loop},
            "inputs": {"step_id": "s_read", "server": "hr", "tool": "people",
                       "arguments": {"codes": "${item}"}}}


def _files(n: int) -> dict:
    return {"s01": {"files": [{"code": f"{i:05d}"} for i in range(n)]}}


@pytest.mark.parametrize("total, calls", [(1, 1), (500, 1), (501, 2), (1100, 3)])
def test_a_list_over_the_cap_is_read_in_groups_and_merged(total, calls):
    asked: list[list[str]] = []

    async def tool(child, scope):
        codes = _resolve(child["inputs"]["arguments"], scope)["codes"]
        assert len(codes) <= CAP
        asked.append(codes)
        return {"output": {"people": [{"code": c, "name": f"NV {c}"} for c in codes]}}, None

    out, _ = asyncio.run(fe.run_items(_step(), _files(total), _resolve, tool))

    assert len(asked) == out["count"] == calls
    assert [p["code"] for p in out["people"]] == [f"{i:05d}" for i in range(total)]


def test_one_group_that_fails_fails_the_read():
    async def tool(child, scope):
        if child["id"].endswith("[1]"):
            raise RuntimeError("tool refused")
        return {"output": {"people": []}}, None

    with pytest.raises(fe.ForEachError, match=r"1/3 item\(s\) failed"):
        asyncio.run(fe.run_items(_step(), _files(1100), _resolve, tool))


def test_max_items_bounds_the_calls():
    with pytest.raises(fe.ForEachError, match="more than max_items 2"):
        fe.resolve_items(_step(max_items=2), _files(1100), _resolve)


@pytest.mark.parametrize("loop", [
    {"batch": 0}, {"batch": 1001}, {"batch": True}, {"batch": "500"}, {"batch": None},
    {"actor_from": "${item.owner}"}])
def test_a_bad_batch_is_refused_at_install(loop):
    assert fe.config_problems(_step(**loop))


def test_a_loop_without_the_key_still_runs_per_item():
    step = _step()
    del step["for_each"]["batch"]
    assert fe.resolve_items(step, _files(3), _resolve) == ["00000", "00001", "00002"]
