"""A declared number reaches its tool as a number, or the run never exists (#1916).

``run_70dc4d3add0140c5``: ``payment_partner`` sent as "11" through ``POST /v2/workflows/<id>/run``,
declared ``type: integer``; the run started and failed at the step with
"partnerId: '11' is not of type 'integer'". Red when reverted:
  * ``run_param_check.typed_run_inputs`` — the rule;
  * ``routes_runs.start_run`` / ``intent.dispatch.start_run`` / ``create_scheduled_run`` — the
    three doors that take a person's or a schedule's values;
  * the chat slot path: an ``enum`` choice is text, so it needs the door as much as an API caller.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.intent.slots import spec_from_input
from services.runtime.recording_params import ParamInvalid
from services.runtime.run_param_check import typed_run_inputs

DEFINITION = {"inputs": [
    {"name": "partner", "type": "integer", "label": "Đối tác", "enum": [3, 7, 8, 11]},
    {"name": "amount", "type": "number"},
    {"name": "must", "type": "integer", "required": True},
    {"name": "code", "type": "string"},
    {"name": "when", "type": "date"},
    {"name": "rows", "type": "table"},
    "bare_input",
]}


@pytest.mark.parametrize(("name", "given", "want"), [
    ("partner", "11", 11), ("partner", " 11 ", 11), ("partner", 11, 11), ("partner", 11.0, 11),
    ("amount", "12", 12), ("amount", "12.5", 12.5), ("amount", 7, 7), ("amount", 1.5, 1.5),
    ("amount", "12.0", 12), ("amount", "1e3", 1000),
    ("amount", "12345678901234567890", 12345678901234567890),  # never through a float
])
def test_numeric_text_becomes_the_number(name, given, want):
    got = typed_run_inputs(DEFINITION, {name: given})[name]
    assert got == want and type(got) is type(want)


@pytest.mark.parametrize(("name", "given"), [
    ("partner", "abc"), ("partner", "11.5"), ("partner", 11.5), ("partner", True),
    ("partner", ["11"]), ("amount", "nan"), ("amount", "inf"), ("amount", "x"), ("amount", "1_000"),
])
def test_anything_else_is_refused_naming_the_input(name, given):
    with pytest.raises(ParamInvalid) as exc:
        typed_run_inputs(DEFINITION, {name: given})
    assert exc.value.key == name and exc.value.code == "param_invalid"
    assert exc.value.loc == ["body", "inputs", name]
    if name == "partner":
        assert "Đối tác" in str(exc.value) and "số nguyên" in str(exc.value)


def test_a_blank_value_is_no_value_and_missing_when_required():
    assert "partner" not in typed_run_inputs(DEFINITION, {"partner": "  "})
    with pytest.raises(ParamInvalid) as exc:
        typed_run_inputs(DEFINITION, {"must": ""})
    assert exc.value.code == "param_missing" and exc.value.reason == "required"
    declared = {"inputs": [{"name": "n", "type": "integer", "required": True, "default": 5}]}
    assert typed_run_inputs(declared, {"n": " "}) == {"n": 5}  # nothing else applies a default


def test_other_types_undeclared_keys_and_the_callers_dict_are_untouched():
    given = {"code": "11", "when": "2026-11-06", "rows": [{"a": "1"}], "bare_input": "1",
             "undeclared": "1", "_private": "1", "chain": "t", "partner": None, "amount": "2"}
    got = typed_run_inputs(DEFINITION, given)
    assert got == {**given, "amount": 2}
    assert given["amount"] == "2"
    assert typed_run_inputs(None, {"x": "1"}) == {"x": "1"}  # no definition
    assert typed_run_inputs({"inputs": "junk"}, None) == {}


def _start_run_with(monkeypatch, inputs, seen):
    """``routes_runs.start_run`` up to its first gate after the typing."""
    from services.api import auth, routes_runs
    from services.api import _run_start_service as start_service
    import services.api._dataset_read_access as dataset_access

    class _Stop(Exception):
        pass

    def ready(_store, _wf, _defn, _tid, _wf_id, *, idp=None, inputs=None):
        seen["inputs"] = inputs
        raise _Stop

    monkeypatch.setattr(routes_runs, "_get_store", lambda: object())
    monkeypatch.setattr(auth, "tenant_of", lambda _p: "t1")
    monkeypatch.setattr(dataset_access, "assert_raw_dataset_access", lambda _p, _d: None)
    monkeypatch.setattr(start_service, "resolve_workflow_for_run",
                        lambda *_a, **_k: {"definition_json": json.dumps(DEFINITION)})
    monkeypatch.setattr(start_service, "assert_workflow_runnable", lambda *_a: None)
    monkeypatch.setattr(start_service, "assert_credentials_ready", ready)
    req = routes_runs.RunRequest(workflow_id="wf1", inputs=inputs)
    with pytest.raises((_Stop, HTTPException)) as exc:
        asyncio.run(routes_runs.start_run(req, SimpleNamespace(identity_provider=None), creds=None))
    return exc.value


def test_post_runs_types_the_value_before_any_gate(monkeypatch):
    seen: dict = {}
    _start_run_with(monkeypatch, {"partner": "11"}, seen)
    assert seen["inputs"] == {"partner": 11}


def test_post_runs_refuses_on_the_field_before_any_gate(monkeypatch):
    seen: dict = {}
    exc = _start_run_with(monkeypatch, {"partner": "abc"}, seen)
    assert isinstance(exc, HTTPException) and exc.status_code == 422
    assert exc.detail[0]["loc"] == ["body", "inputs", "partner"]
    assert exc.detail[0]["type"] == "param_invalid" and exc.detail[0]["reason"] == "type"
    assert seen == {}  # no gate ran, so no run row either


class _Store:
    def __init__(self):
        self.created: list[dict] = []

    def create_run(self, **kw):
        self.created.append(kw)
        return "run_1"

    def update_run_status(self, *_a, **_k):
        raise AssertionError("the start must not fail")


class _Client:
    def __init__(self):
        self.started: list[dict] = []

    async def start_workflow(self, _entry, *, args, id, task_queue):  # noqa: A002
        self.started.append({"args": args, "id": id})


def _chat_start(monkeypatch, value):
    # the value a chat slot really holds: an enum choice is text
    slot = spec_from_input(DEFINITION["inputs"][0])
    assert slot.choices == ("3", "7", "8", "11")
    plan = SimpleNamespace(params={"partner": value}, plan_hash="sha256:x")
    store, client = _Store(), _Client()
    monkeypatch.setattr(intent_dispatch, "_assert_assigned",
                        lambda *_a, **_k: {"definition_json": json.dumps(DEFINITION)})
    monkeypatch.setattr(intent_dispatch, "_assert_credentials_ready", lambda *_a, **_k: None)
    principal = SimpleNamespace(username="u", tenant_id="t1", identity_provider=None)
    run_id = asyncio.run(intent_dispatch.start_run(plan, principal=principal, store=store,
                                                   client=client, workflow_id="wf1"))
    return run_id, store, client


def test_chat_door_types_the_slot_choice(monkeypatch):
    run_id, store, client = _chat_start(monkeypatch, "11")
    assert run_id == "run_1"
    assert store.created[0]["inputs"]["partner"] == 11
    assert client.started[0]["args"][2]["partner"] == 11


def test_chat_door_asks_back_before_a_run_exists(monkeypatch):
    with pytest.raises(ParamInvalid) as exc:  # _dispatch_workflow turns it into a clarify
        _chat_start(monkeypatch, "abc")
    assert exc.value.key == "partner"


def test_schedule_door_types_before_its_check_inside_the_same_refusal():
    from services.runtime import workflow

    tree = ast.parse(inspect.getsource(workflow.create_scheduled_run).lstrip())
    guarded = [n for n in ast.walk(tree) if isinstance(n, ast.Try) and any(
        h.type is not None and getattr(h.type, "id", "") == "ParamInvalid" for h in n.handlers)]
    body = [s for t in guarded for s in t.body]
    assert [getattr(s.value.func, "id", "") for s in body] == ["typed_run_inputs",
                                                                "check_run_params"]
    assert body[0].targets[0].id == "run_inputs"  # the typed values are what the run gets
