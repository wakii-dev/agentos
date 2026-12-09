"""#2239 R-2 — a hand folded into an existing one says so on the step result.

Offline (no PG): the store-touching seams of ``activities.handoff.start_handoff`` are
replaced with fakes so the decision body itself (reuse branch vs mint branch) runs, and
both engines' step results are checked for ``reused`` / ``reuse_reason`` / ``child_status``.
The PG-backed reuse rules stay pinned in ``test_dwf_handoff.py``.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

TENANT = "fptshop"
PARENT = {"run_id": "run_p", "tenant_id": TENANT, "workflow_id": "wf_a",
          "inputs_json": {"_on_behalf_of": "sub-1"}, "started_at": None, "workspace": ""}
FOUND = {"spawn_key": "k_old", "run_id": "run_old", "dispatched_at": "2026-11-17T00:00:00Z",
         "item_version": "", "status": "succeeded", "inputs_json": {"ticket": "T-1"},
         "outcome": None}


class _Store:
    def __init__(self) -> None:
        self.audits: list[dict] = []

    def audit(self, **kw) -> None:
        self.audits.append(kw)


@pytest.fixture
def seams(monkeypatch):
    """Fake every store read of ``start_handoff`` except the reuse decision itself."""
    from services.runtime import factory_metrics
    from services.runtime.activities import handoff
    from services.runtime.intent import run_input_derive
    from services.runtime.triggers import spawn, targets

    state: dict = {"found": None, "minted": []}
    monkeypatch.setattr(handoff, "_run_row", lambda _s, _r: dict(PARENT))
    monkeypatch.setattr(handoff, "allowed_target", lambda _p, t, _t: t)
    monkeypatch.setattr(handoff, "tenant_instance", lambda _s, t, _t: t)
    monkeypatch.setattr(handoff, "ancestor_workflows", lambda _s, _p: ["wf_a"])
    monkeypatch.setattr(handoff, "_hold_system_fault", lambda *_a: None)  # ledger read: PG only
    from services.runtime.activities import handoff_takeover
    monkeypatch.setattr(handoff_takeover, "takeover", lambda *_a, **_k: ())  # chain read: PG only
    monkeypatch.setattr(handoff, "acting_subject", lambda _p: "sub-1")
    monkeypatch.setattr(handoff, "latest_hand", lambda *_a, **_k: state["found"])
    monkeypatch.setattr(targets, "load_target", lambda _s, t: SimpleNamespace(
        id=t, worker_id="wk", tenant_id=TENANT, definition={"inputs": []}))
    monkeypatch.setattr(run_input_derive, "prepare_handoff", lambda _s, _t, given, **_k:
                        SimpleNamespace(inputs=dict(given), reasons=[]))
    monkeypatch.setattr(targets, "assert_target_runnable", lambda *_a, **_k: None)
    monkeypatch.setattr(targets, "check_declared_inputs", lambda *_a, **_k: None)
    monkeypatch.setattr(factory_metrics, "record_run", lambda **_k: None)

    def mint(_store, *, key, workflow_id, inputs, **_kw):
        state["minted"].append(key)
        return spawn.SpawnedRun(key, "run_new", workflow_id, dict(inputs),
                                dispatched=False, created=len(state["minted"]) == 1)

    monkeypatch.setattr(spawn, "mint_spawned_run", mint)
    return state


def _start(item_version: str = "") -> dict:
    from services.runtime.activities.handoff import start_handoff

    payload = {"parent_run_id": "run_p", "step_id": "s04e", "target_workflow": "wf_b",
               "inputs": {"ticket": "T-1"}, "item_key": "T-1:conclusion"}
    if item_version:
        payload["item_version"] = item_version
    return start_handoff(_Store(), payload)


def test_a_reused_hand_says_so_with_its_reason_and_child_status(seams):
    seams["found"] = dict(FOUND)
    out = _start()
    assert out["run_id"] == "run_old" and seams["minted"] == []
    assert out["reused"] is True
    assert out["reuse_reason"] == "no_version"
    assert out["child_status"] == "succeeded"


def test_an_activity_retry_finding_its_own_hand_is_not_reused(seams):
    """The activity minted, then was retried (worker lost the result): ``latest_hand``
    finds THIS step's own run (``live``) — that is not a hand folded into another one."""
    from services.runtime.activities.handoff import ORIGIN
    from services.runtime.triggers.spawn import spawn_key

    own = spawn_key(ORIGIN, "run_p", "s04e", "T-1:conclusion")
    seams["found"] = {**FOUND, "spawn_key": own, "run_id": "run_new", "status": "running"}
    out = _start()
    assert out["run_id"] == "run_new" and seams["minted"] == []
    assert out["reused"] is False and "reuse_reason" not in out


def test_a_minted_hand_is_not_reused_also_on_its_idempotent_replay(seams):
    first = _start()
    replay = _start()                        # same spawn key: this step's own hand again
    assert first["run_id"] == replay["run_id"] == "run_new"
    assert first["reused"] is False and replay["reused"] is False
    assert "reuse_reason" not in first and "child_status" not in first


def _temporal_step(spawned: dict, monkeypatch) -> dict:
    from services.runtime.triggers import workflows as tw

    async def execute(name, _arg, **_kw):
        return dict(spawned) if name == tw.HANDOFF_ACTIVITY else {}

    monkeypatch.setattr(tw.workflow, "execute_activity", execute)
    return asyncio.run(tw.run_handoff_step(
        {"id": "s04e"}, {"target_workflow": "wf_b", "inputs": {}, "item_key": "K"},
        run_id="run_p"))


def _dev_step(spawned: dict, monkeypatch) -> dict:
    from services.runtime import executor_handoff
    from services.runtime.activities import handoff

    monkeypatch.setattr(handoff, "start_handoff", lambda _s, _p: dict(spawned))
    executor = SimpleNamespace(store=None, _resolve_value=lambda raw, _v, **_k: raw)
    step = SimpleNamespace(id="s04e", inputs={"target_workflow": "wf_b", "inputs": {},
                                              "item_key": "K"})
    return asyncio.run(executor_handoff.run_handoff_step(
        executor, step, SimpleNamespace(vars={}, run_id="run_p")))


REUSED = {"spawn_key": "k", "run_id": "run_old", "workflow_id": "wf_b", "inputs": {},
          "dispatched": True, "reused": True, "reuse_reason": "no_version",
          "child_status": "succeeded"}


@pytest.mark.parametrize("engine", [_temporal_step, _dev_step])
def test_both_engines_carry_the_reuse_onto_the_step_result(engine, monkeypatch):
    assert engine(REUSED, monkeypatch) == {
        "run_id": "run_old", "target_workflow": "wf_b", "handoff": True, "reused": True,
        "reuse_reason": "no_version", "child_status": "succeeded"}


@pytest.mark.parametrize("engine", [_temporal_step, _dev_step])
def test_a_result_recorded_before_2239_replays_as_not_reused(engine, monkeypatch):
    """Old Temporal histories hold an activity result without the keys: replay-safe."""
    old = {k: v for k, v in REUSED.items()
           if k not in ("reused", "reuse_reason", "child_status")}
    assert engine(old, monkeypatch) == {"run_id": "run_old", "target_workflow": "wf_b",
                                        "handoff": True, "reused": False}
