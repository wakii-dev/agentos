"""#3081: the names of ONE card whose pickers repeat per shop (SR-05.1, spec approval-picker-dropdown
R-7 / R-11).

AMS (TADS-68716, 11/12): on a two-shop card the pickers of shop 2 showed codes, shop 1's showed names.
Root: the names of EVERY pending card were looked up in one budget per ``GET /approvals`` call, and a
card opens one picker per shop. Now ``card_labels`` reads one approval, and the reads that card repeats
(the same definition, the same options source with the same arguments) are made once. Red when reverted:

  * the memo is not opened / the readers are not memoised   test_one_source_read_*, test_*_shared_*
  * the memo is kept after the call                         test_the_memo_is_gone_*
  * a failed read is shared as a success                    test_a_failed_shared_read_*
  * the picker's own route would keep a stale list          test_outside_a_memo_*
No database: the store, the definition and the blackboard are faked (as test_approval_repeat_options).
"""
from __future__ import annotations

import asyncio

import pytest

from services.api import _approval_labels as al
from services.api import _approval_options as ao
from services.api import _approval_read_memo as rm
from services.runtime import approval_amendments as amend
from services.runtime.tools.mcp_client_hub import McpCallError
from services.runtime.tools.mcp_options import Choice

SHOPS = 20
REPEAT = {"over": "${shops.rows_derived.0.list}", "key": "code", "start": 1, "max": 50}
REGION = {"server": "dsms-master-data", "tool": "Region", "items": "/items", "value": "code",
          "label": "name", "arguments": {"TenantName": "${tenant}"}}
AREA = {**REGION, "tool": "Area", "arguments": {"TenantName": "${tenant}", "Region": "${region{s}}"}}
LIST = [{"code": f"S{n}"} for n in range(1, SHOPS + 1)]
APPR = {"run_id": "r", "step_id": "approve", "approval_id": "ap", "status": "pending",
        "tenant_id": "t"}


def _suffix(k: int) -> str:
    return "" if k == 1 else f"_{k}"


#: the run's own suggestion of each shop's field, and the region each shop already has
BOARD = {"shops": {"rows_derived": [{"list": LIST}]}, "tenant": "flc", "sug": {
    **{f"region{_suffix(k)}": [f"R{k % 3}"] for k in range(1, SHOPS + 1)},
    **{f"area{_suffix(k)}": [f"A{k}"] for k in range(1, SHOPS + 1)}}}
EFFECTIVE = {f"region{_suffix(k)}": f"R{k % 3}" for k in range(1, SHOPS + 1)}


def _definition() -> dict:
    return {
        "inputs": [{"name": n, "type": "string", "required": False, "label": n.title()}
                   for n in ("region", "area", "tenant")],
        "steps": [{"id": "approve", "type": "approval", "editable_inputs": [
            {"name": "region", "repeat": REPEAT, "x-agentos-options-from": REGION,
             "suggested": "${sug.region{s}}"},
            {"name": "area", "repeat": REPEAT, "x-agentos-options-from": AREA,
             "suggested": "${sug.area{s}}"},
        ]}],
    }


class _Store:
    def get_run(self, run_id):
        return {"run_id": run_id, "tenant_id": "t", "inputs": {}}

    def list_steps(self, run_id):
        return []


@pytest.fixture
def source(monkeypatch):
    """The options source (the leaf the real ``_tool_choices`` ends in), counted per call."""
    from services.runtime.ai import chat_run_followup
    from services.runtime.workers import membership

    al._CACHE.clear()  # noqa: SLF001
    reads: list[tuple[str, tuple]] = []
    monkeypatch.setattr(ao, "_definition", lambda store, run: _definition())
    monkeypatch.setattr(amend, "effective_inputs", lambda store, run: dict(EFFECTIVE))
    monkeypatch.setattr(chat_run_followup, "blackboard", lambda d, r, s: (dict(BOARD), None))
    monkeypatch.setattr(membership, "worker_of_run", lambda store, run_id: "w")

    async def read(store, raw, *, tenant_id, query, token, sub, worker_id=None, bound=None,
                   owner_of=None):
        reads.append((raw["tool"], tuple(sorted((bound or {}).items()))))
        await asyncio.sleep(0.01)  # a real source takes time: concurrent callers overlap here
        every = [Choice(f"R{n}", f"Region {n}") for n in range(3)]
        every += [Choice(f"A{n}", f"Area {n}") for n in range(1, SHOPS + 1)]
        return every

    # the same wrapper the production reader carries
    monkeypatch.setattr(ao, "_tool_choices", rm.memoized_async(rm.source_key)(read))
    return reads


def _labels() -> dict:
    return asyncio.run(al.card_labels(_Store(), dict(APPR), token="tok", sub="alice"))


def test_every_shop_of_a_twenty_shop_card_gets_its_names(source):
    labels = _labels()
    for k in range(1, SHOPS + 1):
        assert labels[f"region{_suffix(k)}"] == {f"R{k % 3}": f"Region {k % 3}"}, k
        assert labels[f"area{_suffix(k)}"] == {f"A{k}": f"Area {k}"}, k


def test_one_source_read_per_distinct_list_not_one_per_shop(source):
    _labels()
    # region: one list for all 20 shops; area: one list per parent region value (3), not per shop
    assert sorted(set(source)) == sorted(source), "a read was repeated"
    assert len(source) == 1 + 3, source


def test_the_pickers_read_the_card_definition_once(source, monkeypatch):
    seen: list = []
    real = ao._definition
    monkeypatch.setattr(ao, "_definition", lambda store, run: seen.append(1) or real(store, run))
    _labels()
    # one read to build the card's inputs + one for ALL 40 lookups (2 inputs x 20 shops)
    assert len(seen) == 2


def test_the_memo_is_gone_after_the_call(source):
    _labels()
    assert rm._CURRENT.get() is None  # noqa: SLF001
    al._CACHE.clear()  # noqa: SLF001
    before = len(source)
    _labels()
    assert len(source) == 2 * before  # the next call reads the sources again, not a kept list


def test_outside_a_memo_every_call_reads_again(monkeypatch):
    """The picker's own ``/options`` route runs without a memo: it must never see a kept list."""
    calls: list = []

    @rm.memoized_async(rm.source_key)
    async def read(store, raw, *, tenant_id, query, token, sub, worker_id=None, bound=None):
        calls.append(query)
        return [Choice("a", "A")]

    async def twice():
        await read(None, {"tool": "t"}, tenant_id="t", query="x", token=None, sub="u")
        await read(None, {"tool": "t"}, tenant_id="t", query="x", token=None, sub="u")

    asyncio.run(twice())
    assert calls == ["x", "x"]


def test_a_failed_shared_read_fails_for_every_caller_and_is_not_kept(monkeypatch):
    calls: list = []

    @rm.memoized_async(rm.source_key)
    async def read(store, raw, *, tenant_id, query, token, sub, worker_id=None, bound=None):
        calls.append(1)
        await asyncio.sleep(0.01)
        raise McpCallError("down")

    async def run():
        memo = rm.ReadMemo()
        with rm.using(memo):
            outcomes = await asyncio.gather(*[
                read(None, {"tool": "t"}, tenant_id="t", query="", token=None, sub="u")
                for _ in range(3)], return_exceptions=True)
        await memo.close()
        return outcomes

    outcomes = asyncio.run(run())
    assert len(calls) == 1 and all(isinstance(o, McpCallError) for o in outcomes)


def test_a_caller_that_times_out_does_not_cancel_the_read_the_others_wait_for():
    async def run():
        memo = rm.ReadMemo()
        started: list = []

        async def slow():
            started.append(1)
            await asyncio.sleep(0.1)
            return "list"

        first = asyncio.ensure_future(asyncio.wait_for(memo.once("k", slow), 0.01))
        second = asyncio.ensure_future(memo.once("k", slow))
        done = await asyncio.gather(first, second, return_exceptions=True)
        await memo.close()
        return started, done

    started, done = asyncio.run(run())
    assert started == [1]
    assert isinstance(done[0], asyncio.TimeoutError) and done[1] == "list"


def test_the_production_readers_carry_the_memo():
    """Red when a decorator is dropped: the readers every lookup of a card repeats."""
    for name in ("_context", "_board", "_bound", "_tool_choices", "prefilled_values"):
        assert hasattr(getattr(ao, name), "__wrapped__"), name


def test_a_card_with_more_pickers_than_one_budget_still_names_them_all(source, monkeypatch):
    """The cap is per approval and counts lookups: 20 shops x 2 inputs is far below it."""
    assert 2 * SHOPS < al.MAX_LOOKUPS
    assert len(_labels()) == 2 * SHOPS
