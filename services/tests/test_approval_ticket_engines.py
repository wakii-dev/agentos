"""Both approval-creating engines put the ticket card on the approval they mint
(spec ams-approval-card-ticket-info R-2, D-3 a, AD-1/AD-12).

  * Temporal: activity ``record_governed_approval_step`` → ``approval_payload(step_id=…)``
    → ``approval_ticket.enrich_card`` (the reopen path ``_settle_amendments`` goes through
    the same activity, so it is covered by this one call site).
  * In-process: ``executor_governance.handle_approval`` and ``settle_in_process`` (re-opened
    card) → ``enrich_card_for`` → ``enrich_card``.

Pure (no PG): ``enrich_card`` is replaced by a recorder; red when a call site is reverted.
"""
from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace

import pytest

from services.runtime import approval_ticket as ticket
from services.runtime import executor_governance as gov
from services.runtime.approval_card_enrich import enrich_card_for
from services.runtime.dsl import WorkflowStep

CARD = {"title": "Cấp quyền", "ticket_view": {"issue_key": "AMS-7"}}


@pytest.fixture
def calls(monkeypatch):
    seen: list[dict] = []

    async def _enrich(store, run_id, payload, **kw):
        seen.append({"store": store, "run_id": run_id, "payload": dict(payload or {}), **kw})
        return {**(payload or {}), **CARD}

    monkeypatch.setattr(ticket, "enrich_card", _enrich)
    return seen


def _step(**kw):
    return WorkflowStep(id="s_ok", type="approval", approver_role="r",
                        title="Lấy duyệt: Cấp quyền", payload={"summary": "s"}, **kw)


def test_the_temporal_activity_passes_its_step_id_to_the_payload_builder():
    from services.runtime import workflow

    src = inspect.getsource(workflow.record_governed_approval_step)
    assert "approval_payload(store, run_id, payload, summary=summary, step_id=step_id)" in src


def test_approval_payload_enriches_with_the_step_id(calls):
    from services.runtime.directory.approval_payload import approval_payload

    store = SimpleNamespace(get_run=lambda _r: None)
    out = asyncio.run(approval_payload(store, "run_1", {"a": 1}, summary="sum",
                                       step_id="s_ok"))
    assert out["title"] == CARD["title"] and out["ticket_view"] == CARD["ticket_view"]
    assert out["summary"] == "sum" and out["a"] == 1
    assert calls[0]["step_id"] == "s_ok" and calls[0]["run_id"] == "run_1"
    assert calls[0]["store"] is store and calls[0]["payload"]["summary"] == "sum"


def test_enrich_card_for_hands_over_step_and_definition(calls):
    store = object()
    ex = SimpleNamespace(store=store)
    wf = SimpleNamespace(model_dump=lambda **kw: {"domain": "ams", "steps": []})
    out = asyncio.run(enrich_card_for(ex, wf, _step(), SimpleNamespace(run_id="r1"),
                                          {"x": 1}))
    assert out["x"] == 1 and out["ticket_view"] == CARD["ticket_view"]
    c = calls[0]
    assert c["store"] is store and c["run_id"] == "r1" and c["step_id"] == "s_ok"
    assert c["step"]["id"] == "s_ok" and c["step"]["title"] == "Lấy duyệt: Cấp quyền"
    assert c["definition"] == {"domain": "ams", "steps": []}


def test_enrich_card_for_survives_a_definition_that_cannot_be_dumped(calls):
    class _WF:  # test doubles in the suite are plain objects
        approver_role = "r"

    asyncio.run(enrich_card_for(SimpleNamespace(store=None), _WF(), _step(),
                                    SimpleNamespace(run_id="r1"), {}))
    assert calls[0]["definition"] is None and calls[0]["step"]["id"] == "s_ok"


def _executor():
    return SimpleNamespace(
        store=SimpleNamespace(set_run_status=lambda *a: None),
        _resolve_value=lambda v, _vars: v,
        _guard_verdict=lambda *_a: None,
        _insert_approval_contribution=lambda *a: None,
    )


def test_handle_approval_creates_the_approval_with_the_enriched_payload(calls, monkeypatch):
    minted: list[dict] = []

    def _evaluate(_ex, _step, _ctx, *, approver_role, payload):
        minted.append(payload)
        return True, "ap1", None  # auto-approved: no bus wait

    monkeypatch.setattr(gov, "evaluate_and_maybe_auto_approve", _evaluate)

    def _boom(**_kw):
        raise RuntimeError("no narrative here")  # fail-soft path, not under test

    monkeypatch.setattr("services.runtime.ai.narratives.generate_narrative", _boom)
    ctx = SimpleNamespace(run_id="r1", vars={}, inputs={})
    wf = SimpleNamespace(approver_role="r")
    out = asyncio.run(gov.handle_approval(_executor(), wf, _step(), ctx,
                                          SimpleNamespace(AWAITING_APPROVAL=1, RUNNING=2)))
    assert out["status"] == "approved"
    assert minted[0]["title"] == CARD["title"]
    assert minted[0]["ticket_view"] == CARD["ticket_view"]
    assert calls[0]["run_id"] == "r1" and calls[0]["step_id"] == "s_ok"


def test_a_reopened_in_process_card_is_enriched_too(calls, monkeypatch):
    from services.runtime import approval_amendments as am
    from services.runtime import bus as bus_mod

    minted: list[dict] = []
    verdicts = iter(["Giá trị sai", None])
    monkeypatch.setattr(am, "editable_entries", lambda _s: [object()])
    monkeypatch.setattr(am, "rows_for", lambda _st, **_k: [{"input": "a", "new": "b"}])
    monkeypatch.setattr(am, "dependent_steps", lambda *_a: [])
    monkeypatch.setattr(am, "recheck_problem", lambda *_a: next(verdicts))

    def _evaluate(_ex, _step, _ctx, *, approver_role, payload):
        minted.append(payload)
        return False, "ap2", None

    monkeypatch.setattr(gov, "evaluate_and_maybe_auto_approve", _evaluate)

    async def _wait(_name):
        return {"status": "approved", "decided_by": "u"}

    monkeypatch.setattr(bus_mod.bus, "wait", _wait)
    step = _step(editable_inputs=["a"])
    wf = SimpleNamespace(steps=[step], approver_role="r")
    ex = _executor()
    ctx = SimpleNamespace(run_id="r1", vars={}, inputs={})
    status = SimpleNamespace(AWAITING_APPROVAL=SimpleNamespace(value="x"),
                             RUNNING=SimpleNamespace(value="y"))
    approval_id, decision = asyncio.run(
        am.settle_in_process(ex, wf, step, ctx, "ap1", {"status": "approved"}, status))
    assert approval_id == "ap2" and decision["status"] == "approved"
    assert minted[0][am.PROBLEM_KEY] == "Giá trị sai"
    assert minted[0]["title"] == CARD["title"]
    assert minted[0]["ticket_view"] == CARD["ticket_view"]
