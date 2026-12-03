"""#2201 (spec ams-use-case-contract R-8, Pass-2 P1-1/P1-2) — ``_trigger`` is server-owned;
hr-07-fptshop AD-22: so is ``_initiator_employee_code`` (the runner's SSO employee code).

A workflow tells a chat run from a scanned / Portal run by ``${_trigger.kind}``. Red when
reverted:
  * ``session_runner_gate.SERVER_OWNED_RUN_INPUT_KEYS`` holds ``_trigger``: ``POST /runs``
    (``_run_start_service.build_run_inputs``) drops a caller's value;
  * ``intent.dispatch.start_run`` (the one chat start) stamps ``_trigger = {"kind": "chat"}``
    and ``_on_behalf_of`` = the asker — on the run row AND the Temporal args;
  * the ticket poll stamps through the same key name (one source).
"""
from __future__ import annotations

import asyncio
import inspect
import json
from types import SimpleNamespace

from services.api._run_start_service import build_run_inputs
from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.session_runner_gate import (
    RUN_ACTOR_INPUT_KEY, SERVER_OWNED_RUN_INPUT_KEYS, TRIGGER_INPUT_KEY, resolve_run_actor,
)


def test_a_client_sent_trigger_is_dropped():
    assert TRIGGER_INPUT_KEY == "_trigger" and TRIGGER_INPUT_KEY in SERVER_OWNED_RUN_INPUT_KEYS
    supplied = {"amount": 7, "_trigger": {"kind": "chat"}}
    run_inputs, record_inputs = build_run_inputs(supplied, "tenant-a", {}, execution_options={})
    for snapshot in (run_inputs, record_inputs):
        assert "_trigger" not in snapshot and snapshot["amount"] == 7


class _Store:
    def __init__(self):
        self.created: list[dict] = []

    def create_run(self, **kw):
        self.created.append(kw)
        return "run_1"


class _Client:
    def __init__(self):
        self.started: list = []

    async def start_workflow(self, _entry, *, args, id, task_queue):  # noqa: A002
        self.started.append(args)


def test_the_chat_start_stamps_kind_chat_and_the_asker(monkeypatch):
    monkeypatch.setattr(intent_dispatch, "_assert_assigned",
                        lambda *_a, **_k: {"definition_json": json.dumps({"inputs": []})})
    monkeypatch.setattr(intent_dispatch, "_assert_credentials_ready", lambda *_a, **_k: None)
    store, client = _Store(), _Client()
    plan = SimpleNamespace(params={"ticket": {"key": "FADS-1"}}, plan_hash="sha256:x")
    principal = SimpleNamespace(username="asker.one", tenant_id="t1", identity_provider=None)
    asyncio.run(intent_dispatch.start_run(plan, principal=principal, store=store, client=client,
                                          workflow_id="wf1"))
    for inputs in (store.created[0]["inputs"], client.started[0][2]):
        assert inputs[TRIGGER_INPUT_KEY] == {"kind": "chat"}
        assert inputs[RUN_ACTOR_INPUT_KEY] == "asker.one"
        assert resolve_run_actor({"inputs": inputs}) == "asker.one"


def test_the_ticket_poll_stamps_through_the_same_key():
    from services.runtime.triggers import ticket_poll

    source = inspect.getsource(ticket_poll.poll_once)
    assert "TRIGGER_INPUT_KEY: {\"kind\": ORIGIN" in source and '"_trigger"' not in source


def test_recheck_of_a_chat_run_rebuilds_the_same_plan(monkeypatch):
    """Review P1-1: "Kiểm lại" recomputes the plan hash from the run row's inputs minus the
    server stamps (``chat_run_followup.request_params``) — ``_trigger`` / ``_on_behalf_of``
    must be stripped, or every chat run refuses ``recheck_request_changed``."""
    from services.runtime.ai import chat_confirm
    from services.runtime.ai.chat_run_followup import request_params
    from services.runtime.intent.plan import plan_hash

    monkeypatch.setattr(intent_dispatch, "_assert_assigned",
                        lambda *_a, **_k: {"definition_json": json.dumps({"inputs": []})})
    monkeypatch.setattr(intent_dispatch, "_assert_credentials_ready", lambda *_a, **_k: None)
    params = {"ticket": {"key": "FADS-1"}, "note": "x"}
    target = "workflow:wf1"
    plan = SimpleNamespace(params=params, plan_hash=plan_hash("run_workflow", target, params))
    store = _Store()
    principal = SimpleNamespace(username="asker.one", tenant_id="t1", identity_provider=None)
    asyncio.run(intent_dispatch.start_run(plan, principal=principal, store=store,
                                          client=_Client(), workflow_id="wf1"))
    inputs = store.created[0]["inputs"]  # = the run row's inputs_json
    rebuilt = chat_confirm.rebuild_plan(
        {"kind": "run_workflow", "target": target, "params": request_params(inputs),
         "plan_hash": inputs.get("plan_hash")}, turn_id="turn_recheck")
    assert rebuilt.plan_hash == plan.plan_hash and dict(rebuilt.params) == params


def test_run_metrics_reads_the_trigger_stamp_first():
    """Review P3: the run-end metric's door comes from ``_trigger.kind`` (one source)."""
    from services.runtime.triggers.run_metrics import run_trigger

    assert run_trigger("asker.one", {TRIGGER_INPUT_KEY: {"kind": "chat"}}) == "chat"
    assert run_trigger("asker.one", json.dumps({TRIGGER_INPUT_KEY: {"kind": "ticket"}})) \
        == "ticket"
    assert run_trigger("asker.one", {TRIGGER_INPUT_KEY: {"kind": "bogus"}}) == "manual"
    assert run_trigger("scheduler", {}) == "schedule"


# ── spec hr-07-fptshop AD-22: the runner's company employee code is server-owned ──────────


def test_the_employee_code_comes_from_the_token_and_a_client_value_is_dropped():
    """``employee_code`` claim → ``Principal.employee_code`` → ``_initiator_employee_code`` in
    BOTH ``POST /runs`` snapshots; a caller's own value is dropped, and no code ⇒ no key
    (a workflow reading it fails loud on the empty value, never on a guessed one)."""
    from services.api.auth import principal_from_claims
    from services.runtime.session_runner_gate import INITIATOR_EMPLOYEE_CODE_INPUT_KEY as KEY

    assert KEY == "_initiator_employee_code" and KEY in SERVER_OWNED_RUN_INPUT_KEYS
    claims = {"preferred_username": "hr.one", "groups": ["/chains/fptshop"],
              "employee_code": " 3597 "}
    p = principal_from_claims(claims)
    assert p.employee_code == "3597"
    assert principal_from_claims({**claims, "employee_code": ""}).employee_code is None
    supplied = {"amount": 7, KEY: "9999"}
    for who, expected in ((p, "3597"), (SimpleNamespace(employee_code=None), None)):
        run_inputs, record_inputs = build_run_inputs(supplied, "fptshop", {},
                                                     execution_options={}, principal=who)
        for snapshot in (run_inputs, record_inputs):
            assert snapshot.get(KEY) == expected and snapshot["amount"] == 7


def test_the_chat_start_stamps_the_askers_employee_code(monkeypatch):
    from services.runtime.session_runner_gate import INITIATOR_EMPLOYEE_CODE_INPUT_KEY as KEY

    monkeypatch.setattr(intent_dispatch, "_assert_assigned",
                        lambda *_a, **_k: {"definition_json": json.dumps({"inputs": []})})
    monkeypatch.setattr(intent_dispatch, "_assert_credentials_ready", lambda *_a, **_k: None)
    for code, expected in (("3597", "3597"), (None, None)):
        store, client = _Store(), _Client()
        plan = SimpleNamespace(params={KEY: "9999"}, plan_hash="sha256:x")
        principal = SimpleNamespace(username="asker.one", tenant_id="t1",
                                    identity_provider=None, employee_code=code)
        asyncio.run(intent_dispatch.start_run(plan, principal=principal, store=store,
                                              client=client, workflow_id="wf1"))
        for inputs in (store.created[0]["inputs"], client.started[0][2]):
            assert inputs.get(KEY) == expected
